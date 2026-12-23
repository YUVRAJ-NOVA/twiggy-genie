"""Database tables. Carts, orders and users join in their own phases.

The rules here repeat what the loader checks. If any other code ever writes a contradictory
dish, Postgres itself refuses it.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, MetaData, SmallInteger, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TIMESTAMP
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from twiggy.dataset import Allergen, VegType


def _sql_list(values: type[Allergen] | type[VegType]) -> str:
    return ", ".join(f"'{v.value}'" for v in values)


class Table(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class RestaurantRow(Table):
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


class DishRow(Table):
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


class PolicyRow(Table):
    """Business rules that can change without new code. Old versions are kept, never edited."""

    __tablename__ = "policies"

    version: Mapped[int] = mapped_column(primary_key=True)
    rules: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
