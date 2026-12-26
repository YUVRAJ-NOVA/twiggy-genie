"""Turns what a person typed into foods, cuisines, restaurants and limits.

It is ordinary code: a word list, a spelling helper and the menu itself. Every word is either
understood or reported as unknown; nothing is silently dropped.
"""

import re
import tomllib
from collections import Counter
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import cached_property
from itertools import pairwise
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from twiggy.dataset import Allergen, Restaurant
from twiggy.menu import Menu, Size
from twiggy.safety import Diet
from twiggy.spelling import Speller, plain

NONVEG = "nonveg"
# Limits the work a very long message can cause.
LONGEST_TEXT = 200


class Sort(StrEnum):
    BEST = "best"
    CHEAPEST = "cheapest"
    FASTEST = "fastest"
    SPICIEST = "spiciest"
    TOP_RATED = "top_rated"


class Claims(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cart: list[str]
    done: list[str]


class Words(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ignore: frozenset[str]
    not_sold: frozenset[str]
    not_before: frozenset[str]
    not_after: frozenset[str]
    and_also: frozenset[str]
    spicy: frozenset[str]
    mild: frozenset[str]
    spiciest: frozenset[str]
    tasty: frozenset[str]
    light: frozenset[str]
    heavy: frozenset[str]
    light_foods: frozenset[str]
    made: dict[str, str]
    cheap: frozenset[str]
    fast: frozenset[str]
    at_most_before: frozenset[str]
    at_most_after: frozenset[str]
    rupees: frozenset[str]
    minutes: frozenset[str]
    yes: frozenset[str]
    no: frozenset[str]
    thinking_sounds: frozenset[str]
    yes_together: frozenset[str]
    """Two words that are a yes only side by side."""
    cancel: frozenset[str]
    around_an_answer: frozenset[str]
    around_a_command: frozenset[str]
    before_a_command: list[str]
    same_word: dict[str, str]
    around_a_quantity: frozenset[str]
    numbers: dict[str, int]
    as_well: frozenset[str]
    upset: frozenset[str]
    correcting: list[str]
    claims: Claims
    hinglish: frozenset[str]
    english: frozenset[str]
    hindi_sounds: dict[str, str]
    commands: dict[str, list[str]]
    passwords: frozenset[str]
    around_a_password: frozenset[str]
    addresses: frozenset[str]
    address_is: frozenset[str]
    around_an_address: frozenset[str]
    not_an_address: frozenset[str]
    place_words: frozenset[str]
    not_a_place: frozenset[str]
    sizes: dict[str, Size]
    no_label: frozenset[str]
    vague: frozenset[str]
    """ "Something special" does not ask for the size "Special"."""
    diets: dict[str, Diet]
    diet_names: dict[str, Diet]
    city_names: dict[str, str]
    allergens: dict[str, frozenset[Allergen]]
    same_as: dict[str, str]
    also_called: dict[str, str]

    @cached_property
    def answers(self) -> frozenset[str]:
        """Every word that may be in a plain yes or no."""
        together = {word for phrase in self.yes_together for word in phrase.split()}
        return self.yes | self.no | self.cancel | self.around_an_answer | together

    @cached_property
    def command_of(self) -> dict[tuple[str, ...], str]:
        found: dict[tuple[str, ...], str] = {}
        for name, phrases in self.commands.items():
            for phrase in phrases:
                core = self.core(phrase.split())
                found[core] = name
                # "Track my order" and "track order" mean the same. "My order" and "order" do not.
                short = tuple(w for w in core if w not in ("my", "mera", "meri"))
                if len(short) > 1:
                    found.setdefault(short, name)
        return found

    @cached_property
    def command_words(self) -> list[str]:
        return sorted({w for core in self.command_of for w in core if len(w) > 4})

    def core(self, tokens: Iterable[str]) -> tuple[str, ...]:
        """The words of a command that matter."""
        words = " ".join(self.same_word.get(t, t) for t in tokens)
        words = words.replace("show me ", "show ")
        for _ in range(6):
            words = " ".join(w for w in words.split() if w not in self.around_a_command)
            start = next((s for s in self.before_a_command if words.startswith(f"{s} ")), None)
            if start is None:
                break
            words = words[len(start) :]
        return tuple(words.split())


def load_words() -> Words:
    return Words.model_validate(
        tomllib.loads(Path(__file__).with_name("words.toml").read_text("utf-8"))
    )


@dataclass(frozen=True, slots=True)
class Meaning:
    foods: frozenset[str] = frozenset()
    cuisines: frozenset[str] = frozenset()
    # "ch" may become chicken or Chinese, so a dish needs only one of the two.
    food_or_cuisine: bool = False
    restaurants: tuple[Restaurant, ...] = ()
    similar_restaurants: tuple[Restaurant, ...] = ()
    # What each word was taken to be, for example "biryani" for "bir".
    read_as: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()
    all_words_matched: bool = True
    diet: Diet | None = None
    only_nonveg: bool = False
    spicy: bool | None = None
    sorts: tuple[Sort, ...] = ()
    """ "Cheap and fast" is two."""
    light: bool = False
    avoid: frozenset[Allergen] = frozenset()
    not_foods: frozenset[str] = frozenset()
    # Unwanted things the menu has no information about, such as onion.
    cannot_check: tuple[str, ...] = ()
    max_price: int | None = None
    max_minutes: int | None = None
    size: Size | None = None

    @property
    def sort(self) -> Sort | None:
        return self.sorts[0] if self.sorts else None

    @property
    def says_what(self) -> bool:
        """False for "something spicy", where any food will do."""
        return any(
            [
                *(self.foods, self.cuisines, self.restaurants, self.similar_restaurants),
                *(self.unknown, self.only_nonveg, self.not_foods, self.light),
            ]
        )

    @property
    def nothing_found(self) -> bool:
        """Words were typed, but none of them is on the menu."""
        if self.similar_restaurants:
            return True
        return bool(self.unknown) and not (self.foods or self.cuisines or self.restaurants)


@dataclass(frozen=True, slots=True)
class Token:
    word: str
    unfinished: bool = False
    # People who type by hand also leave words short: "bir under 200".
    maybe_short: bool = False


def _tokens(text: str, *, typing: bool) -> list[Token]:
    """Words, numbers and commas. Unknown scripts and emoji stay, so they can be reported."""
    text = re.sub(r"['\u2019]", "", text)
    text = re.sub(r"\ballergic to\b", "no", text)
    text = re.sub(r"\bnon[ -]?veg(etarian)?\b", NONVEG, text)
    if typing:
        text = re.sub(r"\bnon[ -]?(v|ve)?$", NONVEG, text)
    text = re.sub(r"[&+]", " and ", text)
    words = re.findall(r"[a-z]+|\d+|,|[^\x00-\x7f\u0964\u2000-\u206f]+", text)
    last = len(words) - 1 if typing and text[-1:].isalnum() else None
    return [Token(w, n == last, typing and len(w) > 2) for n, w in enumerate(words)]


@dataclass(frozen=True, slots=True)
class Wanted:
    """What one word can mean on the menu."""

    token: Token
    # Each option is a set of words that a food must have: "golgappa" is {"pani", "puri"}.
    foods: tuple[frozenset[str], ...]
    cuisine_words: frozenset[str]
    label: str


class Reader:
    def __init__(self, menu: Menu, words: Words) -> None:
        self._menu = menu
        self._words = words
        self._food_words = {
            food: set(re.findall("[a-z]+", plain(name)))
            | set(words.also_called.get(food, "").split())
            for food, name in menu.foods.items()
        }
        self._cheapest = min(d.price for d in menu.dataset.dishes)
        self._food_vocabulary = set().union(*self._food_words.values()) - words.ignore
        self._cuisine_words = self._read_cuisine_names()
        self._cuisine_vocabulary = set().union(*self._cuisine_words.values())
        self._sorts = {
            Sort.CHEAPEST: words.cheap,
            Sort.FASTEST: words.fast,
            Sort.SPICIEST: words.spiciest,
            Sort.TOP_RATED: words.tasty,
        }
        self._wishes = {NONVEG, *words.diets, *words.spicy, *words.mild, *words.light, *words.heavy}
        self._wishes.update(*self._sorts.values())
        self.light_foods = words.light_foods
        self._small_words = {*words.not_before, *words.not_after, *words.and_also, *words.ignore}

        # "vadapav" is vada pav, and "gol gappe" is golgappe.
        self._same_as = {
            **{
                first + second: f"{first} {second}"
                for name in menu.foods.values()
                for first, second in pairwise(re.findall("[a-z]+", plain(name)))
            },
            **words.same_as,
        }
        limits = (words.at_most_before, words.at_most_after, words.rupees, words.minutes)
        self._not_food = {*self._small_words, *(w for group in limits for w in group)}

        on_menu = {*self._food_vocabulary, *self._cuisine_vocabulary, *self._same_as}
        self._speller = Speller({*on_menu, *self._wishes})
        self._unwanted_speller = Speller({*on_menu, *self._wishes, *words.allergens})
        self._restaurants = [(r, plain(r.name).split()) for r in menu.dataset.restaurants]
        self._name_speller = Speller(w for _, name in self._restaurants for w in name[:-1])

    def _read_cuisine_names(self) -> dict[str, set[str]]:
        sold: dict[str, set[str]] = {}
        for item in self._menu.items:
            sold.setdefault(item.restaurant.cuisine, set()).add(item.food)
        names = {c: set(plain(c).split()) - self._words.ignore for c in sold}
        # "Biryani" is a cuisine here, but people who say it want the dish itself.
        return {
            cuisine: words
            for cuisine, words in names.items()
            if not all(words <= self._food_words[food] for food in sold[cuisine])
        }

    # ---------- reading ----------

    def read(self, text: str, city: str, *, typing: bool = False) -> Meaning:
        """With `typing`, the last word may be unfinished: "bir" is on its way to "biryani"."""
        rest, limits = self._read_limits(plain(text[:LONGEST_TEXT]))
        only = rest.strip()
        if only.isdecimal() and (number := int(only[:12])) >= self._cheapest:
            # Just "300" is a budget. A smaller number, such as "2", could mean anything.
            rest, limits = "", replace(limits, max_price=min(number, 10**6))
        tokens, size = self._read_size(_tokens(rest, typing=typing))
        here, similar, tokens = self._read_restaurant(tokens, city)
        meaning, wanted = self._read_wishes(self._join(tokens), limits)
        meaning = self._read_menu_words(meaning, wanted)

        if not (here or similar) and not (meaning.foods or meaning.cuisines) and wanted:
            here = self._restaurants_with([w.token for group in wanted for w in group], city)
            if here:
                meaning = replace(meaning, unknown=(), all_words_matched=True)
        # "Something special" is not a size. "Special masala dosa" is.
        about = here or similar or meaning.foods or meaning.cuisines
        return replace(
            meaning,
            restaurants=here,
            similar_restaurants=similar,
            size=size if about else None,
        )

    def _read_size(self, tokens: list[Token]) -> tuple[list[Token], Size | None]:
        """Takes "large" out of "large masala dosa". A "no" before it goes as well."""
        sizes = self._words.sizes
        size: Size | None = None
        rest: list[Token] = []
        for token in tokens:
            growing = token.unfinished and len(token.word) > 2 and not self._find(token)
            if token.word in sizes:
                if rest and rest[-1].word in self._words.not_before:
                    rest.pop()
                else:
                    size = sizes[token.word]
            elif not (growing and any(s.startswith(token.word) for s in sizes)):
                rest.append(token)
        return rest, size

    def _read_limits(self, text: str) -> tuple[str, Meaning]:
        """ "under 300", "300 ke andar", "₹300", "in 30 min"."""

        def one_of(words: Collection[str]) -> str:
            return "|".join(sorted(map(re.escape, words), key=len, reverse=True))

        w = self._words
        before, after = one_of(w.at_most_before), one_of(w.at_most_after)
        rupees, minutes = one_of(w.rupees), one_of(w.minutes)
        found: dict[str, int] = {}

        def note(name: str, number: str) -> str:
            # A search must have a limit above zero; the longest number is cut before int().
            found[name] = min(found.get(name, 10**6), max(1, int(number[:6])))
            return " "

        time = rf"(?:\b(?:{before}|in)\s+)?\b(\d+)\s*(?:{minutes})\b(?:\s+(?:{after})\b)?"
        text = re.sub(time, lambda m: note("max_minutes", m[1]), text)
        for price in (
            rf"\b(?:{before})\s+(?:(?:{rupees})\s*)?(\d+)(?:\s*(?:{rupees}))?(?!\w)",
            rf"\b(\d+)\s*(?:(?:{rupees})\s+)?(?:{after})\b",
            rf"(?<!\w)(?:{rupees})\s*(\d+)\b",
            rf"\b(\d+)\s*(?:{rupees})(?!\w)",
        ):
            text = re.sub(price, lambda m: note("max_price", m[1]), text)
        return text, Meaning(max_price=found.get("max_price"), max_minutes=found.get("max_minutes"))

    def _find(self, token: Token, *, unwanted: bool = False) -> list[str]:
        if token.word in self._words.not_sold:
            return []
        speller = self._unwanted_speller if unwanted else self._speller
        found = speller.find(token.word, token.unfinished)
        return found or (speller.find(token.word, True) if token.maybe_short else [])

    def _join(self, tokens: list[Token]) -> list[Token]:
        """Puts "gol gappe" and "chow mein" back together."""
        joined: list[Token] = []
        for token in tokens:
            before = joined[-1] if joined else None
            if before and before.word not in self._small_words and not self._find(before):
                both = before.word + token.word
                if self._speller.sounds_like(both):
                    joined[-1] = replace(token, word=both)
                    continue
            joined.append(token)
        return joined

    def _read_wishes(
        self, tokens: list[Token], meaning: Meaning
    ) -> tuple[Meaning, list[list[Wanted]]]:
        """Reads diet, spice and "no peanuts". Other words come back in groups: "dosa and rice"."""
        w = self._words
        diet: Diet | None = None
        only_nonveg = False
        spicy: bool | None = None
        sorts: list[Sort] = []
        light = False
        avoid: set[Allergen] = set()
        not_foods: set[str] = set()
        cannot_check: list[str] = []
        groups: list[list[Wanted]] = [[]]
        unwanted_at = self._unwanted(tokens)
        content = [t for t in tokens if t.word not in self._small_words]

        for n, token in enumerate(tokens):
            word, unwanted = token.word, n in unwanted_at
            entries = self._find(token, unwanted=unwanted)
            if token.unfinished and not entries and self._may_become_small(word):
                continue  # "street fo" is on its way to "street food".
            if word in self._small_words:
                if word in w.and_also:
                    groups.append([])
                # "me" alone and still being typed may become "meetha".
                if not (token.unfinished and entries and not content):
                    continue

            if unwanted and token.unfinished and len(word) < 3 and len(entries) > 1:
                continue  # "no p": too early to say what is not wanted.

            wishes = self._wishes.intersection(entries)
            if wishes and (unwanted or self._is_wish(word, entries, wishes)):
                if wishes & (w.spicy | w.mild):
                    spicy = bool(wishes & w.spicy) != unwanted
                elif wishes & (w.light | w.heavy):
                    light = light or bool(wishes & w.light) != unwanted
                elif found := [s for s, named in self._sorts.items() if wishes & named]:
                    if not unwanted:
                        sorts += [s for s in found if s not in sorts]
                elif NONVEG in wishes:
                    only_nonveg = not unwanted
                    diet = Diet.VEG if unwanted else diet
                elif not unwanted:
                    asked = {diet, *(w.diets[d] for d in wishes)}
                    diet = Diet.JAIN if Diet.JAIN in asked else Diet.VEG
            elif unwanted:
                allergens = self._allergens(entries)
                menu_words = self._food_senses(entries)
                avoid |= allergens
                not_foods |= {f for sense in menu_words for f in self._foods_with(sense)}
                unlabelled = self._words.no_label.intersection(*menu_words) if menu_words else set()
                if not allergens and not menu_words:
                    unlabelled = {word}
                cannot_check += sorted(unlabelled - {*cannot_check})
            else:
                groups[-1].append(self._wanted(token, entries))
        return (
            replace(
                meaning,
                diet=diet,
                only_nonveg=only_nonveg,
                spicy=spicy,
                sorts=tuple(sorts),
                light=light,
                avoid=frozenset(avoid),
                not_foods=frozenset(not_foods),
                cannot_check=tuple(cannot_check),
            ),
            [g for g in groups if g],
        )

    def _wanted(self, token: Token, entries: list[str]) -> Wanted:
        foods = self._food_senses(entries)
        cuisines = self._cuisine_senses(entries)
        targets = {self._same_as.get(e, e) for e in entries}
        names = {t for t in targets if frozenset(t.split()) in foods} | cuisines
        label = names.pop() if len(names) == 1 else token.word
        return Wanted(token, tuple(foods), frozenset(cuisines), label)

    def _is_wish(self, word: str, entries: list[str], wishes: set[str]) -> bool:
        """ "teek" is written like teekha, but only sounds like tikka."""
        dishes = [e for e in entries if self._on_menu([e])]
        written_so = any(e.startswith(word) for e in dishes)
        return word in wishes or not (
            written_so or (dishes and not any(e.startswith(word) for e in wishes))
        )

    def _may_become_small(self, word: str) -> bool:
        return any(w.startswith(word) for w in self._not_food)

    def _unwanted(self, tokens: list[Token]) -> set[int]:
        """Positions of the words someone does not want.

        "no dairy, soy or egg" means all three. "no peanuts and chicken biryani" means only
        peanuts, so a "no" is carried on only to other allergens.
        """
        w = self._words

        def mark(order: range, starts: frozenset[str]) -> Iterator[int]:
            state = "off"
            for n in order:
                token = tokens[n]
                word = token.word
                if word in starts and not (token.unfinished and len(tokens) == 1):
                    state = "next"
                elif state == "next" and word != ",":
                    if word not in w.ignore:
                        yield n
                        state = "list"
                elif state == "list" and word in w.and_also:
                    state = "more"
                elif state == "more" and word in w.and_also:
                    continue
                elif state == "more" and self._allergens(self._find(token, unwanted=True)):
                    yield n
                    state = "list"
                else:
                    state = "off"

        forward = range(len(tokens))
        return {*mark(forward, w.not_before), *mark(forward[::-1], w.not_after)}

    # ---------- the menu ----------

    def _on_menu(self, entries: list[str]) -> bool:
        return bool(self._food_senses(entries) or self._cuisine_senses(entries))

    def _food_senses(self, entries: list[str]) -> list[frozenset[str]]:
        targets = [
            frozenset(self._same_as.get(e, e).split())
            for e in entries
            if e in self._food_vocabulary or e in self._same_as
        ]
        options = [t for t in dict.fromkeys(targets) if t <= self._food_vocabulary]
        # "eg" is "egg"; "egg fried" adds nothing to that.
        return [o for o in options if not any(other < o for other in options)]

    def _cuisine_senses(self, entries: list[str]) -> set[str]:
        return {self._same_as.get(e, e) for e in entries} & self._cuisine_vocabulary

    def _allergens(self, entries: list[str]) -> set[Allergen]:
        """When it is unclear which one is meant, all of them. Too careful is fine here."""
        known = self._words.allergens
        return {
            allergen
            for entry in entries
            for word in (entry, self._same_as.get(entry, entry))
            for allergen in known.get(word, ())
        }

    def _foods_with(self, words: frozenset[str]) -> set[str]:
        return {food for food, has in self._food_words.items() if words <= has}

    def foods_with_word(self, word: str) -> set[str]:
        return self._foods_with(frozenset({word}))

    def _read_menu_words(self, meaning: Meaning, groups: list[list[Wanted]]) -> Meaning:
        everything = [w for group in groups for w in group]
        if not everything:
            return meaning
        # "chicken and rice" may be one dish. If no dish has it all, "dosa and idli" is two wishes.
        foods, cuisines, complete = self._read_group(everything)
        if not complete and len(groups) > 1:
            parts = [self._read_group(group) for group in groups]
            foods = frozenset().union(*(p[0] for p in parts))
            cuisines = frozenset().union(*(p[1] for p in parts))
            complete = all(p[2] for p in parts)
        unknown = tuple(w.token.word for w in everything if not w.foods and not w.cuisine_words)
        both = len(everything) == 1 and bool(foods) and bool(cuisines)
        return replace(
            meaning,
            foods=foods,
            cuisines=cuisines,
            food_or_cuisine=both or (len(groups) > 1 and bool(foods) and bool(cuisines)),
            read_as=tuple(dict.fromkeys(w.label for w in everything)),
            unknown=unknown,
            all_words_matched=complete and not unknown,
        )

    def _read_group(self, group: list[Wanted]) -> tuple[frozenset[str], frozenset[str], bool]:
        """The foods and cuisines that match the most words, and whether that is all of them."""
        for_food = [w for w in group if w.foods]
        for_cuisine = [w for w in group if w.cuisine_words and (not w.foods or len(group) == 1)]
        food_hits = Counter(
            food
            for w in for_food
            for food in set().union(*(self._foods_with(sense) for sense in w.foods))
        )
        cuisine_hits = Counter(
            cuisine
            for w in for_cuisine
            for cuisine, words in self._cuisine_words.items()
            if w.cuisine_words & words
        )
        most_food = max(food_hits.values(), default=0)
        most_cuisine = max(cuisine_hits.values(), default=0)
        return (
            frozenset(f for f, n in food_hits.items() if n == most_food),
            frozenset(c for c, n in cuisine_hits.items() if n == most_cuisine),
            most_food == len(for_food) and most_cuisine == len(for_cuisine),
        )

    def foods_named(self, text: str) -> set[str]:
        """Foods with a typed word in their name. For "ch", chole comes before jeera chawal."""
        typed = [w for w in re.findall("[a-z]+", plain(text)) if w not in self._small_words]
        return {
            food
            for food, name in self._menu.foods.items()
            if any(part.startswith(w) for w in typed for part in plain(name).split())
        }

    def likeness(self, food: str, wanted: Collection[str]) -> int:
        """How much a food has in common with all the wanted ones.

        Egg fried rice and schezwan fried rice share "fried" and "rice". "Veg" does not count.
        """
        if not wanted:
            return 0
        common = set.intersection(*(self._food_words[w] for w in wanted))
        return len(self._food_words[food] & common - self._words.diets.keys())

    # ---------- restaurants ----------

    def _is_name_word(self, token: Token, part: str) -> bool:
        if token.word in self._words.not_sold:
            return False
        return part in self._name_speller.find(token.word, token.unfinished)

    def _read_restaurant(
        self, tokens: list[Token], city: str
    ) -> tuple[tuple[Restaurant, ...], tuple[Restaurant, ...], list[Token]]:
        """Finds a full restaurant name, and gives back the words around it."""
        for start in range(len(tokens)):
            named = [
                (r, name)
                for r, name in self._restaurants
                if len(tokens) - start >= len(name) - 1
                and all(
                    self._is_name_word(tokens[start + n], part) for n, part in enumerate(name[:-1])
                )
            ]
            if not named:
                continue
            end = start + len(named[0][1]) - 1
            if tokens[end - 1].unfinished and self._one_food(tokens):
                return (), (), tokens  # "biryani e" is nearer to an egg biryani.
            number = tokens[end] if end < len(tokens) and tokens[end].word.isdigit() else None
            rest = tokens[:start] + tokens[end + (number is not None) :]
            here, similar = self._choose(named, number, city)
            return here, similar, rest
        return (), (), tokens

    def _one_food(self, tokens: list[Token]) -> bool:
        words = [t for t in tokens if t.word not in self._small_words]
        senses = [self._food_senses(self._find(t)) for t in words]
        return any(
            all(any(sense <= has for sense in options) for options in senses)
            for has in self._food_words.values()
        )

    def _choose(
        self, named: list[tuple[Restaurant, list[str]]], number: Token | None, city: str
    ) -> tuple[tuple[Restaurant, ...], tuple[Restaurant, ...]]:
        exact = [r for r, name in named if number is None or name[-1] == number.word]
        if not exact and number and number.unfinished:
            exact = [r for r, name in named if name[-1].startswith(number.word)]
        here = tuple(r for r in exact if r.city == city)
        if here:
            return here, ()
        # The name is close but not real, or it is in another city. Offer choices; never guess.
        same_number = [
            r
            for r, name in self._restaurants
            if number and name[-1] == number.word and r.city == city
        ]
        return (), tuple(dict.fromkeys([*exact, *same_number, *(r for r, _ in named)]))[:5]

    def _restaurants_with(self, tokens: list[Token], city: str) -> tuple[Restaurant, ...]:
        """ "royal" or "tadka": part of a name, used only when it means nothing on the menu."""
        return tuple(
            r
            for r, name in self._restaurants
            if r.city == city
            and all(
                any(self._is_name_word(t, part) for part in name[:-1]) or t.word == name[-1]
                for t in tokens
            )
        )

    def restaurants_like(self, text: str, city: str) -> list[Restaurant]:
        """Names to suggest while someone is still typing."""
        tokens = [t for t in _tokens(plain(text), typing=True) if t.word != ","]
        return list(self._restaurants_with(tokens, city)) if tokens else []
