"""friends who add their own dishes to one order"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a96d3f70b1c4"
down_revision: str | None = "e41a7c0d5b38"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOW = sa.text("now()")
TIME = sa.TIMESTAMP(timezone=True)

ME = """
CREATE FUNCTION me() RETURNS uuid LANGUAGE sql STABLE AS $$
  SELECT nullif(current_setting('twiggy.user_id', true), '')::uuid
$$
"""

# Whose dabba may I add to right now? Friends see nothing of the host except through functions
# like this one, so they can never read an address, a budget or an allergy.
MY_HOSTS = """
CREATE FUNCTION my_hosts() RETURNS SETOF uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT p.host_id FROM parties p JOIN party_seats s ON s.party_id = p.id
   WHERE s.user_id = me() AND p.closed_at IS NULL AND p.expires_at > now()
$$
"""

# The question of the cart, now for the one who eats the dish. Whoever pays may be a vegetarian
# while a friend has chicken, and a friend's allergy counts although it is not their order.
MAY_EAT = """
CREATE FUNCTION may_eat(owner uuid, dish text, eater uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT is_safe(d.veg_type, d.jain_friendly, d.allergens, u.diet, u.allergens)
     AND (eater <> owner
          OR is_safe(d.veg_type, d.jain_friendly, d.allergens, coalesce(c.diet, u.diet), c.avoid))
     AND r.is_open AND r.city = o.city
    FROM users u
    JOIN users o ON o.id = owner
    JOIN carts c ON c.user_id = o.id
    JOIN dishes d ON d.id = dish
    JOIN restaurants r ON r.id = d.restaurant_id
   WHERE u.id = eater
     AND (eater = owner OR EXISTS (
       SELECT FROM party_seats s JOIN parties p ON p.id = s.party_id
        WHERE s.user_id = eater AND p.host_id = owner))
     -- Nobody may use this to ask about strangers.
     AND (current_setting('role', true) IS DISTINCT FROM 'twiggy_user'
          OR owner = me() OR owner IN (SELECT my_hosts()))
$$
"""
GUARD_PARTY_ITEM = """
CREATE FUNCTION guard_party_item() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF may_eat(NEW.host_id, NEW.dish_id, NEW.eater_id) IS NOT TRUE THEN
    RAISE EXCEPTION 'dish % is not safe for this friend', NEW.dish_id USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$
"""
GUARD_ORDER_ITEM = """
CREATE OR REPLACE FUNCTION guard_order_item() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF may_eat(NEW.user_id, NEW.dish_id, coalesce(NEW.eater_id, NEW.user_id)) IS NOT TRUE THEN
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

# Checks the link and gives a seat in one step, so two people cannot take the last one.
TAKE_SEAT = """
CREATE FUNCTION take_seat(link text, called text, most integer) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $$
DECLARE party parties;
BEGIN
  SELECT * INTO party FROM parties
   WHERE code = link AND closed_at IS NULL AND expires_at > now() FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'closed' USING ERRCODE = 'TW002';
  ELSIF party.host_id = me() THEN
    RAISE EXCEPTION 'own' USING ERRCODE = 'TW002';
  ELSIF (SELECT count(*) FROM party_seats
          WHERE party_id = party.id AND user_id <> me()) >= most THEN
    RAISE EXCEPTION 'full' USING ERRCODE = 'TW002';
  END IF;
  INSERT INTO party_seats (party_id, user_id, name) VALUES (party.id, me(), called)
    ON CONFLICT (party_id, user_id) DO UPDATE SET name = excluded.name;
  RETURN party.id;
END $$
"""

# A friend changes the host's cart, so its version grows: a bill that the host has open no longer
# fits, and nobody pays for a dish that they have not seen. It also makes everyone wait in line.
TOUCH_PARTY = """
CREATE FUNCTION touch_party(host uuid) RETURNS TABLE (restaurant text, busy boolean)
LANGUAGE sql SECURITY DEFINER SET search_path FROM CURRENT AS $$
  UPDATE carts SET version = version + 1
   WHERE user_id = host AND host IN (SELECT my_hosts())
  RETURNING restaurant_id, changing IS NOT NULL
$$
"""

# For the host's own server code. The rules of the friends are needed to check their dishes. They
# never leave the server.
MY_PARTY = """
CREATE FUNCTION my_party() RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT jsonb_build_object(
    'open', (
      SELECT jsonb_build_object('code', p.code, 'host_name', p.host_name,
                                'expires_at', p.expires_at)
        FROM parties p
       WHERE p.host_id = me() AND p.closed_at IS NULL AND p.expires_at > now()),
    'friends', coalesce((
      SELECT jsonb_agg(jsonb_build_object(
               'id', f.user_id, 'name', f.name, 'done', f.done, 'here', f.here,
               'diet', u.diet, 'allergens', u.allergens) ORDER BY f.joined_at)
        FROM (SELECT DISTINCT ON (s.user_id) s.user_id, s.name, s.joined_at,
                     s.done_at IS NOT NULL AS done,
                     p.closed_at IS NULL AND p.expires_at > now() AS here
                FROM party_seats s JOIN parties p ON p.id = s.party_id
               WHERE p.host_id = me()
               ORDER BY s.user_id, p.created_at DESC) f
        JOIN users u ON u.id = f.user_id
       WHERE f.here OR EXISTS (
         SELECT FROM party_items i WHERE i.host_id = me() AND i.eater_id = f.user_id)), '[]'),
    'items', coalesce((
      SELECT jsonb_agg(jsonb_build_object(
               'eater_id', i.eater_id, 'quantity', i.quantity, 'dish', to_jsonb(d))
               ORDER BY i.added_at)
        FROM party_items i JOIN dishes d ON d.id = i.dish_id
       WHERE i.host_id = me()), '[]'))
   WHERE EXISTS (SELECT FROM parties WHERE host_id = me())
$$
"""

# For the badge "good for all". Only our own server asks this, and it sends out only yes or no.
PARTY_RULES = """
CREATE FUNCTION party_rules(host uuid) RETURNS TABLE (diet text, allergens text[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT u.diet, u.allergens FROM users u
   WHERE u.diet IS NOT NULL AND u.allergens IS NOT NULL
     AND (host = me() OR host IN (SELECT my_hosts()))
     AND (u.id = host OR u.id IN (
       SELECT s.user_id FROM party_seats s JOIN parties p ON p.id = s.party_id
        WHERE p.host_id = host AND p.closed_at IS NULL))
$$
"""

# What a friend may know: names, dishes and how far the order is.
FRIENDS_VIEW = """
CREATE FUNCTION friends_view(link text) RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT jsonb_build_object(
    'host_id', p.host_id, 'host_name', p.host_name, 'city', p.city,
    'is_open', p.closed_at IS NULL AND p.expires_at > now(),
    'restaurant_id', c.restaurant_id, 'busy', c.changing IS NOT NULL,
    'diet', u.diet, 'allergens', u.allergens,
    'seats', (
      SELECT jsonb_agg(jsonb_build_object('id', o.user_id, 'name', o.name,
               'done', o.done_at IS NOT NULL) ORDER BY o.joined_at)
        FROM party_seats o WHERE o.party_id = p.id),
    'items', CASE WHEN p.closed_at IS NULL THEN coalesce((
      SELECT jsonb_agg(jsonb_build_object(
               'eater_id', i.eater_id, 'dish_id', i.dish_id, 'quantity', i.quantity)
               ORDER BY i.added_at)
        FROM (SELECT NULL::uuid AS eater_id, dish_id, quantity, added_at
                FROM cart_items WHERE user_id = p.host_id
              UNION ALL
              SELECT eater_id, dish_id, quantity, added_at
                FROM party_items WHERE host_id = p.host_id) i), '[]') ELSE '[]' END,
    'order', (
      SELECT jsonb_build_object('restaurant', o.restaurant_name, 'kitchen_at', o.kitchen_at,
               'minutes', o.minutes, 'prep_minutes', o.prep_minutes,
               'seconds_per_minute', o.seconds_per_minute, 'cancelled_at', o.cancelled_at,
               'now', clock_timestamp(), 'lines', (
                 SELECT jsonb_agg(jsonb_build_object('eater_id', i.eater_id, 'name', i.name,
                          'food', i.food, 'quantity', i.quantity, 'price', i.price)
                          ORDER BY i.place)
                   FROM order_items i WHERE i.order_id = o.id AND i.revision = o.revision))
        FROM orders o WHERE o.id = p.order_id))
    FROM parties p
    JOIN party_seats s ON s.party_id = p.id AND s.user_id = me()
    JOIN users u ON u.id = s.user_id
    LEFT JOIN carts c ON c.user_id = p.host_id
   WHERE p.code = link
$$
"""

# The bell rings for everyone at the party.
RING_FRIENDS = """
CREATE FUNCTION ring_friends() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $$
DECLARE
  bell text := 'twiggy_' || TG_TABLE_SCHEMA;
  row_now jsonb := to_jsonb(coalesce(NEW, OLD));
BEGIN
  IF TG_TABLE_NAME IN ('parties', 'party_seats') THEN
    PERFORM pg_notify(bell, host_id::text) FROM parties
     WHERE id = (row_now ->> CASE TG_TABLE_NAME WHEN 'parties' THEN 'id' ELSE 'party_id' END)::uuid;
  END IF;
  IF TG_TABLE_NAME = 'party_seats' THEN
    PERFORM pg_notify(bell, row_now ->> 'user_id');
  END IF;
  PERFORM pg_notify(bell, s.user_id::text)
     FROM party_seats s JOIN parties p ON p.id = s.party_id
    WHERE CASE TG_TABLE_NAME
            WHEN 'parties' THEN p.id = (row_now ->> 'id')::uuid
            WHEN 'party_seats' THEN p.id = (row_now ->> 'party_id')::uuid
            WHEN 'orders' THEN p.order_id = row_now ->> 'id'
            ELSE p.host_id = (row_now ->> 'user_id')::uuid AND p.closed_at IS NULL
          END;
  RETURN NULL;
END $$
"""


def upgrade() -> None:
    op.create_table(
        "parties",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("host_id", sa.Uuid(), nullable=False, comment="Pays and says yes"),
        sa.Column("host_name", sa.Text(), nullable=False),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False, comment="The secret part of the link"),
        sa.Column("created_at", TIME, server_default=NOW, nullable=False),
        sa.Column("expires_at", TIME, nullable=False),
        sa.Column("closed_at", TIME, nullable=True, comment="Ordered, or the host stopped it"),
        sa.Column("order_id", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "expires_at <= created_at + interval '1 day'", name=op.f("ck_parties_short_life")
        ),
        sa.CheckConstraint(
            "char_length(host_name) BETWEEN 1 AND 24", name=op.f("ck_parties_host_name")
        ),
        sa.ForeignKeyConstraint(
            ["host_id"], ["users.id"], name=op.f("fk_parties_host_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_parties_order_id_orders"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parties")),
        sa.UniqueConstraint("code", name=op.f("uq_parties_code")),
    )
    op.create_index(
        "ix_parties_one_open",
        "parties",
        ["host_id"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    op.create_index("ix_parties_order_id", "parties", ["order_id"])
    op.create_table(
        "party_seats",
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("joined_at", TIME, server_default=NOW, nullable=False),
        sa.Column("done_at", TIME, nullable=True, comment="This friend has chosen everything"),
        sa.CheckConstraint("char_length(name) BETWEEN 1 AND 24", name=op.f("ck_party_seats_name")),
        sa.ForeignKeyConstraint(
            ["party_id"],
            ["parties.id"],
            name=op.f("fk_party_seats_party_id_parties"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_party_seats_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("party_id", "user_id", name=op.f("pk_party_seats")),
    )
    op.create_index("ix_party_seats_user_id", "party_seats", ["user_id"])
    op.create_table(
        "party_items",
        sa.Column("host_id", sa.Uuid(), nullable=False),
        sa.Column("eater_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Text(), nullable=False),
        sa.Column("restaurant_id", sa.Text(), nullable=False),
        sa.Column("quantity", sa.SmallInteger(), nullable=False),
        sa.Column("added_at", TIME, server_default=sa.text("clock_timestamp()"), nullable=False),
        sa.CheckConstraint("quantity BETWEEN 1 AND 100", name=op.f("ck_party_items_quantity")),
        sa.CheckConstraint("eater_id <> host_id", name=op.f("ck_party_items_a_friend")),
        # One order comes from one restaurant, for the friends too.
        sa.ForeignKeyConstraint(
            ["host_id", "restaurant_id"],
            ["carts.user_id", "carts.restaurant_id"],
            name=op.f("fk_party_items_host_id_carts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            name=op.f("fk_party_items_dish_id_dishes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["eater_id"],
            ["users.id"],
            name=op.f("fk_party_items_eater_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("host_id", "eater_id", "dish_id", name=op.f("pk_party_items")),
    )
    op.create_index("ix_party_items_eater_id", "party_items", ["eater_id"])

    op.add_column(
        "order_items",
        sa.Column("eater_id", sa.Uuid(), nullable=True, comment="Empty: whoever ordered"),
    )
    op.add_column(
        "order_items",
        sa.Column("eater_name", sa.Text(), nullable=True, comment="Copied, for splitting the bill"),
    )
    # Two people may want the same dish, so the place on the bill now tells two lines apart.
    op.drop_constraint(op.f("pk_order_items"), "order_items", type_="primary")
    op.create_primary_key(op.f("pk_order_items"), "order_items", ["order_id", "revision", "place"])

    for function in (ME, MY_HOSTS, MAY_EAT, GUARD_PARTY_ITEM, GUARD_ORDER_ITEM, TAKE_SEAT):
        op.execute(function)
    for function in (TOUCH_PARTY, MY_PARTY, PARTY_RULES, FRIENDS_VIEW, RING_FRIENDS):
        op.execute(function)
    op.execute(
        "CREATE TRIGGER guard_party_item BEFORE INSERT OR UPDATE ON party_items "
        "FOR EACH ROW EXECUTE FUNCTION guard_party_item()"
    )
    for table in ("parties", "party_seats", "carts", "orders"):
        op.execute(
            f"CREATE TRIGGER ring_friends AFTER INSERT OR UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION ring_friends()"
        )

    op.execute(
        "GRANT SELECT, INSERT (host_id, host_name, city, code, expires_at), "
        "UPDATE (closed_at, order_id) ON parties TO twiggy_user"
    )
    op.execute("GRANT SELECT, DELETE, UPDATE (done_at) ON party_seats TO twiggy_user")
    op.execute(
        "GRANT SELECT, DELETE, INSERT (host_id, eater_id, dish_id, restaurant_id, quantity), "
        "UPDATE (quantity) ON party_items TO twiggy_user"
    )
    for table in ("parties", "party_seats", "party_items"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY only_the_host ON parties TO twiggy_user "
        "USING (host_id = me()) WITH CHECK (host_id = me())"
    )
    mine = "user_id = me() OR party_id IN (SELECT id FROM parties WHERE host_id = me())"
    for action in ("SELECT", "DELETE"):
        op.execute(
            f"CREATE POLICY mine_or_i_am_the_host_{action.lower()} ON party_seats "
            f"FOR {action} TO twiggy_user USING ({mine})"
        )
    op.execute(
        "CREATE POLICY only_my_seat ON party_seats FOR UPDATE TO twiggy_user "
        "USING (user_id = me()) WITH CHECK (user_id = me())"
    )
    my_plate = "host_id = me() OR (eater_id = me() AND host_id IN (SELECT my_hosts()))"
    op.execute(
        "CREATE POLICY my_plate_or_i_am_the_host ON party_items TO twiggy_user "
        f"USING ({my_plate}) WITH CHECK ({my_plate})"
    )


def downgrade() -> None:
    raise NotImplementedError("Orders of friends were placed. Going back would lose their names.")
