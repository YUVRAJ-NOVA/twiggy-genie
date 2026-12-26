"""Our own database tables.

The rules here repeat what the loader checks. If any other code ever writes a contradictory
dish, Postgres itself refuses it.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TIMESTAMP
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from twiggy.dataset import Allergen, VegType
from twiggy.safety import Diet


def _sql_list(values: type[StrEnum]) -> str:
    return ", ".join(f"'{v.value}'" for v in values.__members__.values())


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class RestaurantRow(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("price_band BETWEEN 1 AND 4", name="price_band"),
        CheckConstraint("lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name="position"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text, index=True)
    cuisine: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, comment="Untrusted. Never send to the AI.")
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str] = mapped_column(Text)
    is_open: Mapped[bool]
    price_band: Mapped[int] = mapped_column(SmallInteger)

    dishes: Mapped[list["DishRow"]] = relationship(back_populates="restaurant")


class DishRow(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint(f"veg_type IN ({_sql_list(VegType)})", name="veg_type"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="spice_level"),
        CheckConstraint("price > 0", name="price"),
        CheckConstraint("prep_minutes > 0", name="prep_minutes"),
        CheckConstraint(
            f"allergens <@ ARRAY[{_sql_list(Allergen)}]::text[]", name="known_allergens"
        ),
        CheckConstraint(
            "veg_type <> 'veg' OR NOT allergens && ARRAY['egg', 'shellfish']::text[]",
            name="veg_has_no_egg_or_shellfish",
        ),
        CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name="jain_is_veg"),
        Index("ix_dishes_allergens", "allergens", postgresql_using="gin"),
        # Lets a cart line point to a dish and its restaurant together.
        UniqueConstraint("id", "restaurant_id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    food: Mapped[str] = mapped_column(Text, index=True, comment="Same for every size of a dish")
    veg_type: Mapped[str] = mapped_column(Text)
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int] = mapped_column(SmallInteger)
    allergens: Mapped[list[str]] = mapped_column(ARRAY(Text))
    price: Mapped[int] = mapped_column(comment="Whole rupees")
    prep_minutes: Mapped[int] = mapped_column(SmallInteger)
    rating: Mapped[float]

    restaurant: Mapped[RestaurantRow] = relationship(back_populates="dishes")


class PolicyRow(Base):
    """Business rules that can change without new code. Old versions are kept, never edited."""

    __tablename__ = "policies"

    version: Mapped[int] = mapped_column(primary_key=True)
    rules: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )


class UserRow(Base):
    """One person. People who sign up on the website also have a row in auth_users.

    Postgres lets the role "twiggy_user" see only the row of the person it works for.
    """

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"diet IN ({_sql_list(Diet)})", name="diet"),
        CheckConstraint(
            f"allergens <@ ARRAY[{_sql_list(Allergen)}]::text[]", name="known_allergens"
        ),
        CheckConstraint("budget > 0", name="budget"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    auth_id: Mapped[str | None] = mapped_column(
        ForeignKey("auth_users.id", ondelete="CASCADE"),
        unique=True,
        comment="Empty for test users. Deleting the account deletes everything of this user.",
    )
    diet: Mapped[str | None] = mapped_column(Text, comment="Empty: not asked yet")
    allergens: Mapped[list[str] | None] = mapped_column(
        ARRAY(Text), comment="Empty: not asked yet. An empty list: this person has none."
    )
    city: Mapped[str | None] = mapped_column(Text, comment="Where this person is now")
    budget: Mapped[int | None] = mapped_column(comment="Whole rupees for a whole order")
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    delete_after: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), index=True, comment="Only for test users"
    )


class UserPlaceRow(Base):
    """One address per city, so an address can never be used in the wrong city, and someone who
    comes back finds the old one again."""

    __tablename__ = "user_places"
    __table_args__ = (
        CheckConstraint("(lat IS NULL) = (lng IS NULL)", name="whole_position"),
        CheckConstraint("lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name="position"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    city: Mapped[str] = mapped_column(Text, primary_key=True)
    address: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None]
    lng: Mapped[float | None]


class UserEventRow(Base):
    """What was changed, when, and through which door. Nobody can edit or delete a line, so a
    person can see if someone else, or an AI assistant, did something."""

    __tablename__ = "user_events"
    __table_args__ = (Index("ix_user_events_newest", "user_id", text("at DESC")),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.clock_timestamp()
    )
    kind: Mapped[str] = mapped_column(Text)
    what: Mapped[str] = mapped_column(Text, comment="For example the allergen or the key's name")
    by: Mapped[str] = mapped_column(Text, comment="website, or the name of a key")


class UserTokenRow(Base):
    """Keys for AI assistants. Only a hash is stored, so a stolen database holds no usable key."""

    __tablename__ = "user_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(Text)
    hash: Mapped[str] = mapped_column(Text, unique=True)
    ending: Mapped[str] = mapped_column(Text, comment="Last 4 letters, to tell keys apart")
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))


class CartRow(Base):
    """One cart per person. The row stays when the cart is emptied, so a version is never used
    twice: a confirmation made for an old cart can never fit a new one."""

    __tablename__ = "carts"
    __table_args__ = (
        CheckConstraint(f"diet IN ({_sql_list(Diet)})", name="diet"),
        CheckConstraint(f"avoid <@ ARRAY[{_sql_list(Allergen)}]::text[]", name="known_allergens"),
        UniqueConstraint("user_id", "restaurant_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    restaurant_id: Mapped[str | None] = mapped_column(
        ForeignKey("restaurants.id", ondelete="SET NULL"),
        comment="One order comes from one restaurant. Empty when the cart is empty.",
    )
    version: Mapped[int] = mapped_column(server_default="1", comment="Grows with every change")
    diet: Mapped[str | None] = mapped_column(Text, comment="Only for this order, only stricter")
    avoid: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default="{}", comment="Only for this order, on top of the profile"
    )
    changing: Mapped[str | None] = mapped_column(
        ForeignKey("orders.id"),
        comment="Not empty: this is no new cart, but a change of that order",
    )


class CartItemRow(Base):
    """Prices are not stored here. The menu decides them until the order is placed.

    A trigger refuses every dish that is unsafe for the owner. See the cart migration.
    """

    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 100", name="quantity"),
        # Together these two make a cart with dishes from two restaurants impossible.
        ForeignKeyConstraint(
            ["user_id", "restaurant_id"],
            ["carts.user_id", "carts.restaurant_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            ondelete="CASCADE",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    dish_id: Mapped[str] = mapped_column(Text, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(SmallInteger)
    added_by: Mapped[str] = mapped_column(Text, comment="website, or the name of a key")
    added_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.clock_timestamp()
    )


class PartyRow(Base):
    """Friends order together. The host shares a link, pays, and is the only one who says yes."""

    __tablename__ = "parties"
    __table_args__ = (
        CheckConstraint("expires_at <= created_at + interval '1 day'", name="short_life"),
        CheckConstraint("char_length(host_name) BETWEEN 1 AND 24", name="host_name"),
        Index(
            "ix_parties_one_open",
            "host_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
        Index("ix_parties_order_id", "order_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    host_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), comment="Pays and says yes"
    )
    host_name: Mapped[str] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text)
    code: Mapped[str] = mapped_column(Text, unique=True, comment="The secret part of the link")
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), comment="Ordered, or the host stopped it"
    )
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"))


class PartySeatRow(Base):
    """A friend at the party. Someone without an account is a user who is deleted after a day."""

    __tablename__ = "party_seats"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 1 AND 24", name="name"),
        Index("ix_party_seats_user_id", "user_id"),
    )

    party_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("parties.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(Text)
    joined_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=func.now())
    done_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), comment="This friend has chosen everything"
    )


class PartyItemRow(Base):
    """What a friend wants, in the host's cart. A trigger checks it against the friend's own diet
    and allergies, not against those of the host."""

    __tablename__ = "party_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 100", name="quantity"),
        CheckConstraint("eater_id <> host_id", name="a_friend"),
        ForeignKeyConstraint(
            ["host_id", "restaurant_id"],
            ["carts.user_id", "carts.restaurant_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            ondelete="CASCADE",
        ),
        Index("ix_party_items_eater_id", "eater_id"),
    )

    host_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    eater_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(Text, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(SmallInteger)
    added_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.clock_timestamp()
    )


class ConfirmationRow(Base):
    """One bill that was shown. Its id works once, for a few minutes, for exactly that bill."""

    __tablename__ = "confirmations"
    __table_args__ = (
        CheckConstraint("total > 0", name="total"),
        CheckConstraint("expires_at <= created_at + interval '1 hour'", name="short_life"),
        Index("ix_confirmations_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    hash: Mapped[str] = mapped_column(Text, unique=True)
    fingerprint: Mapped[str] = mapped_column(
        Text, comment="Of the dishes, amounts, prices, address and rules that were shown"
    )
    total: Mapped[int]
    made_by: Mapped[str] = mapped_column(Text, comment="website, or the name of a key")
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True))
    asked_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), comment="When a second yes was asked for, for a large amount"
    )
    used_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    order_id: Mapped[str | None] = mapped_column(
        Text, comment="The order it changes. For a new order, filled in when it is used"
    )


class OrderRow(Base):
    """Names, prices and the address are copied, so an old order never changes with the menu.

    A trigger accepts an order, or a change of it, only together with an unused confirmation. The
    status is not stored: it follows from the times. See the migrations.
    """

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("total > 0", name="total"),
        CheckConstraint("prep_minutes BETWEEN 1 AND minutes", name="minutes"),
        CheckConstraint("seconds_per_minute BETWEEN 1 AND 60", name="seconds_per_minute"),
        CheckConstraint("kitchen_at >= placed_at", name="kitchen_at"),
        UniqueConstraint("id", "user_id"),
        Index("ix_orders_newest", "user_id", text("placed_at DESC")),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, comment="Short, to read out loud")
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    confirmation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("confirmations.id"), unique=True)
    revision: Mapped[int] = mapped_column(SmallInteger, server_default="1")
    restaurant_id: Mapped[str] = mapped_column(Text)
    restaurant_name: Mapped[str] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    total: Mapped[int]
    minutes: Mapped[int] = mapped_column(SmallInteger, comment="Promised delivery time")
    prep_minutes: Mapped[int] = mapped_column(SmallInteger)
    seconds_per_minute: Mapped[int] = mapped_column(
        SmallInteger,
        comment="60 is real time. Less makes the kitchen and the ride faster, for demos",
    )
    diet: Mapped[str] = mapped_column(Text, comment="The rules this order was checked against")
    avoid: Mapped[list[str]] = mapped_column(ARRAY(Text))
    placed_by: Mapped[str] = mapped_column(Text, comment="website, or the name of a key")
    placed_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=func.now())
    kitchen_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        comment="When the kitchen starts. Until then the order can change",
    )
    held_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    changed_by: Mapped[str | None] = mapped_column(Text, comment="Who changed it last")


class OrderItemRow(Base):
    """A change adds lines with the next revision. The old ones stay."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 100", name="quantity"),
        ForeignKeyConstraint(
            ["order_id", "user_id"], ["orders.id", "orders.user_id"], ondelete="CASCADE"
        ),
    )

    order_id: Mapped[str] = mapped_column(Text, primary_key=True)
    revision: Mapped[int] = mapped_column(SmallInteger, primary_key=True, server_default="1")
    place: Mapped[int] = mapped_column(
        SmallInteger, primary_key=True, comment="Same order as in the cart"
    )
    dish_id: Mapped[str] = mapped_column(Text)
    user_id: Mapped[uuid.UUID]
    eater_id: Mapped[uuid.UUID | None] = mapped_column(comment="Empty: whoever ordered")
    eater_name: Mapped[str | None] = mapped_column(Text, comment="Copied, for splitting the bill")
    name: Mapped[str] = mapped_column(Text)
    food: Mapped[str] = mapped_column(Text)
    veg_type: Mapped[str] = mapped_column(Text)
    allergens: Mapped[list[str]] = mapped_column(ARRAY(Text))
    quantity: Mapped[int] = mapped_column(SmallInteger)
    price: Mapped[int]


