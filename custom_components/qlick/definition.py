"""RemoteDefinition: the static description of a remote model.

A data structure, not an object: it holds values and has no behavior that changes
it. One definition serves any number of remotes. Plain Python: nothing here
imports Home Assistant.

The definition files are also served to the browser, where the Remote view draws the image
from them. The image is in units of its own. Its style is the Remote view's business:

    "image": {
      "view": [x, y, width, height],
      "outline": <SVG path>,
      "details": <SVG path>,                              optional: lines that are not buttons
      "own_buttons": {"label": ..., "box": [x, y, width, height]},              optional
      "keys": {<button id>: {
        "box": [x, y, width, height],
        "path": <SVG path>,                    optional: the shape, if it is not a rectangle
        "text": ... or "icon": <SVG path, 24 by 24>         optional: instead of the label
        "at": [x, y]                          optional: where the text is, if not in the middle
      }},
      "pieces": [{              optional: several buttons that are one piece on the real remote
        "keys": [<button id>, ...],
        "path": <SVG path>,                        the shape of the whole piece
        "rocker": true,                            optional: its middle is lower than its ends
        "groove": <SVG path>,                      optional: a groove between the buttons
        "label": {"text": ..., "at": [x, y]}       optional: what it says between them
      }]
    }
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Group:
    id: str
    label: str

    def to_payload(self) -> dict[str, str]:
        return {"id": self.id, "label": self.label}


@dataclass(frozen=True)
class Button:
    """The id is fixed. A button can also belong to a QlickRemote, which can rename it.

    `repeats` and `holds` say what is normal when it is held. It is one of the two at most.
    """

    id: str
    label: str
    group: str
    repeats: bool = False  # it does the same again and again, such as volume
    holds: bool = False  # it does something else, such as OK

    def to_payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "group": self.group,
            "repeats": self.repeats,
            "holds": self.holds,
        }


@dataclass(frozen=True)
class Box:
    """A place on the image, in the image's own units."""

    x: float
    y: float
    width: float
    height: float

    def contains(self, other: Box) -> bool:
        return (
            self.x <= other.x
            and self.y <= other.y
            and other.x + other.width <= self.x + self.width
            and other.y + other.height <= self.y + self.height
        )


@dataclass(frozen=True)
class Key:
    """Where a button is on the image, and what is drawn there."""

    button: str
    box: Box
    path: str | None = None
    text: str | None = None
    icon: str | None = None
    at: tuple[float, float] | None = None


@dataclass(frozen=True)
class Piece:
    """Several buttons that are one piece on the real remote, such as volume up and down."""

    keys: tuple[str, ...]
    path: str
    rocker: bool = False
    groove: str | None = None
    label: str | None = None
    label_at: tuple[float, float] | None = None


@dataclass(frozen=True)
class Region:
    """The part of the image where a QlickRemote's own buttons go, such as a touchscreen."""

    label: str
    box: Box


@dataclass(frozen=True)
class Image:
    view: Box
    outline: str
    keys: tuple[Key, ...]
    details: str | None = None
    own_buttons: Region | None = None
    pieces: tuple[Piece, ...] = ()


@dataclass(frozen=True)
class RemoteDefinition:
    id: str
    name: str
    groups: tuple[Group, ...]
    buttons: tuple[Button, ...]
    image: Image

    @property
    def button_ids(self) -> frozenset[str]:
        return frozenset(b.id for b in self.buttons)


def _parse_box(value: Any, what: str) -> Box:
    numbers = value if isinstance(value, list) else []
    if len(numbers) != 4 or not all(type(n) in (int, float) for n in numbers):
        raise ValueError(f"{what} must be four numbers: x, y, width and height")
    box = Box(*numbers)
    if box.width <= 0 or box.height <= 0:
        raise ValueError(f"{what} must have a width and a height")
    return box


def _parse_text(item: dict[str, Any], key: str, what: str) -> str | None:
    """An optional text. If it is there, it may not be empty."""
    value = item.get(key)
    if value is not None and (not isinstance(value, str) or not value):
        raise ValueError(f"{key!r} of {what} must be text")
    return value


def _parse_place(value: Any, view: Box, what: str) -> tuple[float, float]:
    numbers = value if isinstance(value, list) else []
    if len(numbers) != 2 or not all(type(n) in (int, float) for n in numbers):
        raise ValueError(f"'at' of {what} must be two numbers: x and y")
    if not view.contains(Box(*numbers, 0, 0)):
        raise ValueError(f"'at' of {what} is not inside the image")
    return (numbers[0], numbers[1])


def _parse_key(button: str, item: Any, view: Box, source: str) -> Key:
    what = f"the key of button {button} in {source}"
    if not isinstance(item, dict):
        raise ValueError(f"There is something wrong with {what}")
    box = _parse_box(item.get("box"), f"'box' of {what}")
    if not view.contains(box):
        raise ValueError(f"'box' of {what} is not inside the image")
    text, icon = _parse_text(item, "text", what), _parse_text(item, "icon", what)
    if text and icon:
        raise ValueError(f"There is a text and an icon for {what}")
    at = _parse_place(item["at"], view, what) if "at" in item else None
    return Key(button, box, _parse_text(item, "path", what), text, icon, at)


