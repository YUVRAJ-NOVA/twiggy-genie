"""Checks what Genie says before the person sees it, one sentence at a time.

A model can only point at a dish. The name comes from the menu, and the price is on the card. A
sentence with an invented dish or an amount that no tool returned is dropped.
"""

import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process

from twiggy.assistant_views import DishView
from twiggy.language import in_english_letters
from twiggy.menu import Size
from twiggy.understand import Claims, Words

_DISH = re.compile(r"[\[(]*\b(D\d{4})\b[\])]*", re.IGNORECASE)
_RUPEES = re.compile(r"(?:₹|\brs\.?|\binr)\s*(\d[\d,]*)|(\d[\d,]*)\s*(?:rupees|rupaye|rs)\b", re.I)
_END = re.compile(r"(?<!\brs)(?<!\bRs)([.!?।]+[\"')\]]*)(\s+|$)|\n+")
_DECORATION = re.compile(r"[*_#`]+|^\s*[-•]\s+", re.MULTILINE)
_WORD = re.compile(r"[^\W_]+|[^\w\s.,!'\u2019\"-]")
# "Hundreds of restaurants" is a guess, and "25 restaurants" must be a number that we know.
_VAGUE = re.compile(r"\b(?:hundreds|thousands|dozens)\b", re.IGNORECASE)
_COUNTED = re.compile(r"\b(\d{1,5})\s+(?:restaurants?|kitchens?|dishes)\b", re.IGNORECASE)
_NOT = re.compile(
    r"\b(?:not|never|cannot|no|nahi|if|when|after|until)\b|n['\u2019]t\b", re.IGNORECASE
)
_PARTS = re.compile(r"[,;:]|\b(?:but|and|so|par|aur|lekin)\b", re.IGNORECASE)
# "We do not have any jain dishes", but not "there is no discount".
MISSING = re.compile(
    r"\b(?:(?:do|could|can) ?(?:not|n['\u2019]t) (?:have|find|see) (?:any|specific)"
    r"|(?:there (?:are|is)|we have) (?:no|nothing))\b(?:\W+\w+){0,4}?\W+"
    r"(?:dish|dishes|foods?|options?|restaurants?|kitchens?|labels?|available|open|right now)\b",
    re.IGNORECASE,
)
LONGEST_COMMAND = 12
_SKIN = re.compile("[\ufe0f\U0001f3fb-\U0001f3ff]")


def without_thinking(said: str, words: Words) -> str:
    """ "Umm 300 ke andar" without the "umm". A message that is nothing else stays."""
    kept = [
        w
        for w in said.split()
        if re.sub(r"(.)\1{2,}", r"\1\1", w.casefold().strip(",.!?\u2026\u0964-"))
        not in words.thinking_sounds
    ]
    return " ".join(kept) or said


def read_answer(said: str, words: Words, question: str = "order") -> bool | None:
    """True or False only if the message is nothing but a yes or a no to this kind of question."""
    tokens = _tokens(said, words)
    if not tokens or any(t not in words.answers for t in tokens):
        return None
    if any(t in words.no for t in tokens):
        return False
    yes = any(t in words.yes for t in tokens) or any(
        f" {phrase} " in f" {' '.join(tokens)} " for phrase in words.yes_together
    )
    if any(t in words.cancel for t in tokens):
        if question == "cancel":
            return True
        # "Cancel" says no to a bill. "Cancel order" may mean the order that is on its way.
        return None if yes else False
    return True if yes else None


def only_polite(said: str, words: Words) -> bool:
    """Such as "looks good": friendly, but too vague to spend money on."""
    tokens = _tokens(said, words)
    return bool(tokens) and all(t in words.around_an_answer for t in tokens)


def read_command(said: str, words: Words) -> str | None:
    """The name of a command, only if the message is nothing else."""
    tokens = [t for t in _tokens(said, words) if t != "?"]
    if len(tokens) > LONGEST_COMMAND:
        return None
    return words.command_of.get(words.core(tokens)) or words.command_of.get(
        words.core(_spelled(t, words) for t in tokens)
    )


def _spelled(token: str, words: Words) -> str:
    """ "Discrount" means discount. Only for longer words that are almost right."""
    if len(token) < 6:
        return token
    near = process.extractOne(token, words.command_words, scorer=fuzz.ratio, score_cutoff=88)
    return near[0] if near else token


