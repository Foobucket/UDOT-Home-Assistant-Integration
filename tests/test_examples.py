# Copyright 2026 - Foobucket

"""Exercise the dashboard, editor metadata, and blueprints with Home Assistant."""

from pathlib import Path

import pytest
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, async_validate_config_item
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.helpers.icon import async_get_icons
from homeassistant.helpers.template import Template
from homeassistant.util.yaml import load_yaml_dict, parse_yaml
from test_home_assistant import _add_scope, _entity, hass, udot_api

from custom_components.udot_utah.definitions import DOMAIN

__all__ = ["hass", "udot_api"]
_ROOT = Path(__file__).parents[1]


@pytest.mark.parametrize(
    ("filename", "inputs"),
    [
        ("closure-notification", {"closure_entity": "binary_sensor.commute_full_closure_reported"}),
        ("record-changes", {"scope_entry": "test-scope", "user_actions": [{"delay": 1}]}),
        ("traffic-change", {"scope_entry": "test-scope", "user_actions": [{"delay": 1}]}),
    ],
)
async def test_automation_examples(hass, filename, inputs):
    """Substitute the supplied selectors and validate the resulting automation."""
    path = _ROOT / "blueprints" / "automation" / DOMAIN / f"{filename}.yaml"
    data = await hass.async_add_executor_job(load_yaml_dict, path)
    blueprint = Blueprint(data, expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    assert blueprint.validate() is None
    instance = BlueprintInputs(blueprint, {"use_blueprint": {"input": inputs}})
    instance.validate()
    automation = instance.async_substitute()
    assert await async_validate_config_item(hass, "automation", automation) is not None


async def test_commute_recipe(hass):
    """Validate the published YAML and render both coverage states with the HA template engine."""
    text = (_ROOT / "docs/recipes.md").read_text(encoding="utf-8")
    recipe = parse_yaml(text.split("```yaml\n", 1)[1].split("```", 1)[0])
    message = Template(recipe["actions"][-1]["data"]["message"], hass)
    assert "unavailable" in message.async_render()
    assert "unavailable" in message.async_render({"routes": {"unique_events": None}})
    result = {"unique_events": {"n": 1, "s": 0}, "shared_events": 2}
    rendered = message.async_render({"routes": result, "first": "n", "second": "s"})
    assert "share 2 reports" in rendered and "first has 1" in rendered and "second has 0" in rendered
    assert await async_validate_config_item(hass, "automation", recipe) is not None


async def test_dashboard_shows_unavailable_rows(hass, udot_api):
    """Summary rows stay discoverable through an outage without displaying stale counts."""
    entry = await _add_scope(hass, "Trip | home", ["events"], record_limit=1)
    path = _ROOT / "dashboards" / "utah-traffic.yaml"
    dashboard = await hass.async_add_executor_job(load_yaml_dict, path)
    flags, counts = (
        Template(card["content"], hass)
        for section in dashboard["views"][0]["sections"]
        for card in section["cards"]
        if card["type"] == "markdown"
    )
    assert "Reported" in flags.async_render()
    table = counts.async_render()
    assert "Matching events" in table and "| 2 | 1 |" in table
    assert "Trip | home" not in table

    entry.runtime_data.async_set_updated_data({})
    assert "Unavailable" in flags.async_render()
    assert "| Unavailable | — |" in counts.async_render()
    count = _entity(hass, entry, "sensor", "events:matching")
    assert hass.states.get(count.entity_id).attributes["state_class"] == "measurement"


async def test_entity_and_action_icons(hass, udot_api):
    """Verify Home Assistant finds the icon definitions under the published keys."""
    await _add_scope(hass, "Icons", ["events"], record_limit=1)
    entities = await async_get_icons(hass, "entity", [DOMAIN])
    services = await async_get_icons(hass, "services", [DOMAIN])
    assert entities[DOMAIN]["sensor"]["report_events"]["default"] == "mdi:traffic-cone"
    assert services[DOMAIN]["get_geojson"]["service"] == "mdi:map-outline"
