"""What the Marketplace and hassfest need to find in the repository."""

import json
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "qlick"


def manifest():
    return json.loads((COMPONENT / "manifest.json").read_text())


def test_the_manifest_has_the_keys_the_marketplace_requires():
    m = manifest()
    for key in ("domain", "name", "version", "codeowners", "documentation", "issue_tracker"):
        assert m.get(key), key
    assert m["domain"] == COMPONENT.name == "qlick"
    assert re.fullmatch(r"\d+\.\d+\.\d+", m["version"])
    assert all(owner.startswith("@") for owner in m["codeowners"])


def test_manifest_keys_are_in_the_order_hassfest_wants():
    keys = list(manifest())
    assert keys[:2] == ["domain", "name"]
    assert keys[2:] == sorted(keys[2:])


def test_the_version_is_written_only_in_the_manifest():
    from qlick import const

    assert not hasattr(const, "VERSION")
    assert not hasattr(const, "PANEL_MODULE_URL")
    for source in COMPONENT.rglob("*.py"):
        assert not re.search(r"""["']\d+\.\d+\.\d+["']""", source.read_text()), source.name


def test_the_sidebar_icon_script_registers_the_icon_set():
    text = (COMPONENT / "www" / "qlick-icon.js").read_text()
    assert "customIcons.qlick" in text and "customIconsets.qlick" in text


def test_hacs_json_has_a_name():
    assert json.loads((ROOT / "hacs.json").read_text())["name"]


def test_the_brand_icon_is_a_256_pixel_png():
    data = (COMPONENT / "brand" / "icon.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (256, 256)


def test_the_workflows_run_the_two_checks():
    text = (ROOT / ".github" / "workflows" / "validate.yml").read_text()
    assert "hacs/action" in text and "hassfest" in text


def test_the_action_has_a_name_an_icon_and_text_for_every_field():
    folder = ROOT / "custom_components" / "qlick"
    text = json.loads((folder / "translations" / "en.json").read_text(encoding="utf-8"))["services"]
    icons = json.loads((folder / "icons.json").read_text(encoding="utf-8"))["services"]
    lines = (folder / "services.yaml").read_text(encoding="utf-8").splitlines()
    assert [line[:-1] for line in lines if not line.startswith(" ")] == list(text) == list(icons)
    fields = [line.strip()[:-1] for line in lines if line.startswith("    ") and line[4] != " "]
    assert fields == list(text["select_input"]["fields"])


def test_the_integration_is_the_only_one_in_the_repository():
    assert [p.name for p in (ROOT / "custom_components").iterdir() if p.is_dir() and p.name != "__pycache__"] == ["qlick"]
