"""Delivery time = cooking time + straight-line travel time."""

from collections.abc import Iterable
from math import asin, cos, radians, sin, sqrt
from typing import NamedTuple

from twiggy.dataset import Restaurant

EARTH_RADIUS_KM = 6371.0


class Point(NamedTuple):
    lat: float
    lng: float


def distance_km(a: Point, b: Point) -> float:
    lat1, lng1, lat2, lng2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(h))


def city_centre(restaurants: Iterable[Restaurant]) -> Point:
    """Used until the person saves an address."""
    points = [(r.lat, r.lng) for r in restaurants]
    return Point(sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points))


def delivery_minutes(prep_minutes: int, km: float, speed_kmh: float) -> int:
    return round(prep_minutes + km / speed_kmh * 60)
