"""orders that can be held, changed and cancelled, with a ledger for the money"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5d2f8b6c1a90"
down_revision: str | None = "e91c5a20f7d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ME = "nullif(current_setting('twiggy.user_id', true), '')::uuid"
TIME = postgresql.TIMESTAMP(timezone=True)

# TW001 is our own code for "too late". The API turns it into a normal answer.
GUARD_ORDER = """
CREATE OR REPLACE FUNCTION guard_order() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path FROM CURRENT AS $$
DECLARE
  rule jsonb;
  is_new boolean := TG_OP = 'INSERT';
BEGIN
  SELECT rules INTO rule FROM policies ORDER BY version DESC LIMIT 1;

  IF NOT is_new THEN
    IF OLD.cancelled_at IS NOT NULL THEN
      RAISE EXCEPTION 'this order is cancelled' USING ERRCODE = 'TW001';
    ELSIF NEW.cancelled_at IS NOT NULL THEN
      -- Until the cooking starts, one minute of kitchen time after the order is accepted.
      IF clock_timestamp() >= OLD.kitchen_at + OLD.seconds_per_minute * interval '1 second' THEN
        RAISE EXCEPTION 'the kitchen is cooking' USING ERRCODE = 'TW001';
      END IF;
      -- Nothing else may slip in together with a cancellation.
      OLD.cancelled_at := NEW.cancelled_at;
      OLD.changed_by := NEW.changed_by;
      OLD.held_at := NULL;
      RETURN OLD;
    ELSIF clock_timestamp() >= OLD.kitchen_at THEN
      RAISE EXCEPTION 'the kitchen has this order' USING ERRCODE = 'TW001';
    END IF;
  END IF;

  IF NEW.kitchen_at > NEW.placed_at
     + coalesce((rule ->> 'hold_minutes')::integer, 5) * interval '1 minute' THEN
    RAISE EXCEPTION 'nobody can hold an order that long' USING ERRCODE = '23514';
  END IF;

  -- Whatever the person agreed to on a bill can only change with a new bill.
  IF is_new OR
     (NEW.revision, NEW.confirmation_id, NEW.total, NEW.minutes, NEW.prep_minutes, NEW.address,
      NEW.lat, NEW.lng, NEW.diet, NEW.avoid) IS DISTINCT FROM
     (OLD.revision, OLD.confirmation_id, OLD.total, OLD.minutes, OLD.prep_minutes, OLD.address,
      OLD.lat, OLD.lng, OLD.diet, OLD.avoid)
  THEN
    -- Uses up the confirmation in the same step. Two orders at the same moment cannot both find
    -- it unused, and one made for a change cannot open a new order, or the other way round.
    UPDATE confirmations SET used_at = clock_timestamp(), order_id = NEW.id
     WHERE id = NEW.confirmation_id AND user_id = NEW.user_id
       AND made_by = coalesce(NEW.changed_by, NEW.placed_by)
       AND order_id IS NOT DISTINCT FROM CASE WHEN is_new THEN NULL ELSE NEW.id END
       AND total = NEW.total AND used_at IS NULL AND expires_at > clock_timestamp()
       AND (NEW.total <= coalesce((rule ->> 'ask_again_above')::integer, 0)
            OR asked_at IS NOT NULL);
    IF NOT FOUND THEN
      RAISE EXCEPTION 'no valid confirmation for this order' USING ERRCODE = '23514';
    END IF;
    IF NEW.revision <> (CASE WHEN is_new THEN 1 ELSE OLD.revision + 1 END) THEN
      RAISE EXCEPTION 'a change needs the next revision' USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN NEW;
