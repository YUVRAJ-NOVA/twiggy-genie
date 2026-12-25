"""Finds out how someone writes: English, Hinglish (Hindi in English letters) or Hindi.

"Ok", "2" or "paneer tikka" say nothing about it. Then the language of the message before stays.
"""

import re
from enum import StrEnum

from twiggy.spelling import plain
from twiggy.understand import Words

HINDI_LETTERS = re.compile("[\u0900-\u097f]")
_WORD = re.compile(r"[a-z]+")
SURE = 2


class Language(StrEnum):
    ENGLISH = "en"
    HINGLISH = "hinglish"
    HINDI = "hi"


NAME = {
    Language.ENGLISH: "English",
    Language.HINGLISH: "Hinglish: Hindi in English letters, mixed with English words",
    Language.HINDI: "Hindi in Devanagari letters",
}


def language_of(said: str, words: Words, before: Language) -> Language:
    if HINDI_LETTERS.search(said):
        return Language.HINDI
    tokens = _WORD.findall(said.casefold())
    hindi = sum(t in words.hinglish for t in tokens)
    english = sum(t in words.english for t in tokens)
    if hindi >= SURE or (hindi and not english):
        return Language.HINGLISH
    return Language.ENGLISH if english >= SURE else before


def in_english_letters(said: str, words: Words) -> str:
    """So that one word list is enough for both."""
    if not HINDI_LETTERS.search(said):
        return said
    roman = plain(said).replace("\u0964", " ").replace(".", "")
    return re.sub(r"[a-z]+", lambda m: words.hindi_sounds.get(m[0], m[0]), roman)
