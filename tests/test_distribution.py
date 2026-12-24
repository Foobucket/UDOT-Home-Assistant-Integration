# Copyright 2026 - Foobucket
"""Use the installed Core's Marketplace guard and verify the shipped asset layout."""

import json
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest
from awesomeversion import AwesomeVersion
from homeassistant.components.marketplace.repositories.base import (
    MarketplaceError,
    Repository,
    RepositoryManifest,
)

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "udot_utah"


def test_marketplace_floor_and_asset_versions():
    """Apply the same version guard that precedes a Marketplace install."""
    metadata = RepositoryManifest.from_dict(json.loads((ROOT / "hacs.json").read_text(encoding="utf-8")))
    marketplace = SimpleNamespace(version=AwesomeVersion("2026.12.2"))
    repository = SimpleNamespace(marketplace=marketplace)
    with pytest.raises(MarketplaceError):
        Repository._check_minimum_version(repository, metadata)
    marketplace.version = AwesomeVersion("2026.12.3")
    Repository._check_minimum_version(repository, metadata)
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    assert AwesomeVersion(version).valid and version == project["version"]
    assert f"## {version}" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert version in (COMPONENT / "www" / "panel.js").read_text(encoding="utf-8")
    assert {ts.stem for ts in (ROOT / "frontend" / "src").glob("*.ts")} == {
        js.stem for js in (COMPONENT / "www").glob("*.js")
    }
