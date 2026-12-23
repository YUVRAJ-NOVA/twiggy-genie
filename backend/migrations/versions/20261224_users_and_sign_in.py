"""users and sign in"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "2badea3a12ab"
down_revision: str | None = "3b5b54c1a739"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# The role belongs to the whole server, so another database may have created it already.
CREATE_ROLE = """
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'twiggy_user') THEN
    CREATE ROLE twiggy_user NOLOGIN;
  END IF;
  -- Since Postgres 16, creating a role does not include the right to become it.
  IF current_setting('server_version_num')::int >= 160000 THEN
    IF NOT pg_has_role(current_user, 'twiggy_user', 'SET') THEN
      EXECUTE 'GRANT twiggy_user TO CURRENT_USER WITH SET TRUE';
    END IF;
  ELSE
    EXECUTE 'GRANT twiggy_user TO CURRENT_USER';
  END IF;
  EXECUTE format('GRANT USAGE ON SCHEMA %I TO twiggy_user', current_schema());
END $$
"""
ME = "nullif(current_setting('twiggy.user_id', true), '')::uuid"
PROFILE = "diet, allergens, city, address, lat, lng, budget"
KEY = "id, user_id, name, ending, created_at, expires_at"


def lock_rows_to_their_owner() -> None:
    """twiggy_user sees only its own person, cannot move rows to someone else, and can never
    read the hash of a key."""
    op.execute(CREATE_ROLE)
    op.execute(f"GRANT SELECT, UPDATE ({PROFILE}) ON users TO twiggy_user")
    op.execute(f"GRANT SELECT ({KEY}, last_used_at) ON user_tokens TO twiggy_user")
    op.execute(f"GRANT INSERT ({KEY}, hash) ON user_tokens TO twiggy_user")
    op.execute("GRANT DELETE ON user_tokens TO twiggy_user")
    for table, owner in (("users", "id"), ("user_tokens", "user_id")):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY only_my_rows ON {table} TO twiggy_user "
            f"USING ({owner} = {ME}) WITH CHECK ({owner} = {ME})"
        )


def upgrade() -> None:
    op.create_table(
        "auth_keys",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("public_key", sa.Text(), nullable=False),
        sa.Column("private_key", sa.Text(), nullable=False, comment="Encrypted by the website"),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("expires_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("alg", sa.Text(), nullable=True),
        sa.Column("crv", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_keys")),
    )
    op.create_table(
        "auth_rate_limits",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("last_request", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_rate_limits")),
        sa.UniqueConstraint("key", name=op.f("uq_auth_rate_limits_key")),
    )
    op.create_table(
        "auth_users",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("email_verified", sa.Boolean(), nullable=False),
        sa.Column("image", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_users")),
        sa.UniqueConstraint("email", name=op.f("uq_auth_users_email")),
    )
    op.create_table(
        "auth_verifications",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("identifier", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("expires_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_verifications")),
    )
    op.create_index(
        op.f("ix_auth_verifications_identifier"), "auth_verifications", ["identifier"], unique=False
    )
    op.create_table(
        "auth_accounts",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("provider_id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("access_token", sa.Text(), nullable=True),
        sa.Column("refresh_token", sa.Text(), nullable=True),
        sa.Column("id_token", sa.Text(), nullable=True),
        sa.Column("access_token_expires_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("refresh_token_expires_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("scope", sa.Text(), nullable=True),
        sa.Column(
            "password", sa.Text(), nullable=True, comment="Only a slow hash, never the password"
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["auth_users.id"],
            name=op.f("fk_auth_accounts_user_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_accounts")),
    )
    op.create_index(op.f("ix_auth_accounts_user_id"), "auth_accounts", ["user_id"], unique=False)
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("expires_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("token", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("ip_address", sa.Text(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["auth_users.id"],
            name=op.f("fk_auth_sessions_user_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_sessions")),
        sa.UniqueConstraint("token", name=op.f("uq_auth_sessions_token")),
    )
    op.create_index(op.f("ix_auth_sessions_user_id"), "auth_sessions", ["user_id"], unique=False)
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "auth_id",
            sa.Text(),
            nullable=True,
            comment="Empty for test users. Deleting the account deletes everything of this user.",
        ),
        sa.Column("diet", sa.Text(), nullable=True, comment="Empty: not asked yet"),
        sa.Column(
            "allergens",
            postgresql.ARRAY(sa.Text()),
            nullable=True,
            comment="Empty: not asked yet. An empty list: this person has none.",
        ),
        sa.Column("city", sa.Text(), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("lat", sa.Double(), nullable=True),
        sa.Column("lng", sa.Double(), nullable=True),
        sa.Column("budget", sa.Integer(), nullable=True, comment="Whole rupees for a whole order"),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "delete_after",
            postgresql.TIMESTAMP(timezone=True),
            nullable=True,
            comment="Only for test users",
        ),
        sa.CheckConstraint(
            "allergens <@ ARRAY['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']::text[]",
            name=op.f("ck_users_known_allergens"),
        ),
        sa.CheckConstraint(
            "diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name=op.f("ck_users_diet")
        ),
        sa.CheckConstraint("(lat IS NULL) = (lng IS NULL)", name=op.f("ck_users_whole_position")),
        sa.CheckConstraint("budget > 0", name=op.f("ck_users_budget")),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name=op.f("ck_users_position")
        ),
        sa.ForeignKeyConstraint(
            ["auth_id"], ["auth_users.id"], name=op.f("fk_users_auth_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("auth_id", name=op.f("uq_users_auth_id")),
    )
    op.create_index(op.f("ix_users_delete_after"), "users", ["delete_after"], unique=False)
    op.create_table(
        "user_tokens",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("hash", sa.Text(), nullable=False),
        sa.Column(
            "ending", sa.Text(), nullable=False, comment="Last 4 letters, to tell keys apart"
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("last_used_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_tokens_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_tokens")),
        sa.UniqueConstraint("hash", name=op.f("uq_user_tokens_hash")),
    )
    op.create_index(op.f("ix_user_tokens_user_id"), "user_tokens", ["user_id"], unique=False)
    lock_rows_to_their_owner()


def downgrade() -> None:
    op.drop_index(op.f("ix_user_tokens_user_id"), table_name="user_tokens")
    op.drop_table("user_tokens")
    op.drop_index(op.f("ix_users_delete_after"), table_name="users")
    op.drop_table("users")
    op.drop_index(op.f("ix_auth_sessions_user_id"), table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_index(op.f("ix_auth_accounts_user_id"), table_name="auth_accounts")
    op.drop_table("auth_accounts")
    op.drop_index(op.f("ix_auth_verifications_identifier"), table_name="auth_verifications")
    op.drop_table("auth_verifications")
    op.drop_table("auth_users")
    op.drop_table("auth_rate_limits")
    op.drop_table("auth_keys")
