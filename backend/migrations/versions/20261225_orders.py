"""orders that only a confirmation can open"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e91c5a20f7d4"
down_revision: str | None = "c4a7e1b93d58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ME = "nullif(current_setting('twiggy.user_id', true), '')::uuid"
NOW = sa.text("now()")
TIME = postgresql.TIMESTAMP(timezone=True)

# The question the cart asks, now shared with orders. NULL means "never answered", so not safe.
MAY_HAVE = """
CREATE OR REPLACE FUNCTION may_have(person uuid, dish text) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT is_safe(d.veg_type, d.jain_friendly, d.allergens, u.diet, u.allergens)
     AND is_safe(d.veg_type, d.jain_friendly, d.allergens, coalesce(c.diet, u.diet), c.avoid)
     AND r.is_open AND r.city = u.city
    FROM users u
    JOIN carts c ON c.user_id = u.id
    JOIN dishes d ON d.id = dish
    JOIN restaurants r ON r.id = d.restaurant_id
   WHERE u.id = person
$$
"""
GUARD_CART = """
CREATE OR REPLACE FUNCTION guard_cart() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  -- Not "= false": an unanswered allergy question gives neither true nor false.
  IF may_have(NEW.user_id, NEW.dish_id) IS NOT TRUE THEN
    RAISE EXCEPTION 'dish % is not safe for this person', NEW.dish_id USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$
"""

# Uses up the confirmation in the same step that opens the order. Two orders at the same moment
# cannot both find it unused. This function may do what twiggy_user may not: mark it as used.
GUARD_ORDER = """
CREATE FUNCTION guard_order() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path FROM CURRENT AS $$
DECLARE ask_above integer;
BEGIN
  SELECT (rules ->> 'ask_again_above')::integer INTO ask_above
    FROM policies ORDER BY version DESC LIMIT 1;
  UPDATE confirmations SET used_at = clock_timestamp()
   WHERE id = NEW.confirmation_id AND user_id = NEW.user_id AND made_by = NEW.placed_by
     AND total = NEW.total AND used_at IS NULL AND expires_at > clock_timestamp()
     AND (NEW.total <= coalesce(ask_above, 0) OR asked_at IS NOT NULL);
  IF NOT FOUND THEN
    RAISE EXCEPTION 'no valid confirmation for this order' USING ERRCODE = '23514';
  END IF;
  IF NEW.status <> 'PLACED' THEN
    RAISE EXCEPTION 'an order starts as PLACED' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$
"""
GUARD_ORDER_ITEM = """
CREATE FUNCTION guard_order_item() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF may_have(NEW.user_id, NEW.dish_id) IS NOT TRUE THEN
    RAISE EXCEPTION 'dish % is not safe for this person', NEW.dish_id USING ERRCODE = '23514';
  END IF;
  IF NOT EXISTS (
    SELECT FROM dishes d JOIN orders o ON o.id = NEW.order_id
     WHERE d.id = NEW.dish_id AND d.price = NEW.price AND d.restaurant_id = o.restaurant_id
  ) THEN
    RAISE EXCEPTION 'dish % has another price or restaurant', NEW.dish_id
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$
"""
# Runs at the very end, when all lines are there.
GUARD_TOTAL = """
CREATE FUNCTION guard_total() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.total IS DISTINCT FROM
     (SELECT sum(quantity * price) FROM order_items WHERE order_id = NEW.id) THEN
    RAISE EXCEPTION 'the lines of order % do not add up', NEW.id USING ERRCODE = '23514';
  END IF;
  RETURN NULL;
