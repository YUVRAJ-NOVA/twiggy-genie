"""Our own database tables. Orders join in their own phase.

The rules here repeat what the loader checks. If any other code ever writes a contradictory
dish, Postgres itself refuses it.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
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


def _sql_list(values: type[Allergen] | type[VegType] | type[Diet]) -> str:
    return ", ".join(f"'{v.value}'" for v in values)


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
