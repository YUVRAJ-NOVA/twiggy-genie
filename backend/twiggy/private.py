"""Finds what must never reach an AI model or a log, before anything else reads a message.

An address stays between the person and our database. Passwords, card numbers and keys do not even
get that far: they are taken out before the message is saved.
"""

import re
from dataclasses import dataclass
from enum import StrEnum

from twiggy.honest import read_command
from twiggy.language import in_english_letters
from twiggy.understand import LONGEST_TEXT, Reader, Words

_KEY = re.compile(r"\b(?:twg_|sk-|AIza|ghp_)[\w-]{6,}")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
# "J-755", "4B", "12/3": a number that names a house, not an amount.
_CODE = re.compile(r"\b(?:[A-Za-z]{1,2}[-/ ]?\d{1,5}|\d{1,5}[A-Za-z]|\d{1,5}[-/]\d{1,5})\b")
_WORD = re.compile(r"[^\W_]+")
_BIN = "••••••"


class Private(StrEnum):
    ADDRESS = "address"
    PASSWORD = "password"  # noqa: S105
    SECRET = "secret"  # noqa: S105


@dataclass(frozen=True, slots=True)
class Read:
    text: str
    """Safe to save."""
    kind: Private | None = None
    address: str | None = None
    """What seems to be the new address. The person sees it and can correct it before it counts."""


def listen(said: str, reader: Reader, words: Words, *, waiting_for_address: bool) -> Read:
    """After "Where shall I bring it?", an answer such as "Rose Villa, Juhu" is an address too."""
    if waiting_for_address:
        meaning = reader.read(said[:LONGEST_TEXT], "")
        food = bool(meaning.foods or meaning.cuisines or meaning.max_price)
        is_place = "," in said or bool(_CODE.search(said)) or _has(said, words.place_words)
        other = _has(said, words.not_a_place) or read_command(said, words) is not None
        waiting_for_address = is_place and not food and not other
    return read_private(said, words, waiting_for_address=waiting_for_address)


def read_private(said: str, words: Words, *, waiting_for_address: bool = False) -> Read:
    roman = in_english_letters(said, words)
    if roman != said:
        return _read_hindi(said, roman, words)
    tokens = [t.casefold() for t in _WORD.findall(said)]
    if words.passwords.intersection(tokens):
        # "Change my password" has nothing to hide. "My password is ..." has.
        harmless = words.around_a_password | words.around_an_address | words.answers
        harmless |= words.around_a_command | words.passwords
        return Read(said if harmless.issuperset(tokens) else _BIN, Private.PASSWORD)
    cleaned = _CARD.sub(lambda m: _BIN if _is_card(m.group()) else m.group(), said)
    cleaned = _KEY.sub(_BIN, cleaned)
    if cleaned != said:
        return Read(cleaned, Private.SECRET)
    if words.addresses.intersection(tokens):
        return Read(said, Private.ADDRESS, _new_address(said, words))
    if waiting_for_address and _looks_like_one(said, words):
        return Read(said, Private.ADDRESS, said.strip())
    return Read(said)


def _read_hindi(said: str, roman: str, words: Words) -> Read:
    """Hindi letters. The address is not taken out of the sentence; the person writes it down."""
    tokens = set(roman.split())
    if words.passwords & tokens:
        return Read(_BIN, Private.PASSWORD)
    cleaned = _KEY.sub(_BIN, _CARD.sub(lambda m: _BIN if _is_card(m.group()) else m.group(), said))
    if cleaned != said:
        return Read(cleaned, Private.SECRET)
    return Read(said, Private.ADDRESS if words.addresses & tokens else None)


def _has(said: str, some: frozenset[str]) -> bool:
    return bool(some.intersection(t.casefold() for t in _WORD.findall(said)))


def _is_card(number: str) -> bool:
    """The check that every card number passes (Luhn)."""
    digits = [int(c) for c in number if c.isdigit()]
    doubled = [d * 2 - 9 * (d > 4) for d in digits[-2::-2]]
    return (sum(digits[-1::-2]) + sum(doubled)) % 10 == 0


def _new_address(said: str, words: Words) -> str | None:
    """ "Change my address to 12 MG Road" -> "12 MG Road". Nothing for "what is my address?"."""
    found = [m for m in _WORD.finditer(said) if m.group().casefold() in words.addresses]
    before, after = said[: found[0].start()], said[found[-1].end() :]
    linked = re.match(
        rf"\s*(?::|=|-|,|\b(?:{'|'.join(sorted(words.address_is))})\b)+\s*", after, re.I
    )
    for text in (after[linked.end() :] if linked else "", after, before):
        text = _without_glue(text, words)
        if _looks_like_one(text, words) and (linked or any(c.isdigit() for c in text)):
            return text
    return None


def _without_glue(text: str, words: Words) -> str:
    """Takes words such as "is my new" off both ends."""
    glue = words.address_is | words.around_an_address
    parts = text.split()

    def is_glue(part: str) -> bool:
        plain = "".join(_WORD.findall(part)).casefold()
        return not plain or plain in glue

    while parts and is_glue(parts[0]):
        parts.pop(0)
    while parts and is_glue(parts[-1]):
        parts.pop()
    return " ".join(parts).strip(" ,.;:!-")


def _looks_like_one(text: str, words: Words) -> bool:
    tokens = [t.casefold() for t in _WORD.findall(text)]
    if text.rstrip().endswith("?") or words.not_an_address.intersection(tokens):
        return False
    return len(text) <= 300 and len(tokens) >= 2
