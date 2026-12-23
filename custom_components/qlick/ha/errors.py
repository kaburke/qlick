"""Turning Home Assistant's exceptions into short messages."""

from __future__ import annotations


def message_of(err: Exception) -> str:
    """A short, readable description of what Home Assistant complained about."""
    text = str(err).strip()
    return f"{type(err).__name__}: {text}" if text else type(err).__name__