def _parse_pieces(items: Any, ids: list[str], view: Box, what: str) -> tuple[Piece, ...]:
    """A button is in one piece at most."""
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError(f"There is something wrong with 'pieces' of {what}")
    pieces: list[Piece] = []
    left = set(ids)
    for item in items:
        keys = item.get("keys")
        if not isinstance(keys, list) or len(keys) < 2:
            raise ValueError(f"A piece of {what} needs the ids of two buttons or more")
        for key in keys:
            if key not in left:
                raise ValueError(f"Button {key} of a piece of {what} is unknown or in two pieces")
            left.remove(key)
        name = f"the piece with {keys[0]} of {what}"
        path = _parse_text(item, "path", name)
        if path is None:
            raise ValueError(f"There is no 'path' in {name}")
        rocker = item.get("rocker", False)
        if not isinstance(rocker, bool):
            raise ValueError(f"'rocker' of {name} must be true or false")
        text = at = None
        if (label := item.get("label")) is not None:
            text = _parse_text(label, "text", name) if isinstance(label, dict) else None
            if text is None:
                raise ValueError(f"The label of {name} needs a text")
            at = _parse_place(label.get("at"), view, name)
        pieces.append(Piece(tuple(keys), path, rocker, _parse_text(item, "groove", name), text, at))
    return tuple(pieces)


def _parse_image(data: Any, buttons: list[Button], source: str) -> Image:
    """Read the image. Every button has exactly one place on it."""
    what = f"the image in {source}"
    if not isinstance(data, dict) or not isinstance(data.get("keys"), dict):
        raise ValueError(f"There is something wrong with {what}")
    view = _parse_box(data.get("view"), f"'view' of {what}")
    outline = _parse_text(data, "outline", what)
    if outline is None:
        raise ValueError(f"There is no 'outline' in {what}")
    ids = [b.id for b in buttons]
    if wrong := sorted(set(ids) ^ set(data["keys"])):
        raise ValueError(f"The buttons and the keys of {what} differ: {', '.join(wrong)}")
    keys = tuple(_parse_key(i, data["keys"][i], view, source) for i in ids)
    region = data.get("own_buttons")
    if region is not None:
        label = _parse_text(region, "label", what) if isinstance(region, dict) else None
        if label is None:
            raise ValueError(f"'own_buttons' of {what} needs a label")
        region = Region(label, _parse_box(region.get("box"), f"'own_buttons' of {what}"))
        if not view.contains(region.box):
            raise ValueError(f"'own_buttons' of {what} is not inside the image")
    pieces = _parse_pieces(data.get("pieces", []), ids, view, what)
    return Image(view, outline, keys, _parse_text(data, "details", what), region, pieces)


def parse_definition(data: dict[str, Any], source: str = "definition") -> RemoteDefinition:
    """Build a RemoteDefinition from loaded JSON, checking it as it goes."""
    for key in ("id", "name", "groups", "buttons", "image"):
        if key not in data:
            raise ValueError(f"{source} has no {key!r}")
    groups: list[Group] = []
    group_ids: set[str] = set()
    for item in data["groups"]:
        if "id" not in item or "label" not in item:
            raise ValueError(f"A group in {source} needs an id and a label")
        if item["id"] in group_ids:
            raise ValueError(f"Group id {item['id']} appears twice in {source}")
        group_ids.add(item["id"])
        groups.append(Group(str(item["id"]), str(item["label"])))
    buttons: list[Button] = []
    seen: set[str] = set()
    for item in data["buttons"]:
        if "id" not in item or "label" not in item:
            raise ValueError(f"A button in {source} needs an id and a label")
        if item["id"] in seen:
            raise ValueError(f"Button id {item['id']} appears twice in {source}")
        group = str(item.get("group", ""))
        if group not in group_ids:
            raise ValueError(
                f"Button {item['id']} in {source} is in an unknown group {group!r}"
            )
        held = {key: item.get(key, False) for key in ("repeats", "holds")}
        for key, value in held.items():
            if not isinstance(value, bool):
                raise ValueError(f"{key!r} of button {item['id']} in {source} must be true or false")
        if all(held.values()):
            raise ValueError(f"Button {item['id']} in {source} can't have both 'repeats' and 'holds'")
        seen.add(item["id"])
        buttons.append(Button(str(item["id"]), str(item["label"]), group, **held))
    return RemoteDefinition(
        str(data["id"]),
        str(data["name"]),
        tuple(groups),
        tuple(buttons),
        _parse_image(data["image"], buttons, source),
    )


def load_definition(path: Path) -> RemoteDefinition:
    """Read and check one definition file."""
    path = Path(path)
    return parse_definition(json.loads(path.read_text(encoding="utf-8")), str(path))


def load_definitions(directory: Path) -> dict[str, RemoteDefinition]:
    """Read every definition file in a folder, keyed by definition id.

    A file is named after its id, because that is how the Remote view asks for it.
    """
    found: dict[str, RemoteDefinition] = {}
    for path in sorted(Path(directory).glob("*.json")):
        definition = load_definition(path)
        if definition.id != path.stem:
            raise ValueError(f"The id in {path} is {definition.id}, not the name of the file")
        found[definition.id] = definition
    return found
