# Copyright 2026 - Foobucket

"""Keep the public reference aligned with the files and labels users install."""

import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from homeassistant.util.yaml import load_yaml_dict

from custom_components.udot_utah.definitions import DOMAIN, FEEDS

_ROOT = Path(__file__).parents[1]
_COMPONENT = _ROOT / "custom_components" / DOMAIN


def test_local_documentation_links():
    """Validate relative file links, images, and simple GitHub heading anchors offline."""
    for path in [*_ROOT.glob("*.md"), *(_ROOT / "docs").glob("*.md")]:
        text = path.read_text(encoding="utf-8")
        for link in re.findall(r"\]\(([^)\s]+)\)", text):
            url = urlsplit(link)
            if url.scheme:
                continue
            destination = (path.parent / unquote(url.path)).resolve() if url.path else path
            assert destination.is_relative_to(_ROOT) and destination.exists(), (path.name, link)
            if url.fragment:
                headings = re.findall(
                    r"^#+ (.+)$", destination.read_text(encoding="utf-8"), flags=re.MULTILINE
                )
                anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}
                assert unquote(url.fragment) in anchors, (path.name, link)


def test_entity_and_action_reference():
    """Catch drift between feed names, count labels, editor fields, and the guides."""
    names = json.loads((_COMPONENT / "translations/en.json").read_text(encoding="utf-8"))
    reference = (_ROOT / "docs/entities.md").read_text(encoding="utf-8")
    for key, feed in FEEDS.items():
        count = names["entity"]["sensor"][f"matching_{key}"]["name"]
        assert f"| {feed.name} | **{count}** |" in reference

    actions = (_ROOT / "docs/actions.md").read_text(encoding="utf-8")
    services = load_yaml_dict(_COMPONENT / "services.yaml")
    assert services.keys() == names["services"].keys()
    for key, service in services.items():
        translated = names["services"][key]
        assert translated["name"] in actions and f"{DOMAIN}.{key}" in actions
        assert service["fields"].keys() == translated["fields"].keys()
        for field in ("source", "sources"):
            if field in service["fields"]:
                assert set(service["fields"][field]["selector"]["select"]["options"]) == set(FEEDS)