class OrderPaymentRow(Base):
    """The ledger. A trigger writes it, so the sum always equals what the order costs now.

    This is a simulation: no bank or card is involved. A real payment service would confirm each
    of these lines.
    """

    __tablename__ = "order_payments"
    __table_args__ = (
        CheckConstraint("amount <> 0", name="amount"),
        CheckConstraint("reason IN ('order', 'change', 'cancel')", name="reason"),
        ForeignKeyConstraint(
            ["order_id", "user_id"], ["orders.id", "orders.user_id"], ondelete="CASCADE"
        ),
        Index("ix_order_payments_order_id", "order_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    order_id: Mapped[str] = mapped_column(Text)
    user_id: Mapped[uuid.UUID]
    amount: Mapped[int] = mapped_column(comment="Whole rupees. Below zero: money back")
    reason: Mapped[str] = mapped_column(Text)
    by: Mapped[str] = mapped_column(Text, comment="website, or the name of a key")
    at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.clock_timestamp()
    )


class ChatRow(Base):
    """One conversation with Genie."""

    __tablename__ = "chats"
    __table_args__ = (
        UniqueConstraint("id", "user_id"),
        Index("ix_chats_user_id_created_at", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    memory: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        server_default=text("'{}'"),
        comment="The question that is open, and allergies mentioned in this chat",
    )
    busy_until: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), comment="Genie answers one message at a time"
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )


class ChatMessageRow(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("by IN ('person', 'genie')", name="by"),
        ForeignKeyConstraint(
            ["chat_id", "user_id"], ["chats.id", "chats.user_id"], ondelete="CASCADE"
        ),
        Index("ix_chat_messages_chat_id_created_at", "chat_id", "created_at"),
        Index("ix_chat_messages_user_id_created_at", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    chat_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    by: Mapped[str] = mapped_column(Text)
    parts: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, comment="What the page shows: text, dishes, a bill, the steps"
    )
    model: Mapped[str | None] = mapped_column(Text, comment="Empty: answered without an AI model")
    calls: Mapped[int] = mapped_column(server_default="0", comment="Calls to an AI model")
    tokens_in: Mapped[int] = mapped_column(server_default="0")
    tokens_out: Mapped[int] = mapped_column(server_default="0")
    dollars: Mapped[Decimal] = mapped_column(Numeric(12, 8), server_default="0")
    milliseconds: Mapped[int] = mapped_column(server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("clock_timestamp()")
    )
