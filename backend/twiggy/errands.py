"""Everything Genie does besides finding food: orders in progress, the profile and the account.

The website and Genie share these rules:

- What makes someone safer, or is easy to take back, happens at once: a new allergy, a stricter
  diet, a smaller budget, a new name for the greeting.
- Everything else waits for a yes that our own code reads. The question names what is given up,
  and the database refuses the change if that is no longer true.
- A model can only ask for an errand. It never learns the address, the allergies, the email or the
  keys, and passwords are typed into the website's own form.
- What was done is told by code, from the answer of the database. So Genie cannot say that the
  kitchen is cooking while it waits.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import replace
from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError

from twiggy.accounts import (
    Address,
    Budget,
    Leaving,
    NotAgreed,
    Profile,
    ProfileChange,
    change_profile,
    read_profile,
)
from twiggy.assistant_views import OrderView, order_view
from twiggy.carts import empty_cart
from twiggy.chats import Open, read_rules
from twiggy.dataset import Allergen
from twiggy.honest import amounts
from twiggy.offers import Than
from twiggy.orders import (
    NoOrder,
    NoSuchOrder,
    Order,
    OrderRefused,
    OrderStatus,
    go_on,
    hold,
    list_orders,
    read_order,
)
from twiggy.safety import Diet, is_looser

if TYPE_CHECKING:
    from twiggy.genie import Turn

BY = "Genie"
"""The history of the account shows that a change came through the chat."""
BUDGETS = (200, 300, 500, 800)
DIET = {Diet.VEG: "Veg", Diet.JAIN: "Jain", Diet.EGGETARIAN: "Veg+egg", Diet.NONVEG: "Non-veg"}
DONE = (OrderStatus.CANCELLED, OrderStatus.DELIVERED)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class AccountChange(BaseModel):
    """Only the fields that should change."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = Field(None, description="What the person wants to be called")
    city: str | None = Field(None, max_length=40, description="The city to deliver in from now on")
    budget: Budget | None = Field(None, description="Usual limit for a whole order, in rupees")
    no_budget: bool = Field(False, description="true removes the budget")
    diet: Diet | None = None
    avoid: list[Allergen] = Field(
        [],
        max_length=len(Allergen),
        description="Allergies to save for every future order. Not for one guest or one day",
    )
    allow: list[Allergen] = Field(
        [], max_length=len(Allergen), description="Saved allergies that are over"
    )


class Page(StrEnum):
    """What Genie can put on the screen. The page itself fetches what is private."""

    ME = "me"
    ORDERS = "orders"
    ASSISTANTS = "assistants"
    CHANGES = "changes"
    HELP = "help"
    FRIENDS = "friends"
    RESTAURANTS = "restaurants"
    ADDRESS = "address"
    NAME = "name"
    CITY = "city"
    DIET = "diet"
    ALLERGIES = "allergies"
    BUDGET = "budget"
    PASSWORD = "password"  # noqa: S105
    SIGN_OUT = "sign_out"
    DELETE_ACCOUNT = "delete_account"


class ForTheOrder(StrEnum):
    START_COOKING = "start_cooking"
    HOLD = "hold"
    GO_ON = "go_on"


def word(allergen: str) -> str:
    return "nuts" if allergen == Allergen.TREE_NUT else allergen


