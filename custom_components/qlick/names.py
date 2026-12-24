"""Names the user gives to things, and the fixed ids made from them. Plain Python."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from .const import GLOBAL


def clean_name(name: Any) -> str:
    """A name without stray spaces, or "" if it is not usable text."""
    return " ".join(name.split()) if isinstance(name, str) else ""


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
