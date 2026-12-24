"""carts, guarded by Postgres itself"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4a7e1b93d58"
down_revision: str | None = "7c1f0d5e9b24"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ME = "nullif(current_setting('twiggy.user_id', true), '')::uuid"
ALLERGENS = "ARRAY['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']::text[]"
MENU = "id, name, city, cuisine, lat, lng, rating, open_hours, is_open, price_band"

# The same rule as safety.py. An unknown diet allows nothing.
IS_SAFE = """
CREATE FUNCTION is_safe(veg_type text, jain_friendly bool, has text[], diet text, avoid text[])
RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
  SELECT NOT has && avoid AND CASE diet
    WHEN 'nonveg' THEN true
    WHEN 'eggetarian' THEN veg_type IN ('veg', 'egg')
    WHEN 'veg' THEN veg_type = 'veg'
    WHEN 'jain' THEN veg_type = 'veg' AND jain_friendly
    ELSE false
  END
$$
"""

# If this ever fires, our own code has a bug. The dish stays out of the cart anyway.
GUARD = """
CREATE FUNCTION guard_cart() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE safe boolean;
BEGIN
  SELECT is_safe(d.veg_type, d.jain_friendly, d.allergens, u.diet, u.allergens)
     AND is_safe(d.veg_type, d.jain_friendly, d.allergens, coalesce(c.diet, u.diet), c.avoid)
     AND r.is_open AND r.city = u.city
    INTO safe
    FROM users u
    JOIN carts c ON c.user_id = u.id
    JOIN dishes d ON d.id = NEW.dish_id
    JOIN restaurants r ON r.id = d.restaurant_id
   WHERE u.id = NEW.user_id;
  -- Not "safe = false": an unanswered allergy question gives neither true nor false.
  IF safe IS NOT TRUE THEN
    RAISE EXCEPTION 'dish % is not safe for this person', NEW.dish_id USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$
"""


def upgrade() -> None:
    op.create_unique_constraint(op.f("uq_dishes_id"), "dishes", ["id", "restaurant_id"])
    op.create_table(
        "carts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "restaurant_id",
            sa.Text(),
            nullable=True,
            comment="One order comes from one restaurant. Empty when the cart is empty.",
        ),
        sa.Column(
            "version",
            sa.Integer(),
            server_default="1",
            nullable=False,
            comment="Grows with every change",
        ),
        sa.Column("diet", sa.Text(), nullable=True, comment="Only for this order, only stricter"),
        sa.Column(
            "avoid",
            postgresql.ARRAY(sa.Text()),
            server_default="{}",
            nullable=False,
            comment="Only for this order, on top of the profile",
        ),
        sa.CheckConstraint(
            "diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name=op.f("ck_carts_diet")
        ),
        sa.CheckConstraint(f"avoid <@ {ALLERGENS}", name=op.f("ck_carts_known_allergens")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_carts_user_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
            name=op.f("fk_carts_restaurant_id_restaurants"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_carts")),
        sa.UniqueConstraint("user_id", "restaurant_id", name=op.f("uq_carts_user_id")),
    )
    op.create_table(
        "cart_items",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Text(), nullable=False),
        sa.Column("restaurant_id", sa.Text(), nullable=False),
        sa.Column("quantity", sa.SmallInteger(), nullable=False),
        sa.Column("added_by", sa.Text(), nullable=False, comment="website, or the name of a key"),
        sa.Column(
            "added_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint("quantity BETWEEN 1 AND 100", name=op.f("ck_cart_items_quantity")),
        sa.ForeignKeyConstraint(
            ["user_id", "restaurant_id"],
            ["carts.user_id", "carts.restaurant_id"],
            name=op.f("fk_cart_items_user_id_carts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            name=op.f("fk_cart_items_dish_id_dishes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "dish_id", name=op.f("pk_cart_items")),
    )

    # The menu is public, except the descriptions: some hold instructions meant to trick an AI.
    # Whoever works for a customer cannot even read them.
    op.execute(f"GRANT SELECT ({MENU}) ON restaurants TO twiggy_user")
    op.execute("GRANT SELECT ON dishes TO twiggy_user")
    op.execute("GRANT SELECT, INSERT (user_id, restaurant_id, diet, avoid) ON carts TO twiggy_user")
    op.execute("GRANT UPDATE (restaurant_id, version, diet, avoid) ON carts TO twiggy_user")
    op.execute(
        "GRANT SELECT, DELETE, INSERT (user_id, dish_id, restaurant_id, quantity, added_by), "
        "UPDATE (quantity, added_by) ON cart_items TO twiggy_user"
    )
    for table in ("carts", "cart_items"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY only_my_rows ON {table} TO twiggy_user "
            f"USING (user_id = {ME}) WITH CHECK (user_id = {ME})"
        )

    op.execute(IS_SAFE)
    op.execute(GUARD)
    op.execute(
        "CREATE TRIGGER guard_cart BEFORE INSERT OR UPDATE ON cart_items "
        "FOR EACH ROW EXECUTE FUNCTION guard_cart()"
    )


def downgrade() -> None:
    op.drop_table("cart_items")
    op.drop_table("carts")
    op.execute("DROP FUNCTION guard_cart()")
    op.execute("DROP FUNCTION is_safe(text, bool, text[], text, text[])")
    op.execute("REVOKE ALL ON restaurants, dishes FROM twiggy_user")
    op.drop_constraint(op.f("uq_dishes_id"), "dishes", type_="unique")
