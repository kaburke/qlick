"""Errors shared by Qlick's objects. Plain Python: nothing here imports Home Assistant."""

from __future__ import annotations


class ConfigError(Exception):
    """A change that Qlick refuses. The message is shown to the person.

    `part` says which part of the change it is about, if the change has several: the gesture.
    """

    part: str | None = None

    def __init__(self, message: str, path: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.path = path

    def __str__(self) -> str:
        return f"{self.path}: {self.message}" if self.path else self.message
