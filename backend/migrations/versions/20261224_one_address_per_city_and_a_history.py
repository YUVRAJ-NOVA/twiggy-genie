"""one address per city, and a history of changes"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7c1f0d5e9b24"
down_revision: str | None = "2badea3a12ab"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ME = "nullif(current_setting('twiggy.user_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "user_places",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lng", sa.Float(), nullable=True),
        sa.CheckConstraint(
            "(lat IS NULL) = (lng IS NULL)", name=op.f("ck_user_places_whole_position")
        ),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name=op.f("ck_user_places_position"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_places_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "city", name=op.f("pk_user_places")),
    )
    op.create_table(
        "user_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column(
            "what",
            sa.Text(),
            nullable=False,
            comment="For example the allergen or the key's name",
        ),
        sa.Column("by", sa.Text(), nullable=False, comment="website, or the name of a key"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_events_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_events")),
    )
    op.create_index("ix_user_events_newest", "user_events", ["user_id", sa.text("at DESC")])

    # Keep the addresses people have already saved.
    op.execute(
        "INSERT INTO user_places (user_id, city, address, lat, lng) "
        "SELECT id, city, address, lat, lng FROM users "
        "WHERE city IS NOT NULL AND (address IS NOT NULL OR lat IS NOT NULL)"
    )
    op.drop_constraint(op.f("ck_users_whole_position"), "users", type_="check")
    op.drop_constraint(op.f("ck_users_position"), "users", type_="check")
    for column in ("address", "lat", "lng"):
        op.drop_column("users", column)
    op.alter_column("users", "city", comment="Where this person is now")

    # History: add and read only. Without UPDATE and DELETE, nobody can hide what they did.
    op.execute("GRANT SELECT, INSERT, UPDATE (address, lat, lng) ON user_places TO twiggy_user")
    op.execute("GRANT SELECT, INSERT (user_id, kind, what, by) ON user_events TO twiggy_user")
    for table in ("user_places", "user_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY only_my_rows ON {table} TO twiggy_user "
            f"USING (user_id = {ME}) WITH CHECK (user_id = {ME})"
        )


def downgrade() -> None:
    op.alter_column("users", "city", comment=None)
    op.add_column("users", sa.Column("address", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("lat", sa.Float(), nullable=True))
    op.add_column("users", sa.Column("lng", sa.Float(), nullable=True))
    op.create_check_constraint(
        op.f("ck_users_whole_position"), "users", "(lat IS NULL) = (lng IS NULL)"
    )
    op.create_check_constraint(
        op.f("ck_users_position"), "users", "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180"
    )
    op.execute("GRANT UPDATE (address, lat, lng) ON users TO twiggy_user")
    op.execute(
        "UPDATE users u SET address = p.address, lat = p.lat, lng = p.lng FROM user_places p "
        "WHERE p.user_id = u.id AND p.city = u.city"
    )
    op.drop_table("user_events")
    op.drop_table("user_places")
