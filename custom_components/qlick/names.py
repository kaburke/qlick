"""Names: cleaning them, comparing them, and the fixed ids made from them. Plain Python."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from .const import GLOBAL
from .definition import Button

_DIGIT_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}  # fmt: skip


def clean_name(name: Any) -> str:
    """A name without stray spaces, or "" if it is not usable text."""
    return " ".join(name.split()) if isinstance(name, str) else ""


def normalise(text: str) -> str:
    """Compare names loosely: ignore case, spaces and punctuation; read "Five" as 5."""
    words = re.findall(r"[a-z0-9]+", text.casefold())
    return "".join(_DIGIT_WORDS.get(w, w) for w in words)


def button_keys(button: Button) -> set[str]:
    """The normalised names that a button of a remote answers to."""
    keys = {normalise(button.label), normalise(button.id)}
    if button.id.startswith("num_"):
        keys.add(normalise(button.id[4:]))
    keys.discard("")
    return keys


def is_id(value: Any) -> bool:
    """Whether a value has the form that new_id gives."""
    return isinstance(value, str) and value != GLOBAL and re.fullmatch(r"[a-z0-9_]+", value) is not None


def new_id(name: str, taken: Iterable[str], fallback: str) -> str:
    """A readable id made from the name, such as "watch_tv", that is not in `taken`.

    It has only letters, digits and underscores, and never equals the global scope.
    `fallback` is used for a name with no usable characters.
    """
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_") or fallback
    used = {GLOBAL, *(t.casefold() for t in taken)}
    candidate, n = base, 2
    while candidate in used:
        candidate, n = f"{base}_{n}", n + 1
    return candidate