def read_quantity(said: str, words: Words) -> int | None:
    """ "Make it 1000" or "I said two". Nothing if the message is about anything else as well."""
    numbers = []
    # "Do" is two in Hindi, but it is also a part of many other words.
    if re.fullmatch(r"(?:nahi )?do (?:kar ?do|karo|chahiye)", " ".join(_tokens(said, words))):
        return 2
    for t in _tokens(said, words):
        if t.isdecimal() and len(t) <= 6:
            numbers.append(int(t))
        elif t in words.numbers:
            numbers.append(words.numbers[t])
        elif t not in words.around_a_quantity:
            return None
    return numbers[0] if len(numbers) == 1 and numbers[0] > 0 else None


def read_size(said: str, words: Words) -> Size | None:
    """ "Make it large", "bada kar do". Nothing if the message is about anything else as well."""
    sizes = set()
    around = words.around_a_quantity | words.ignore
    for t in _tokens(said, words):
        if t in words.sizes:
            sizes.add(words.sizes[t])
        elif t in words.not_before | words.vague or t not in around:
            return None
    return sizes.pop() if len(sizes) == 1 else None


def _tokens(said: str, words: Words) -> list[str]:
    said = in_english_letters(said, words)
    return [t.casefold() for t in _WORD.findall(_SKIN.sub("", said.replace("'", "")))]


def sentences(texts: Iterable[str]) -> set[str]:
    return {s.strip() for t in texts for s in re.split(r"(?<=[.!?।])\s+", t) if s.strip()}


def amounts(text: str) -> set[int]:
    return {int((a or b).replace(",", "")) for a, b in _RUPEES.findall(text)}


@dataclass
class Checker:
    """Takes the pieces of an answer as they arrive and gives back finished, checked sentences."""

    seen: Mapping[str, DishView]
    """Every dish that a tool returned in this turn or that is on the screen."""
    known_amounts: Collection[int]
    no_questions: bool = False
    """True once a bill is coming: a yes must then mean only that bill."""
    silent: bool = False
    """True once our own question is on the page. It says everything."""
    claims: Claims | None = None
    """What only our own code may say. A model once "put 50 in your cart" without doing it."""
    cart_changed: bool = False
    said_before: Collection[str] = ()
    """Sentences of the last answers. Nobody wants to hear the same line twice."""
    mentioned: list[str] = field(default_factory=list)
    really_there: bool = False
    """The first search found what was asked for, so nobody may say that there is none."""
    dropped: list[str] = field(default_factory=list)
    repeated: list[str] = field(default_factory=list)
    _waiting: str = ""

    def add(self, piece: str) -> Iterator[str]:
        self._waiting += piece
        while found := _END.search(self._waiting):
            # "₹300" or "[D05" may still be going on right at the end.
            if found.end() == len(self._waiting):
                return
            sentence, self._waiting = (
                self._waiting[: found.end()],
                self._waiting[found.end() :],
            )
            yield from self._check(sentence)

    def rest(self) -> Iterator[str]:
        sentence, self._waiting = self._waiting, ""
        yield from self._check(sentence)

    def _check(self, sentence: str) -> Iterator[str]:
        sentence = _DECORATION.sub("", sentence).strip()
        if not sentence or self.silent:
            return
        ids = [i.upper() for i in _DISH.findall(sentence)]
        if any(i not in self.seen for i in ids) or not self._is_true(sentence):
            self.dropped.append(sentence)
            return
        shown = _DISH.sub(lambda m: self._name(m.group(1).upper()), sentence)
        for i in ids:
            # Some write the name and the id: "Masala Dosa [D0001]".
            name = re.escape(self._name(i))
            shown = re.sub(rf"({name})\s*,?\s+{name}", r"\1", shown, flags=re.IGNORECASE)
        if shown in self.said_before:
            self.repeated.append(shown)
            return
        self.mentioned += [i for i in dict.fromkeys(ids) if i not in self.mentioned]
        yield shown

    def _is_true(self, sentence: str) -> bool:
        if "?" in sentence:
            return not self.no_questions
        counted = {int(n) for n in _COUNTED.findall(sentence)}
        if (amounts(sentence) | counted) - set(self.known_amounts) or _VAGUE.search(sentence):
            return False
        if self.really_there and MISSING.search(sentence):
            return False
        if self.claims is None:
            return True
        forbidden = [*self.claims.done, *([] if self.cart_changed else self.claims.cart)]
        # Part by part: "I have saved it, but nobody is open" has a "no" and is still a claim.
        return not any(
            re.search(c, part, re.IGNORECASE)
            for part in _PARTS.split(sentence)
            if not _NOT.search(part)
            for c in forbidden
        )

    def _name(self, dish_id: str) -> str:
        """Without the size and the price, which the card below shows."""
        return self.seen[dish_id].name.partition(" (")[0]