class Errands:
    def __init__(self, turn: Turn) -> None:
        self.turn = turn
        self.engine = turn.genie.engine

    # ---------- small helpers ----------

    async def _act[T](self, name: str, given: dict[str, Any], do: Callable[[], Awaitable[T]]) -> T:
        """Runs one step of ours and shows it in the trace, like a tool."""
        turn = self.turn
        step = {"tool": name, "input": given, "state": "running", "label": "", "ms": 0}
        turn.steps.append(step)
        turn.show("steps", turn.steps)
        started = time.perf_counter()
        good = False
        try:
            answer = await do()
            good = True
            return answer
        finally:
            step |= {
                "state": "done" if good else "refused",
                "label": turn.genie.lines.did[name],
                "ms": round((time.perf_counter() - started) * 1000),
            }
            turn.show("steps", turn.steps)

    def _next(self, *ideas: str) -> None:
        self.turn.suggest(*ideas)

    # ---------- orders ----------

    async def _order(self, order_id: str | None = None) -> Order | None:
        turn = self.turn
        if order_id:
            try:
                return await read_order(self.engine, turn.counter, turn.person, order_id.strip())
            except NoSuchOrder:
                return None
        orders = await list_orders(self.engine, turn.counter, turn.person, count=1)
        return orders[0] if orders else None

    def show_order(self, found: Order | OrderView, *, line: str | None = None) -> None:
        """The card, one honest sentence, and what is still possible."""
        order = order_view(found) if isinstance(found, Order) else found
        self.turn.show("order", {"order_id": order.order_id})
        self.turn.say_line(
            line or ("on_hold" if order.on_hold else f"is_{order.status.lower()}"),
            restaurant=order.restaurant,
            minutes=max(order.minutes_left, 1),
            refunded=order.refunded,
        )
        if order.on_hold:
            self._next("Make it two", "Keep it as it was", "Start cooking now")
        elif order.can_change_for_seconds:
            self._next("Start cooking now", "Change my order", "Cancel my order")
        elif order.status in DONE:
            self._next("Order the same again")
        else:
            self._next("Where is my order?")

    async def track(self, order_id: str | None = None) -> None:
        order, good = await self.turn.use("track_order", {"order_id": order_id} if order_id else {})
        if good:
            self.show_order(OrderView.model_validate(order))
        else:
            self.turn.say_line("no_orders")

    async def for_the_order(self, what: ForTheOrder, *, by_model: bool = False) -> None:
        """Starting cannot be undone, so a model that wants it has to wait for a yes."""
        order = await self._order()
        if order is None:
            self.turn.say_line("no_orders")
        elif (
            order.status in DONE and what is not ForTheOrder.HOLD and await self._cart_has_dishes()
        ):
            # "Go on" after the last order is over can only mean the new one.
            await self.turn.bill("bill")
        elif not order.can_change:
            self.show_order(order, line=f"late_{what}" if order.status not in DONE else None)
        elif what is ForTheOrder.START_COOKING and by_model:
            self.turn.ask_yes_or_no(
                self.turn.says["ask_start"], Open(kind="start", order_id=order.id)
            )
        elif what is ForTheOrder.HOLD:
            await self.hold(order.id)
        else:
            await self.go_on(order.id, start=what is ForTheOrder.START_COOKING)

    async def go_on(self, order_id: str, *, start: bool) -> None:
        turn = self.turn
        try:
            order = await self._act(
                "start_cooking" if start else "go_on",
                {"order_id": order_id},
                lambda: go_on(self.engine, turn.counter, turn.person, order_id, start_now=start),
            )
        except OrderRefused as no:
            self._refused(no)
            return
        self.show_order(order, line="started" if start else None)

    async def hold(self, order_id: str, *, replace_cart: bool = False) -> None:
        turn = self.turn
        try:
            order = await self._act(
                "hold_order",
                {"order_id": order_id},
                lambda: hold(
                    self.engine, turn.counter, turn.person, order_id, replace_cart=replace_cart
                ),
            )
        except OrderRefused as no:
            if no.refusal.reason is NoOrder.CART_NOT_EMPTY:
                turn.ask_yes_or_no(turn.says["ask_hold"], Open(kind="hold", order_id=order_id))
            else:
                self._refused(no)
            return
        self.show_order(order)

    def _refused(self, no: OrderRefused) -> None:
        if no.refusal.order:
            self.show_order(no.refusal.order)
        else:
            self.turn.say(no.refusal.detail)

    async def ask_to_cancel(self, order_id: str | None = None) -> None:
        order = await self._order(order_id)
        if (order is None or order.status in DONE) and await self._cart_has_dishes():
            self.turn.say_line("only_a_cart")
            self._next("Show my bill", "Empty my cart")
        elif order is None:
            self.turn.say_line("no_orders")
        elif not order.can_cancel:
            self.show_order(order, line=f"too_late_{order.status.lower()}")
        else:
            text = self.turn.says["ask_cancel"].format(total=order.total)
            self.turn.ask_yes_or_no(text, Open(kind="cancel", order_id=order.id))

    async def again(self, order_id: str | None = None, *, new_cart: bool = False) -> None:
        """Puts the dishes of an old order into the cart. Each one is checked like a new one."""
        turn = self.turn
        orders = await list_orders(self.engine, turn.counter, turn.person, count=20)
        wanted = (order_id or "").strip().upper()
        old = next(
            (
                o
                for o in orders
                if o.lines and (o.id == wanted if wanted else o.status != OrderStatus.CANCELLED)
            ),
            None,
        )
        if old is None:
            turn.say_line("no_orders")
            return
        missing, added = [], 0
        amounts: Counter[str] = Counter()
        for line in old.lines:  # Two friends may have had the same dish.
            amounts[line.dish_id] += line.quantity
        for dish_id, quantity in amounts.items():
            dish: dict[str, Any] = {"dish_id": dish_id, "quantity": quantity}
            if turn.chat.memory.avoid:
                dish["also_avoid"] = turn.chat.memory.avoid
            if new_cart and not added:
                dish["start_new_cart"] = True
            cart, good = await turn.use("add_to_cart", dish)
            if good:
                added += 1
            elif cart["error"] == "OTHER_RESTAURANT":
                waiting = Open(kind="again", order_id=old.id)
                await turn.ask_for_new_cart(waiting)
                return
            else:
                missing.append(cart["message"])
        for why in missing:
            turn.say(why)
        if added:
            await turn.bill("bill" if not missing else None)

    async def empty(self, *, sure: bool = False) -> None:
        turn = self.turn
        cart, _ = await turn.use("view_cart", quiet=True)
        if not cart["lines"]:
            turn.say_line("nothing_to_order")
        elif not sure:
            turn.ask_yes_or_no(turn.says["ask_empty"], Open(kind="empty"))
        else:
            await self._act(
                "empty_cart", {}, lambda: empty_cart(self.engine, turn.counter, turn.person)
            )
            turn.say_line("emptied")
            self._next(*(i.text for i in turn.genie.ideas(turn.counter, turn.chat.rules)))

    async def _cart_has_dishes(self) -> bool:
        cart, _ = await self.turn.use("view_cart", quiet=True)
        return bool(cart["lines"])

    async def bill(self) -> None:
        if await self._cart_has_dishes():
            await self.turn.bill("bill")
        else:
            self.turn.say_line("nothing_to_order")

    async def checkout(self) -> bool:
        """The bill of the cart. False if dishes on the screen may be meant instead."""
        if await self._cart_has_dishes():
            await self.turn.bill("bill")
            return True
        last = next((m for m in reversed(self.turn.chat.messages) if m.by == "genie"), None)
        if last is not None and last.data("dishes"):
            return False
        self.turn.say_line("nothing_to_order")
        return True

    # ---------- the profile ----------

    async def _profile(self) -> Profile:
        return await read_profile(self.engine, self.turn.person)

    async def change(self, change: AccountChange, *, chosen: bool = False) -> None:
        """Does what is safe, and asks about the rest in one question.

        `chosen` means that the person tapped exactly this. Otherwise a model understood it, and
        only what stands in the message itself may happen without a question.
        """
        turn, now = self.turn, await self._profile()
        at_once: dict[str, Any] = {}
        ask: dict[str, Any] = {}
        said, meant = turn.do.text, turn.meaning

        city = self._city(change.city) if change.city else None
        if change.city and city is None:
            turn.say_line("no_such_city", city=change.city, cities=", ".join(self.cities()))
            self.choose_city(now)
            return
        if city and city != now.city:
            ask["city"] = city
        if change.diet and change.diet != now.diet:
            looser = now.diet is not None and is_looser(change.diet, than=now.diet)
            sure = chosen or meant.diet == change.diet
            (ask if looser or not sure else at_once)["diet"] = change.diet
        if avoid := set(change.avoid) - set(now.allergens or ()):
            (at_once if chosen or avoid <= set(meant.avoid) else ask)["allergens"] = avoid
        if allow := set(change.allow) & set(now.allergens or ()) - set(change.avoid):
            ask["allow"] = allow
        if change.no_budget and now.budget is not None:
            ask["budget"] = None
        elif change.budget and change.budget != now.budget:
            smaller = now.budget is None or change.budget < now.budget
            sure = chosen or change.budget in _numbers(said)
            (at_once if smaller and sure else ask)["budget"] = change.budget
        if change.name:
            self.form("name", value=change.name)

        if at_once:
            await self._save(at_once, now)
        if ask:
            self._ask(ask, now)
        elif not at_once and not change.name:
            same = sorted(set(change.avoid) & set(now.allergens or ()))
            if same:
                turn.say_line("already_avoid", names=" and ".join(map(word, same)))
            else:
                # "Something spicy, I am vegetarian": then the dish is the answer.
                turn.if_nothing_else = "already_so"

    def _ask(self, ask: dict[str, Any], now: Profile) -> None:
        questions = []
        says = self.turn.says
        if "city" in ask:
            questions.append(says["ask_city"].format(city=ask["city"]))
        if "diet" in ask:
            questions.append(says["ask_diet"].format(diet=DIET[ask["diet"]]))
        for what in ("allergens", "allow"):
            if what in ask:
                names = " and ".join(map(word, sorted(ask[what])))
                questions.append(says[f"ask_{what}"].format(names=names))
        if "budget" in ask:
            amount = ask["budget"]
            questions.append(
                says["ask_budget"].format(budget=amount) if amount else says["ask_no_budget"]
            )
        self.turn.show("change", {"rows": _rows(ask, now), "done": False})
        waiting = Open(kind="account", change=_plain(ask), before=_before(now))
        self.turn.ask_yes_or_no(" ".join(questions), waiting)

    async def agreed(self, waiting: Open) -> None:
        """After the yes. If the profile changed since the question, the database says no."""
        now = await self._profile()
        change = dict(waiting.change)
        if "diet" in change:
            change["diet"] = Diet(change["diet"])
        for what in ("allergens", "allow"):
            if what in change:
                change[what] = {Allergen(a) for a in change[what]}
        await self._save(change, now, before=waiting.before)

    async def _save(
        self, change: dict[str, Any], now: Profile, before: dict[str, Any] | None = None
    ) -> None:
        turn = self.turn
        before = before or _before(now)
        fields: dict[str, Any] = {
            k: change[k] for k in ("city", "diet", "allergens", "budget", "address") if k in change
        }
        leaving: dict[str, Any] = {}
        if "allow" in change:
            leaving["allergens"] = change["allow"]
        if "diet" in change:
            leaving["diet"] = before["diet"]
        if "city" in change:
            leaving["city"] = before["city"]
        request = ProfileChange(**fields, leaving=Leaving(**leaving))
        shown = {k: v for k, v in _plain(change).items() if k != "address"}
        me = replace(turn.person, key=BY)
        try:
            after = await self._act(
                "change_profile", shown, lambda: change_profile(self.engine, me, request)
            )
        except NotAgreed as no:
            turn.say(str(no))
            return
        memory = turn.chat.memory
        memory.avoid = [a for a in memory.avoid if a not in change.get("allow", ())]
        turn.chat.rules = await read_rules(self.engine, turn.person)
        turn.show("change", {"rows": _rows(change, now), "done": True})
        if "city" in change:
            await self._pack_up()
            turn.say_line("moved", city=after.city)
            if after.address is None and "address" not in change:
                self.form("address")
            elif memory.carry:
                await turn.offers.carry_on()
            else:
                self._next(*(i.text for i in turn.genie.ideas(turn.counter, turn.chat.rules)))
        else:
            turn.say_line("saved_address" if "address" in change else "saved")
            if "address" in change and memory.carry:
                await turn.offers.carry_on()

    async def _pack_up(self) -> None:
        """No dish can come along to another city, but Genie remembers what it was."""
        turn = self.turn
        cart, _ = await turn.use("view_cart", quiet=True)
        if cart["lines"] and not cart["changes_order"]:
            menu = turn.counter.menu.by_id
            turn.chat.memory.carry = {
                menu[x["dish_id"]].food: x["quantity"]
                for x in cart["lines"]
                if x["dish_id"] in menu
            }
            await empty_cart(self.engine, turn.counter, turn.person)

    # ---------- the address and the name ----------

    def form(self, kind: str, value: str | None = None, city: str | None = None) -> None:
        """A field on the page. What it holds goes to our database and to nobody else."""
        waiting = Open(kind=kind, value=value, change={"city": city} if city else {})
        self.turn.chat.memory.open = waiting
        shown = {"kind": kind, "id": waiting.id, "value": value or "", "city": city}
        self.turn.show("form", shown)
        self.turn.say_line(f"form_{kind}" if value is None else f"form_{kind}_filled")

    async def address(self, text: str | None) -> None:
        """If the address names another of our cities, the move is part of the question."""
        here = self.turn.chat.rules.city
        named = {self._city(w.strip(".,")) for w in (text or "").split()} - {None, here}
        self.form("address", value=text, city=named.pop() if len(named) == 1 else None)

    async def save_address(self, waiting: Open, edited: str | None) -> None:
        text = edited if edited is not None else waiting.value
        try:
            address = TypeAdapter(Address).validate_python(text or "")
        except ValidationError:
            self.form("address", city=waiting.change.get("city"))
            return
        now = await self._profile()
        change: dict[str, Any] = {"address": address}
        if (city := waiting.change.get("city")) and city != now.city:
            change["city"] = city
        await self._save(change, now)

    # ---------- things to look at and choose from ----------

    def cities(self) -> tuple[str, ...]:
        return self.turn.counter.menu.cities

    def _city(self, name: str) -> str | None:
        plain = "".join(name.casefold().split())
        known = {c.casefold(): c for c in self.cities()} | self.turn.counter.words.city_names
        return known.get(plain)

    def _choose(self, question: str, options: list[tuple[str, dict[str, Any]]]) -> None:
        cards = [{"text": text, "food": None, "change": change} for text, change in options]
        self.turn.show("ask", {"question": question, "yes": None, "options": cards})

    def choose_city(self, now: Profile) -> None:
        question = self.turn.says["choose_city"].format(city=now.city)
        self._choose(question, [(c, {"city": c}) for c in self.cities() if c != now.city])

    async def show(self, page: Page) -> None:
        turn, says = self.turn, self.turn.says
        match page:
            case Page.FRIENDS if not await self._cart_has_dishes():
                turn.say_line("friends_need_a_dish")
            case Page.ADDRESS | Page.NAME:
                self.form(page.value)
            case Page.CITY:
                self.choose_city(await self._profile())
            case Page.DIET:
                now = await self._profile()
                question = says["choose_diet"].format(diet=DIET[now.diet or Diet.NONVEG])
                self._choose(question, [(DIET[d], {"diet": d}) for d in DIET if d != now.diet])
            case Page.ALLERGIES:
                kept = set((await self._profile()).allergens or ())
                names = ", ".join(map(word, sorted(kept)))
                question = says["choose_allergies"] if kept else says["choose_first_allergy"]
                self._choose(
                    question.format(names=names),
                    [(f"Allow {word(a)}", {"allow": [a]}) for a in Allergen if a in kept]
                    + [(f"No {word(a)}", {"avoid": [a]}) for a in Allergen if a not in kept],
                )
            case Page.BUDGET:
                budget = (await self._profile()).budget
                options: list[tuple[str, dict[str, Any]]] = [
                    (f"₹{b}", {"budget": b}) for b in BUDGETS if b != budget
                ]
                if budget:
                    options.append(("No limit", {"no_budget": True}))
                question = says["choose_budget"] if budget else says["choose_first_budget"]
                self._choose(question.format(budget=budget), options)
            case Page.RESTAURANTS:
                turn.offers.restaurants()
            case _:
                turn.show("page", {"page": page.value})
                turn.say_line(f"page_{page.value}")

    # ---------- whole messages that need no model ----------

    async def command(self, name: str) -> bool:
        """False if the message needs a model after all."""
        match name:
            case "cheaper" | "faster" | "milder" | "something_else":
                return await self.turn.offers.compared(Than(name))
            case "about_genie" | "thanks":
                self.turn.say_line(name)
            case "discount":
                self.turn.say_line("discount")
                self._next("Something cheaper")
            case "start_cooking" | "hold" | "go_on":
                await self.for_the_order(ForTheOrder(name))
            case "track":
                await self.track()
            case "cancel_order":
                await self.ask_to_cancel()
            case "again":
                await self.again()
            case "empty_cart":
                await self.empty()
            case "checkout" | "order_now":
                return await self.checkout()
            case _:
                await self.show(Page(name))
        return True