END $$
"""


def upgrade() -> None:
    op.create_table(
        "confirmations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("hash", sa.Text(), nullable=False),
        sa.Column(
            "fingerprint",
            sa.Text(),
            nullable=False,
            comment="Of the dishes, amounts, prices, address and rules that were shown",
        ),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("made_by", sa.Text(), nullable=False, comment="website, or the name of a key"),
        sa.Column("created_at", TIME, server_default=NOW, nullable=False),
        sa.Column("expires_at", TIME, nullable=False),
        sa.Column(
            "asked_at",
            TIME,
            nullable=True,
            comment="When a second yes was asked for, for a large amount",
        ),
        sa.Column("used_at", TIME, nullable=True),
        sa.CheckConstraint("total > 0", name=op.f("ck_confirmations_total")),
        sa.CheckConstraint(
            "expires_at <= created_at + interval '1 hour'",
            name=op.f("ck_confirmations_short_life"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_confirmations_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_confirmations")),
        sa.UniqueConstraint("hash", name=op.f("uq_confirmations_hash")),
    )
    op.create_index("ix_confirmations_user_id", "confirmations", ["user_id"])
    op.create_table(
        "orders",
        sa.Column("id", sa.Text(), nullable=False, comment="Short, to read out loud"),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("confirmation_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.Text(), server_default="PLACED", nullable=False),
        sa.Column("restaurant_id", sa.Text(), nullable=False),
        sa.Column("restaurant_name", sa.Text(), nullable=False),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lng", sa.Float(), nullable=True),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("minutes", sa.SmallInteger(), nullable=False, comment="Promised delivery time"),
        sa.Column(
            "diet", sa.Text(), nullable=False, comment="The rules this order was checked against"
        ),
        sa.Column("avoid", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("placed_by", sa.Text(), nullable=False, comment="website, or the name of a key"),
        sa.Column("placed_at", TIME, server_default=NOW, nullable=False),
        sa.CheckConstraint(
            "status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', "
            "'CANCELLED')",
            name=op.f("ck_orders_status"),
        ),
        sa.CheckConstraint("total > 0", name=op.f("ck_orders_total")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_orders_user_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["confirmation_id"],
            ["confirmations.id"],
            name=op.f("fk_orders_confirmation_id_confirmations"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.UniqueConstraint("confirmation_id", name=op.f("uq_orders_confirmation_id")),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_orders_id")),
    )
    op.create_index("ix_orders_newest", "orders", ["user_id", sa.text("placed_at DESC")])
    op.create_table(
        "order_items",
        sa.Column("order_id", sa.Text(), nullable=False),
        sa.Column("dish_id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("place", sa.SmallInteger(), nullable=False, comment="Same order as in the cart"),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("food", sa.Text(), nullable=False),
        sa.Column("veg_type", sa.Text(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("quantity", sa.SmallInteger(), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity BETWEEN 1 AND 100", name=op.f("ck_order_items_quantity")),
        sa.ForeignKeyConstraint(
            ["order_id", "user_id"],
            ["orders.id", "orders.user_id"],
            name=op.f("fk_order_items_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("order_id", "dish_id", name=op.f("pk_order_items")),
    )

    # No right to change or delete an order, to choose its status or time, or to touch "used_at".
    op.execute(
        "GRANT SELECT, DELETE, INSERT (user_id, hash, fingerprint, total, made_by, expires_at), "
        "UPDATE (asked_at) ON confirmations TO twiggy_user"
    )
    op.execute(
        "GRANT SELECT, INSERT (id, user_id, confirmation_id, restaurant_id, restaurant_name, "
        "city, address, lat, lng, total, minutes, diet, avoid, placed_by) ON orders TO twiggy_user"
    )
    op.execute("GRANT SELECT, INSERT ON order_items TO twiggy_user")
    for table in ("confirmations", "orders", "order_items"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY only_my_rows ON {table} TO twiggy_user "
            f"USING (user_id = {ME}) WITH CHECK (user_id = {ME})"
        )

    for function in (MAY_HAVE, GUARD_CART, GUARD_ORDER, GUARD_ORDER_ITEM, GUARD_TOTAL):
        op.execute(function)
    op.execute(
        "CREATE TRIGGER guard_order BEFORE INSERT ON orders "
        "FOR EACH ROW EXECUTE FUNCTION guard_order()"
    )
    op.execute(
        "CREATE TRIGGER guard_order_item BEFORE INSERT ON order_items "
        "FOR EACH ROW EXECUTE FUNCTION guard_order_item()"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER guard_total AFTER INSERT ON orders "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION guard_total()"
    )


def downgrade() -> None:
    op.drop_table("order_items")
    op.drop_table("orders")
    op.drop_table("confirmations")
    # guard_cart keeps using may_have, which stays: it does the same as before.
    for function in ("guard_total", "guard_order_item", "guard_order"):
        op.execute(f"DROP FUNCTION {function}()")
