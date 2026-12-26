"""What an AI assistant gets to see: short, typed, and nothing that a stranger wrote.

Restaurant descriptions are missing on purpose. Some hold instructions meant to trick an AI.
"""

from pydantic import BaseModel

from twiggy.carts import Cart, Customer
from twiggy.dataset import Allergen, VegType
from twiggy.explore import PlateDish
from twiggy.orders import Bill, BillLine, Order, OrderStatus
from twiggy.safety import Diet
from twiggy.search import FoundDish, FoundRestaurant, Limit

WISHES = {
    Limit.TEXT: "this food",
    Limit.CUISINE: "this cuisine",
    Limit.PRICE: "a low price",
    Limit.MINUTES: "fast delivery",
    Limit.RATING: "a high rating",
    Limit.SPICE: "this spice level",
    Limit.SIZE: "this size",
}


class CheckedFor(BaseModel):
    """The saved profile. Every dish in an answer was checked against it by the server."""

    city: str
    diet: Diet
    allergies: list[Allergen]
    budget: int | None


class DishView(BaseModel):
    dish_id: str
    name: str
    price: int
    minutes: int
    """Until it arrives: cooking plus the ride."""
    spice: int
    """0 is not spicy, 5 is very hot."""
    rating: float
    veg_type: VegType
    allergens: list[Allergen]
    restaurant: str | None = None
    misses: list[str] = []
    """Only for near matches: which of the wishes this dish does not meet."""


