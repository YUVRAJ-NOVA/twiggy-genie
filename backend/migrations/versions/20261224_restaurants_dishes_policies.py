"""restaurants dishes policies"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "3b5b54c1a739"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "policies",
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("rules", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("version", name=op.f("pk_policies")),
    )
    op.create_table(
        "restaurants",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("cuisine", sa.Text(), nullable=False),
        sa.Column(
            "description", sa.Text(), nullable=False, comment="Untrusted. Never send to the AI."
        ),
        sa.Column("lat", sa.Double(), nullable=False),
        sa.Column("lng", sa.Double(), nullable=False),
        sa.Column("rating", sa.Double(), nullable=False),
        sa.Column("open_hours", sa.Text(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.SmallInteger(), nullable=False),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name=op.f("ck_restaurants_position"),
        ),
        sa.CheckConstraint("price_band BETWEEN 1 AND 4", name=op.f("ck_restaurants_price_band")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restaurants")),
    )
    op.create_index(op.f("ix_restaurants_city"), "restaurants", ["city"], unique=False)
    op.create_table(
        "dishes",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("restaurant_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("food", sa.Text(), nullable=False, comment="Same for every size of a dish"),
        sa.Column("veg_type", sa.Text(), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("spice_level", sa.SmallInteger(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False, comment="Whole rupees"),
        sa.Column("prep_minutes", sa.SmallInteger(), nullable=False),
        sa.Column("rating", sa.Double(), nullable=False),
        sa.CheckConstraint(
            "NOT jain_friendly OR veg_type = 'veg'", name=op.f("ck_dishes_jain_is_veg")
        ),
        sa.CheckConstraint(
            "allergens <@ ARRAY['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']::text[]",
            name=op.f("ck_dishes_known_allergens"),
        ),
        sa.CheckConstraint(
            "veg_type <> 'veg' OR NOT allergens && ARRAY['egg', 'shellfish']::text[]",
            name=op.f("ck_dishes_veg_has_no_egg_or_shellfish"),
        ),
        sa.CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name=op.f("ck_dishes_veg_type")),
        sa.CheckConstraint("prep_minutes > 0", name=op.f("ck_dishes_prep_minutes")),
        sa.CheckConstraint("price > 0", name=op.f("ck_dishes_price")),
        sa.CheckConstraint("spice_level BETWEEN 0 AND 5", name=op.f("ck_dishes_spice_level")),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_dishes_restaurant_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dishes")),
    )
    op.create_index(
        "ix_dishes_allergens", "dishes", ["allergens"], unique=False, postgresql_using="gin"
    )
    op.create_index(op.f("ix_dishes_food"), "dishes", ["food"], unique=False)
    op.create_index(op.f("ix_dishes_restaurant_id"), "dishes", ["restaurant_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_dishes_restaurant_id"), table_name="dishes")
    op.drop_index(op.f("ix_dishes_food"), table_name="dishes")
    op.drop_index("ix_dishes_allergens", table_name="dishes", postgresql_using="gin")
    op.drop_table("dishes")
    op.drop_index(op.f("ix_restaurants_city"), table_name="restaurants")
    op.drop_table("restaurants")
    op.drop_table("policies")
