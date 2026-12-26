"""Offers that code can make by itself: "cheaper", "something else", "1000 of these", a new city.

"Cheaper" means cheaper than what is on the screen, so code looks up what that is instead of asking
a model to guess.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Any

from twiggy.accounts import read_profile
from twiggy.assistant_views import DishView, dish_view
from twiggy.chats import Open
from twiggy.menu import Size
from twiggy.safety import is_safe
from twiggy.search import Search
from twiggy.understand import Sort

if TYPE_CHECKING:
    from twiggy.genie import Turn

SHOWN = 3
ALL = {"restaurants": 20, "dishes_each": 25}


class Than(StrEnum):
    CHEAPER = "cheaper"
    FASTER = "faster"
    MILDER = "milder"
    ELSE = "something_else"


class Offers:
    def __init__(self, turn: Turn) -> None:
        self.turn = turn
        self._home: dict[str, float] = {}

    async def _find_home(self) -> None:
        """So that the minutes are the same as in the bill."""
        me = await read_profile(self.turn.genie.engine, self.turn.person)
        if me.lat is not None and me.lng is not None:
            self._home = {"lat": me.lat, "lng": me.lng}

    def _look(self, text: str = "", **limits: Any) -> list[DishView]:
        """Safe dishes, best first. The rules of this chat count as well."""
        turn, rules = self.turn, self.turn.chat.rules
        found = turn.counter.searcher.search(
            Search(
                city=rules.city,
                diet=rules.diet,
                avoid=rules.avoid | set(turn.chat.memory.avoid),
                text=turn.without(text),
                **{**ALL, **self._home, **limits},
            )
        )
        dishes = [
            dish_view(d).model_copy(update={"restaurant": r.name})
            for r in found.restaurants
            for d in r.dishes
        ]
        for d in dishes:
            turn.seen[d.dish_id] = d
        return dishes

    def _food(self, dish_id: str) -> str:
        return self.turn.counter.menu.by_id[dish_id].food

    def _different(self, dishes: list[DishView], count: int = SHOWN) -> list[DishView]:
        first = {self._food(d.dish_id): d for d in reversed(dishes)}
        return [d for d in dishes if first[self._food(d.dish_id)] is d][:count]

    # ---------- compared with what is on the screen ----------

    def _on_screen(self) -> list[DishView]:
        """The newest dishes that the person has seen: a bill, or cards."""
        for message in reversed(self.turn.chat.messages):
            bill, cards = message.data("bill"), message.data("dishes")
            ids = [x["dish_id"] for x in (bill["lines"] if bill else cards or [])]
            if known := [self.turn.card(i) for i in ids if i in self.turn.counter.menu.by_id]:
                return known
        return []

    async def compared(self, than: Than) -> bool:
        """False if nothing is on the screen, so "cheaper" has no meaning yet."""
        before = self._on_screen()
        if not before:
            return False
        await self._find_home()
        foods = {self._food(d.dish_id) for d in before}
        if than is Than.ELSE:
            seen = {
                self._food(c["dish_id"])
                for m in self.turn.chat.messages
                for c in [*(m.data("dishes") or []), *((m.data("bill") or {}).get("lines") or [])]
                if c["dish_id"] in self.turn.counter.menu.by_id
            }
            new = [d for d in self._look() if self._food(d.dish_id) not in seen]
            chosen = self._different(new)
        else:
            limits: dict[Than, dict[str, Any]] = {
                Than.CHEAPER: {
                    "max_price": max(min(d.price for d in before) - 1, 1),
                    "sort": Sort.CHEAPEST,
                },
                Than.FASTER: {
                    "max_minutes": max(min(d.minutes for d in before) - 1, 1),
                    "sort": Sort.FASTEST,
                },
                Than.MILDER: {"max_spice": max(min(d.spice for d in before) - 1, 0)},
            }
            better = self._look(**limits[than])
            # The same food first: someone who wants a cheaper dosa still wants a dosa.
            same = [d for d in better if self._food(d.dish_id) in foods]
            others = [d for d in better if self._food(d.dish_id) not in foods]
            chosen = [*same[:1], *self._different(others, SHOWN - len(same[:1]))]
        if chosen:
            self.turn.offer(chosen)
        self.turn.say_line(f"{'is' if chosen else 'no'}_{than}")
        return True

    # ---------- how many ----------

    async def quantity(self, wanted: int) -> bool:
        """ "Make it 1000" is about the one dish in the cart. False if it is not clear which."""
        cart, _ = await self.turn.use("view_cart", quiet=True)
        mine = [x for x in cart["lines"] if not x.get("for_a_friend")]
        if len(mine) != 1:
            return False
        await self.put(mine[0]["dish_id"], wanted)
        return True

    async def put(self, dish_id: str, wanted: int) -> None:
        most = self.turn.counter.policies.most_of_one_dish
        if wanted > most:
            self.ask_for_the_most({"dish_id": dish_id}, wanted)
        else:
            await self.turn.put(dish_id=dish_id, quantity=wanted)

    def ask_for_the_most(self, dish: dict[str, Any], wanted: int) -> None:
        """More than one kitchen can cook. Says so, and offers what is possible."""
        turn, most = self.turn, self.turn.counter.policies.most_of_one_dish
        card = turn.card(dish["dish_id"])
        before = turn.chat.memory.open
        insists = before is not None and before.kind == "most"
        turn.ask_yes_or_no(
            turn.says["ask_most_again" if insists else "ask_most"].format(
                wanted=wanted, most=most, name=card.name.partition(" (")[0], total=most * card.price
            ),
            Open(kind="most", dish={**dish, "quantity": most}),
        )

    async def size(self, wanted: Size) -> bool:
        """ "Make it large" is about the one dish in the cart. False if it is not clear which."""
        turn, menu = self.turn, self.turn.counter.menu
        cart, _ = await turn.use("view_cart", quiet=True)
        mine = [x for x in cart["lines"] if not x.get("for_a_friend")]
        if len(mine) != 1 or mine[0]["dish_id"] not in menu.by_id:
            return False
        now = menu.by_id[mine[0]["dish_id"]]
        name = menu.foods[now.food]
        if now.size is wanted:
            if await turn.bill():
                turn.say_line("already_this_size", size=wanted)
            return True
        await self._find_home()
        same = [d for d in self._look(name) if self._food(d.dish_id) == now.food]
        here = [d for d in same if menu.by_id[d.dish_id].restaurant.id == now.restaurant.id]
        right = [d for d in here if menu.by_id[d.dish_id].size is wanted]
        if right:
            # Everything that is dearer, cheaper or hotter now stands in the new bill.
            await turn.put(
                dish_id=right[0].dish_id,
                quantity=mine[0]["quantity"],
                replace_dish_id=now.dish.id,
            )
            return True
        elsewhere = [d for d in same if menu.by_id[d.dish_id].size is wanted]
        others = elsewhere or [d for d in here if d.dish_id != now.dish.id]
        turn.offer(others[:SHOWN])
        turn.say_line(
            "size_elsewhere" if elsewhere else "no_such_size",
            restaurant=now.restaurant.name,
            size=wanted,
            name=name,
        )
        return True

    # ---------- restaurants ----------

    def restaurants(self) -> None:
        turn, rules = self.turn, self.turn.chat.rules
        menu = turn.counter.menu
        here = [r for r in menu.dataset.restaurants if r.city == rules.city]
        avoid = rules.avoid | set(turn.chat.memory.avoid)
        safe: dict[str, int] = {}
        for item in menu.on_sale(rules.city):
            if is_safe(item.dish, rules.diet, avoid):
                safe[item.restaurant.id] = safe.get(item.restaurant.id, 0) + 1
        shown = [
            {"name": r.name, "cuisine": r.cuisine, "rating": r.rating, "dishes": safe[r.id]}
            for r in sorted(here, key=lambda r: (-r.rating, r.name))
            if r.id in safe
        ]
        turn.show("restaurants", shown)
        turn.say_line(
            "restaurants" if len(shown) < sum(r.is_open for r in here) else "restaurants_all_fit",
            all=len(here),
            open=sum(r.is_open for r in here),
            fitting=len(shown),
            city=rules.city,
        )

    def places(self, first: set[str], count: int = 4) -> list[dict[str, Any]]:
        """Open restaurants with something safe, to choose from. The best dish is the picture."""
        dishes = self._look()
        menu = self.turn.counter.menu.by_id
        best: dict[str, DishView] = {}
        for d in dishes:
            best.setdefault(menu[d.dish_id].restaurant.id, d)
        order = sorted(best, key=lambda r: r not in first)
        return [
            {"text": str(best[r].restaurant), "food": self._food(best[r].dish_id)}
            for r in order[:count]
        ]

    # ---------- a new city ----------

    async def carry_on(self) -> None:
        """The same food from a kitchen in the new city. A bill for one dish, cards for more."""
        turn, memory = self.turn, self.turn.chat.memory
        wanted, memory.carry = memory.carry, {}
        await self._find_home()
        names = turn.counter.menu.foods
        best = {food: self._look(names[food]) for food in wanted}
        found = {food: dishes[0] for food, dishes in best.items() if dishes}
        if len(found) == 1:
            [(food, dish)] = found.items()
            turn.say_line("same_here", city=turn.chat.rules.city)
            await turn.put(None, dish_id=dish.dish_id, quantity=wanted[food])
        elif found:
            turn.say_line("same_here", city=turn.chat.rules.city)
            turn.offer(list(found.values())[:SHOWN])
        else:
            turn.say_line("not_here", city=turn.chat.rules.city)
            turn.offer(self._different(self._look()))