def _numbers(said: str) -> set[int]:
    plain = {int(w) for w in said.replace(",", "").replace("₹", " ").split() if w.isdecimal()}
    return plain | amounts(said)


def _plain(change: dict[str, Any]) -> dict[str, Any]:
    """For JSON, in a fixed order."""
    return {k: sorted(v) if isinstance(v, set) else v for k, v in change.items()}


def _before(now: Profile) -> dict[str, Any]:
    return {"diet": now.diet, "city": now.city}


def _rows(change: dict[str, Any], now: Profile) -> list[dict[str, str | None]]:
    """What the page draws: from what, to what."""
    rows: list[dict[str, str | None]] = []
    if "city" in change:
        rows.append({"what": "city", "from": now.city, "to": change["city"]})
    if "address" in change:
        rows.append({"what": "address", "from": None, "to": change["address"]})
    if "diet" in change:
        rows.append({"what": "diet", "from": now.diet, "to": change["diet"]})
    rows += [{"what": "avoid", "from": None, "to": a} for a in sorted(change.get("allergens", ()))]
    rows += [{"what": "allow", "from": a, "to": None} for a in sorted(change.get("allow", ()))]
    if "budget" in change:
        old, new = now.budget, change["budget"]
        rows.append(
            {"what": "budget", "from": f"₹{old}" if old else None, "to": f"₹{new}" if new else None}
        )
    return rows