END $$
"""

GUARD_ORDER_ITEM = """
CREATE OR REPLACE FUNCTION guard_order_item() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF may_have(NEW.user_id, NEW.dish_id) IS NOT TRUE THEN
    RAISE EXCEPTION 'dish % is not safe for this person', NEW.dish_id USING ERRCODE = '23514';
  END IF;
  IF NOT EXISTS (
    SELECT FROM dishes d JOIN orders o ON o.id = NEW.order_id AND o.revision = NEW.revision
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
CREATE OR REPLACE FUNCTION guard_total() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE checked text;
BEGIN
  IF TG_TABLE_NAME = 'orders' THEN checked := NEW.id; ELSE checked := NEW.order_id; END IF;
  IF EXISTS (
    SELECT FROM orders o WHERE o.id = checked AND o.total IS DISTINCT FROM
      (SELECT sum(i.quantity * i.price) FROM order_items i
        WHERE i.order_id = o.id AND i.revision = o.revision)
  ) THEN
    RAISE EXCEPTION 'the lines of order % do not add up', checked USING ERRCODE = '23514';
  END IF;
  RETURN NULL;
END $$
"""

# The money follows the order by itself: what was paid always equals what the order costs now,
# or nothing after a cancellation. Nobody can write into this table by hand.
SETTLE = """
CREATE FUNCTION settle_order() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path FROM CURRENT AS $$
DECLARE missing integer;
BEGIN
  SELECT CASE WHEN NEW.cancelled_at IS NULL THEN NEW.total ELSE 0 END - coalesce(sum(amount), 0)
    INTO missing FROM order_payments WHERE order_id = NEW.id;
  IF missing <> 0 THEN
    INSERT INTO order_payments (order_id, user_id, amount, reason, by)
    VALUES (NEW.id, NEW.user_id, missing,
            CASE WHEN TG_OP = 'INSERT' THEN 'order'
                 WHEN NEW.cancelled_at IS NOT NULL THEN 'cancel' ELSE 'change' END,
            coalesce(NEW.changed_by, NEW.placed_by));
  END IF;
  RETURN NULL;
END $$
"""


def upgrade() -> None:
    # The status now follows from the clock, so there is nothing to store or to forget to update.
    op.drop_column("orders", "status")
    op.add_column("orders", sa.Column("prep_minutes", sa.SmallInteger(), nullable=True))
    op.add_column(
        "orders",
        sa.Column(
            "seconds_per_minute",
            sa.SmallInteger(),
            nullable=True,
            comment="60 is real time. Less makes the kitchen and the ride faster, for demos",
        ),
    )
    op.add_column(
        "orders",
        sa.Column(
            "kitchen_at",
            TIME,
            nullable=True,
            comment="When the kitchen starts. Until then the order can change",
        ),
    )
    op.execute("UPDATE orders SET prep_minutes = minutes, seconds_per_minute = 60")
    op.execute("UPDATE orders SET kitchen_at = placed_at")
    for column in ("prep_minutes", "seconds_per_minute", "kitchen_at"):
        op.alter_column("orders", column, nullable=False)
    op.add_column("orders", sa.Column("held_at", TIME, nullable=True))
    op.add_column("orders", sa.Column("cancelled_at", TIME, nullable=True))
    op.add_column(
        "orders",
        sa.Column("changed_by", sa.Text(), nullable=True, comment="Who changed it last"),
    )
    op.add_column(
        "orders", sa.Column("revision", sa.SmallInteger(), server_default="1", nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_orders_minutes"), "orders", "prep_minutes BETWEEN 1 AND minutes"
    )
    op.create_check_constraint(
        op.f("ck_orders_seconds_per_minute"), "orders", "seconds_per_minute BETWEEN 1 AND 60"
    )
    op.create_check_constraint(op.f("ck_orders_kitchen_at"), "orders", "kitchen_at >= placed_at")

    # Old lines stay, so it is always possible to see what was changed.
    op.add_column(
        "order_items", sa.Column("revision", sa.SmallInteger(), server_default="1", nullable=False)
    )
    op.drop_constraint(op.f("pk_order_items"), "order_items", type_="primary")
    op.create_primary_key(
        op.f("pk_order_items"), "order_items", ["order_id", "revision", "dish_id"]
    )

    op.add_column(
        "confirmations",
        sa.Column(
            "order_id",
            sa.Text(),
            nullable=True,
            comment="The order it changes. For a new order, filled in when it is used",
        ),
    )
    op.execute(
        "UPDATE confirmations c SET order_id = o.id FROM orders o WHERE o.confirmation_id = c.id"
    )
    op.add_column(
        "carts",
        sa.Column(
            "changing",
            sa.Text(),
            nullable=True,
            comment="Not empty: this is no new cart, but a change of that order",
        ),
    )
    op.create_foreign_key(op.f("fk_carts_changing_orders"), "carts", "orders", ["changing"], ["id"])

    op.create_table(
        "order_payments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("order_id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "amount",
            sa.Integer(),
            nullable=False,
            comment="Whole rupees. Below zero: money back",
        ),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("by", sa.Text(), nullable=False, comment="website, or the name of a key"),
        sa.Column("at", TIME, server_default=sa.text("clock_timestamp()"), nullable=False),
        sa.CheckConstraint("amount <> 0", name=op.f("ck_order_payments_amount")),
        sa.CheckConstraint(
            "reason IN ('order', 'change', 'cancel')", name=op.f("ck_order_payments_reason")
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "user_id"],
            ["orders.id", "orders.user_id"],
            name=op.f("fk_order_payments_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_payments")),
    )
    op.create_index("ix_order_payments_order_id", "order_payments", ["order_id"])
    op.execute(
        "INSERT INTO order_payments (order_id, user_id, amount, reason, by, at) "
        "SELECT id, user_id, total, 'order', placed_by, placed_at FROM orders"
    )
    op.execute("ALTER TABLE order_payments ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY only_my_rows ON order_payments TO twiggy_user USING (user_id = {ME})"
    )

    op.execute("GRANT SELECT ON order_payments TO twiggy_user")
    op.execute(
        "GRANT INSERT (prep_minutes, seconds_per_minute, kitchen_at), "
        "UPDATE (revision, confirmation_id, total, minutes, prep_minutes, address, lat, lng, "
        "diet, avoid, kitchen_at, held_at, cancelled_at, changed_by) ON orders TO twiggy_user"
    )
    op.execute("GRANT INSERT (order_id) ON confirmations TO twiggy_user")
    op.execute("GRANT INSERT (changing), UPDATE (changing) ON carts TO twiggy_user")

    for function in (GUARD_ORDER, GUARD_ORDER_ITEM, GUARD_TOTAL, SETTLE):
        op.execute(function)
    op.execute("DROP TRIGGER guard_order ON orders")
    op.execute(
        "CREATE TRIGGER guard_order BEFORE INSERT OR UPDATE ON orders "
        "FOR EACH ROW EXECUTE FUNCTION guard_order()"
    )
    op.execute(
        "CREATE TRIGGER settle_order AFTER INSERT OR UPDATE ON orders "
        "FOR EACH ROW EXECUTE FUNCTION settle_order()"
    )
    op.execute("DROP TRIGGER guard_total ON orders")
    for table, when in (("orders", "INSERT OR UPDATE"), ("order_items", "INSERT")):
        op.execute(
            f"CREATE CONSTRAINT TRIGGER guard_total AFTER {when} ON {table} "
            "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION guard_total()"
        )


def downgrade() -> None:
    raise NotImplementedError("Orders were changed and cancelled. Going back would lose money.")
