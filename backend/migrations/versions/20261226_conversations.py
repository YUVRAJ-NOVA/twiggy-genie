"""conversations with Genie"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e41a7c0d5b38"
down_revision: str | None = "b3e7d10c9f52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ME = "nullif(current_setting('twiggy.user_id', true), '')::uuid"
TIME = sa.TIMESTAMP(timezone=True)


def upgrade() -> None:
    op.create_table(
        "chats",
        sa.Column("id", sa.Uuid(), server_default=sa.func.gen_random_uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "memory",
            postgresql.JSONB(),
            server_default=sa.text("'{}'"),
            nullable=False,
            comment="The question that is open, and allergies mentioned in this chat",
        ),
        sa.Column("busy_until", TIME, comment="Genie answers one message at a time"),
        sa.Column("created_at", TIME, server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        # A message can only join a chat of the same person.
        sa.UniqueConstraint("id", "user_id"),
    )
    op.create_index("ix_chats_user_id_created_at", "chats", ["user_id", "created_at"])
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Uuid(), server_default=sa.func.gen_random_uuid(), nullable=False),
        sa.Column("chat_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("by", sa.Text(), nullable=False),
        sa.Column(
            "parts",
            postgresql.JSONB(),
            nullable=False,
            comment="What the page shows: text, dishes, a bill, the steps",
        ),
        sa.Column("model", sa.Text(), comment="Empty: answered without an AI model"),
        sa.Column(
            "calls",
            sa.Integer(),
            server_default="0",
            nullable=False,
            comment="Calls to an AI model",
        ),
        sa.Column("tokens_in", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tokens_out", sa.Integer(), server_default="0", nullable=False),
        sa.Column("dollars", sa.Numeric(12, 8), server_default="0", nullable=False),
        sa.Column("milliseconds", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", TIME, server_default=sa.text("clock_timestamp()"), nullable=False),
        sa.CheckConstraint("by IN ('person', 'genie')", name="by"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["chat_id", "user_id"], ["chats.id", "chats.user_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("chat_id", "user_id"):
        op.create_index(
            f"ix_chat_messages_{column}_created_at", "chat_messages", [column, "created_at"]
        )
    op.execute(
        "GRANT SELECT, INSERT (user_id), UPDATE (memory, busy_until) ON chats TO twiggy_user"
    )
    op.execute("GRANT SELECT, INSERT ON chat_messages TO twiggy_user")
    for table in ("chats", "chat_messages"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY only_my_rows ON {table} TO twiggy_user "
            f"USING (user_id = {ME}) WITH CHECK (user_id = {ME})"
        )


def downgrade() -> None:
    op.drop_table("chat_messages")
    op.drop_table("chats")
