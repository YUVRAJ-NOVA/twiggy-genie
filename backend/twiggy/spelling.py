"""Finds the known word that a typed one stands for: "panir", "chkn", "bir" or "पनीर"."""

import re
import unicodedata
from collections.abc import Iterable
from functools import lru_cache

from indic_transliteration import sanscript
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

# Below this, two words are too different to be a typo ("chicken" and "chickpea" score 80).
CLOSE_ENOUGH = 82
# People rarely get the first letter wrong, so then the rest must match better.
CLOSE_ENOUGH_NEW_START = 90
SHORTEST_TYPO = 4

# Hindi words have no single English spelling. These letters sound the same to most people.
_SAME_SOUND = [
    (re.compile(pattern), letter)
    for pattern, letter in [
        ("chh", "ch"),
        ("ph", "f"),
        ("sh", "s"),
        ("ck|q|c(?!h)", "k"),
        ("ch", "c"),
        ("x", "ks"),
        ("w", "v"),
        ("z", "j"),
        ("([bdgjkpt])h", r"\1"),
        ("ee", "i"),
        ("oo|ou", "u"),
        ("ao$", "av"),
        ("y", "i"),
        (r"(.)\1+", r"\1"),
        (r"(?<=..)s$", ""),
    ]
]
_DEVANAGARI = re.compile(r"[\u0900-\u0963\u0966-\u097f]+")


def sound(word: str) -> str:
    for pattern, letter in _SAME_SOUND:
        word = pattern.sub(letter, word)
    return word


def _roman(match: re.Match[str]) -> str:
    text: str = sanscript.transliterate(match[0], sanscript.DEVANAGARI, sanscript.OPTITRANS)
    # The dot under a letter is written as ".D", which would cut the word in two.
    text = text.replace(".", "")
    # A final short "a" is written in Hindi but not spoken: "panIra" is said "panir".
    text = re.sub("(?<=[^AIUaeiou])a$", "", text)
    return re.sub("m(?=[bcdfgjklpstvhn]|$)", "n", re.sub("M", "n", text).lower())


def plain(text: str) -> str:
    """Lower case, no accents, and Hindi letters turned into English ones."""
    text = _DEVANAGARI.sub(_roman, unicodedata.normalize("NFC", text)).lower()
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not "\u0300" <= c <= "\u036f")


class Speller:
    def __init__(self, words: Iterable[str]) -> None:
        self._sounds = {w: sound(w) for w in sorted(set(words))}
        # Most words come back with every key press, so remember the answers.
        self.find = lru_cache(maxsize=4096)(self._find)

    def _find(self, typed: str, unfinished: bool = False) -> list[str]:
        """The known words this can stand for; the surest kind of match wins.

        With `unfinished`, the person may still be typing, so "bir" can become "biryani".
        """
        if typed in self._sounds:
            return [typed]
        said = sound(typed)
        same = [w for w, s in self._sounds.items() if s == said] if len(typed) > 2 else []
        if same and not unfinished:
            return same
        if unfinished:
            starts = [
                w for w, s in self._sounds.items() if w.startswith(typed) or s.startswith(said)
            ]
            if starts:
                return starts
        return (
            self._closest(typed, said)
            or (self._closest(typed, said, unfinished=True) if unfinished else [])
            or self._same_consonants(typed, said)
        )

    def sounds_like(self, typed: str) -> bool:
        return sound(typed) in self._sounds.values()

    def _closest(self, typed: str, said: str, *, unfinished: bool = False) -> list[str]:
        if len(typed) < SHORTEST_TYPO:
            return []
        scores: dict[str, float] = {}
        for word, its_sound in self._sounds.items():
            if len(word) < SHORTEST_TYPO - 1:
                continue
            if unfinished:
                if len(its_sound) <= len(said):
                    continue
                score = fuzz.ratio(said, its_sound[: len(said)])
            else:
                score = max(fuzz.ratio(typed, word), fuzz.ratio(said, its_sound))
            enough = CLOSE_ENOUGH if said[0] == its_sound[0] else CLOSE_ENOUGH_NEW_START
            if score >= enough:
                scores[word] = score
        best = max(scores.values(), default=0)
        return [w for w, score in scores.items() if score == best]

    def _same_consonants(self, typed: str, said: str) -> list[str]:
        """People mix up vowels ("chikan") or leave them out ("chkn")."""
        no_vowels = not re.search("[aeiou]", typed)
        if len(typed) < (3 if no_vowels else 5):
            return []
        bones = re.sub("[aeiou]", "", said)
        return [
            w
            for w, s in self._sounds.items()
            if len(bones) > 2
            and re.sub("[aeiou]", "", s) == bones
            and (no_vowels or Levenshtein.distance(said, s) == 1)
        ]
