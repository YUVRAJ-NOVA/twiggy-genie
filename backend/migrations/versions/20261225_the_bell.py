"""the database tells our servers when something of a person changed"""

from collections.abc import Sequence

from alembic import op

revision: str = "b3e7d10c9f52"
down_revision: str | None = "5d2f8b6c1a90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Only the id of the person travels. Postgres sends it after the change is saved, never before, and
# sends the same id only once for each transaction.
RING = """
CREATE FUNCTION ring_bell() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM pg_notify('twiggy_' || TG_TABLE_SCHEMA, coalesce(NEW.user_id, OLD.user_id)::text);
  RETURN NULL;
END $$
"""
# Changes to the profile and the keys are all written into user_events.
TABLES = ("carts", "orders", "user_events")


def upgrade() -> None:
    op.execute(RING)
    for table in TABLES:
        op.execute(
            f"CREATE TRIGGER ring_bell AFTER INSERT OR UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION ring_bell()"
        )


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TRIGGER ring_bell ON {table}")
    op.execute("DROP FUNCTION ring_bell()")