class RestaurantView(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    rating: float
    distance_km: float
    dishes: list[DishView]


class SearchView(BaseModel):
    checked_for: CheckedFor
    matches: int
    restaurants: list[RestaurantView]
    near_matches: list[RestaurantView]
    """Safe, but they miss one of the wishes. Only filled if nothing matches."""
    hidden_for_safety: dict[str, int]
    """How many matching dishes were left out, by reason."""
    notes: list[str]


class NotForYou(BaseModel):
    name: str
    why: str


class MenuView(BaseModel):
    checked_for: CheckedFor
    restaurant_id: str
    restaurant: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    price_band: int
    """1 is simple, 4 is expensive. The prices of the dishes are exact."""
    dishes: list[DishView]
    not_for_you: list[NotForYou]
    """On the menu, but blocked for this person. They cannot be added."""
    notes: list[str]


class LineView(BaseModel):
    dish_id: str
    name: str
    quantity: int
    price: int
    line_total: int
    for_a_friend: bool = False
    """A friend chose this through a shared link. Only the friend or the website can change it."""
    problems: list[str] = []
    safe_instead: list[DishView] = []


class ChangeView(BaseModel):
    order_id: str
    paid: int
    difference: int
    """Above zero: still to pay. Below zero: money back."""
    seconds_left: int | None = None


class CartView(BaseModel):
    restaurant: str | None
    lines: list[LineView]
    total: int
    minutes: int | None
    budget: int | None
    over_budget_by: int
    can_order: bool
    only_this_order: list[str]
    """Extra rules for this cart, on top of the profile."""
    changes_order: ChangeView | None
    goes_well_with: list[DishView]
    next_step: str


class BillView(BaseModel):
    confirmation_id: str
    valid_for_seconds: int
    restaurant: str
    lines: list[LineView]
    total: int
    minutes: int
    deliver_to: str
    warnings: list[str]
    checked_for: CheckedFor
    changes_order: ChangeView | None
    next_step: str


class OrderView(BaseModel):
    order_id: str
    status: OrderStatus
    on_hold: bool
    restaurant: str
    lines: list[LineView]
    total: int
    refunded: int
    minutes_left: int
    deliver_to: str
    can_change_for_seconds: int
    can_cancel: bool
    warnings: list[str]
    next_step: str


def checked_for(customer: Customer) -> CheckedFor:
    return CheckedFor(
        city=customer.rules.city,
        diet=customer.rules.diet,
        allergies=sorted(customer.rules.avoid),
        budget=customer.budget,
    )


def dish_view(dish: FoundDish | PlateDish) -> DishView:
    shared = dish.model_dump(include=set(DishView.model_fields))
    misses = [WISHES[limit] for limit in dish.misses] if isinstance(dish, FoundDish) else []
    return DishView.model_validate({**shared, "dish_id": dish.id, "misses": misses})


def restaurant_view(found: FoundRestaurant) -> RestaurantView:
    return RestaurantView(
        restaurant_id=found.id,
        name=found.name,
        cuisine=found.cuisine,
        rating=found.rating,
        distance_km=found.distance_km,
        dishes=[dish_view(d) for d in found.dishes],
    )


def cart_view(cart: Cart) -> CartView:
    changing = cart.changing
    if cart.lines and not cart.can_order:
        step = "Tell the person which dish has a problem and offer a safe one instead."
    elif cart.lines and cart.over_budget_by:
        step = f"Say that this is ₹{cart.over_budget_by} over the budget. If that is fine, call "
        step += "preview_order."
    elif cart.lines:
        step = "Ask if anything is missing. If not, call preview_order."
    elif changing:
        step = "Add the new dish. If the person wants none, the order stays as it was."
    else:
        step = "The cart is empty. Search for something first."
    extra = cart.only_this_order
    return CartView(
        restaurant=cart.restaurant.name if cart.restaurant else None,
        lines=[
            LineView(
                dish_id=line.dish_id,
                name=line.name,
                quantity=line.quantity,
                price=line.price,
                line_total=line.price * line.quantity,
                for_a_friend=line.eater is not None,
                problems=[p.detail for p in line.problems],
                safe_instead=[dish_view(d) for d in line.instead],
            )
            for line in cart.lines
        ],
        total=cart.total,
        minutes=cart.minutes,
        budget=cart.budget,
        over_budget_by=cart.over_budget_by,
        can_order=cart.can_order,
        only_this_order=[
            *([f"{extra.diet} only"] if extra.diet else []),
            *(f"no {a.replace('_', ' ')}" for a in extra.avoid),
        ],
        changes_order=ChangeView(
            order_id=changing.order_id,
            paid=changing.paid,
            difference=cart.total - changing.paid,
            seconds_left=changing.seconds_left,
        )
        if changing
        else None,
        goes_well_with=[dish_view(d) for d in cart.more[:3]],
        next_step=step,
    )


def _lines(lines: list[BillLine]) -> list[LineView]:
    return [
        LineView(
            dish_id=line.dish_id,
            name=line.name,
            quantity=line.quantity,
            price=line.price,
            line_total=line.price * line.quantity,
            for_a_friend=line.eater is not None,
        )
        for line in lines
    ]


def _deliver_to(address: str | None, city: str) -> str:
    return f"{address}, {city}" if address else f"{city} (no address saved yet)"


def bill_view(bill: Bill) -> BillView:
    change = bill.change
    return BillView(
        confirmation_id=bill.confirmation_id,
        valid_for_seconds=bill.seconds_left,
        restaurant=bill.restaurant.name,
        lines=_lines(bill.lines),
        total=bill.total,
        minutes=bill.minutes,
        deliver_to=_deliver_to(bill.address, bill.city),
        warnings=[q.detail for q in bill.ask_again],
        checked_for=CheckedFor(
            city=bill.city,
            diet=bill.safety.diet,
            allergies=bill.safety.avoid,
            budget=bill.budget,
        ),
        changes_order=ChangeView(
            order_id=change.order_id, paid=change.paid, difference=change.difference
        )
        if change
        else None,
        next_step="Nothing is ordered yet. Show the person the dishes, the total, the address and "
        "any warnings, then stop and wait for their answer. Only after a clear yes to exactly "
        "this bill, call place_order with this confirmation_id.",
    )


def order_view(order: Order) -> OrderView:
    steps = {
        OrderStatus.PLACED: "Tell the person that it is ordered, and that it can still be changed "
        f"or cancelled for {order.change_seconds_left} seconds.",
        OrderStatus.ACCEPTED: "It can still be cancelled for a moment, but not changed.",
        OrderStatus.CANCELLED: f"₹{order.refunded} went back to the person.",
        OrderStatus.DELIVERED: "It has arrived.",
    }
    return OrderView(
        order_id=order.id,
        status=order.status,
        on_hold=order.on_hold,
        restaurant=order.restaurant.name,
        lines=_lines(order.lines),
        total=order.total,
        refunded=order.refunded,
        minutes_left=order.minutes_left,
        deliver_to=_deliver_to(order.address, order.city),
        can_change_for_seconds=order.change_seconds_left,
        can_cancel=order.can_cancel,
        warnings=order.warnings,
        next_step=steps.get(order.status, "It can no longer be changed or cancelled."),
    )
