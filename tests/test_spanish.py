# Copyright 2026 - Foobucket

"""Prevent missing translations or damaged Home Assistant substitutions."""

import json
from pathlib import Path
from string import Formatter

_TRANSLATIONS = Path(__file__).parents[1] / "custom_components" / "udot_utah" / "translations"


def _placeholders(text: str) -> list[str]:
    """Allow natural word order without dropping or duplicating any argument."""
    return sorted(key for _, key, _, _ in Formatter().parse(text) if key is not None)


def _compare(en: dict, es: dict, path: str = "") -> None:
    """Include the full key path in a failure so maintainers can find the label."""
    assert en.keys() == es.keys(), path
    for key, original in en.items():
        translated = es[key]
        label = f"{path}.{key}" if path else key
        if isinstance(original, dict):
            assert isinstance(translated, dict), label
            _compare(original, translated, label)
            continue
        assert isinstance(translated, str) and translated.strip(), label
        assert _placeholders(original) == _placeholders(translated), label
        if original != "{label}":
            assert original != translated, label


def test_spanish_catalog() -> None:
    """Cover configuration, selectors, entity labels, actions, repairs and errors."""
    en, es = (
        json.loads((_TRANSLATIONS / f"{lang}.json").read_text(encoding="utf-8")) for lang in ("en", "es")
    )
    _compare(en, es)
    assert "]({registration_url})" in es["config"]["step"]["user"]["description"]


def test_spanish_action_guide() -> None:
    """Keep the names and action IDs in the Spanish quick start in sync."""
    es = json.loads((_TRANSLATIONS / "es.json").read_text(encoding="utf-8"))
    guide = (Path(__file__).parents[1] / "docs" / "es.md").read_text(encoding="utf-8")
    for action, details in es["services"].items():
        assert f"udot_utah.{action}" in guide
        assert details["name"] in guide
