"""Submit real Home Assistant forms and measure the resulting behaviour."""

from __future__ import annotations

from typing import TYPE_CHECKING

import probatio
import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector, translation

from .conftest import advance, occupancy, set_door

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_config_and_options_apply_without_restart(hass: HomeAssistant) -> None:
    """The saved direction, timeout and disabled domains take effect on reload."""
    set_door(hass, "on")
    hass.states.async_set("lock.back", "locked")
    hass.states.async_set("cover.garage", "closed")
    flow = hass.config_entries.flow
    form = await flow.async_init("door_occupancy", context={"source": "user"})
    assert form["type"] is FlowResultType.FORM
    result = await flow.async_configure(form["flow_id"], {"occupancy_timeout": 15})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    await hass.async_block_till_done()
    assert occupancy(hass) == "off"
    assert occupancy(hass, "binary_sensor.lock_back_occupancy") == "off"
    assert occupancy(hass, "binary_sensor.cover_garage_occupancy") == "off"

    set_door(hass, "off")
    assert occupancy(hass) == "off"

    options = hass.config_entries.options
    form = await options.async_init(entry.entry_id)
    assert form["type"] is FlowResultType.FORM
    assert form["step_id"] == "init"
    result = await options.async_configure(
        form["flow_id"],
        {
            "occupancy_timeout": 3,
            "door_trigger": "both",
            "include_covers": False,
            "include_locks": False,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    set_door(hass, "on")
    await advance(hass, 3)
    assert occupancy(hass) == "off"
    set_door(hass, "off")
    assert occupancy(hass) == "on"
    await advance(hass, 2)
    assert occupancy(hass) == "on"
    await advance(hass, 3)
    assert occupancy(hass) == "off"

    registry = er.async_get(hass)
    for domain, state in (("cover", "closed"), ("lock", "locked")):
        new_source = registry.async_get_or_create(
            domain, "test_source", domain, suggested_object_id="new"
        )
        hass.states.async_set(new_source.entity_id, state)
        registry.async_update_entity(new_source.entity_id, name="Updated source")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.cover_new_occupancy") is None
    assert hass.states.get("binary_sensor.lock_new_occupancy") is None
    assert occupancy(hass, "binary_sensor.cover_garage_occupancy") == "unavailable"
    assert occupancy(hass, "binary_sensor.lock_back_occupancy") == "unavailable"

    form = await options.async_init(entry.entry_id)
    schema = form["data_schema"]
    assert schema is not None
    assert schema({}) == {
        "occupancy_timeout": 3,
        "door_trigger": "both",
        "include_covers": False,
        "include_locks": False,
    }
    duplicate = await flow.async_init("door_occupancy", context={"source": "user"})
    assert duplicate["type"] is FlowResultType.ABORT
    assert duplicate["reason"] == "already_configured"


async def test_setup_form_validates_timeout_and_translates_door_choices(
    hass: HomeAssistant,
) -> None:
    """Reject invalid delays and expose labelled door transitions to the UI."""
    form = await hass.config_entries.flow.async_init(
        "door_occupancy", context={"source": "user"}
    )
    schema = form["data_schema"]
    assert schema is not None
    assert schema({}) == {
        "occupancy_timeout": 15,
        "door_trigger": "opening",
        "include_covers": True,
        "include_locks": True,
    }
    for seconds in (0, 601):
        with pytest.raises(probatio.Invalid):
            schema({"occupancy_timeout": seconds})
    assert schema({"occupancy_timeout": "1"})["occupancy_timeout"] == 1
    assert schema({"occupancy_timeout": 600})["occupancy_timeout"] == 600

    trigger = schema.schema["door_trigger"]
    assert isinstance(trigger, selector.SelectSelector)
    select = trigger.serialize()["selector"]["select"]
    assert select["mode"] == "dropdown"
    labels = await translation.async_get_translations(
        hass, "en", "selector", ["door_occupancy"]
    )
    prefix = f"component.door_occupancy.selector.{select['translation_key']}.options"
    for option in select["options"]:
        assert labels[f"{prefix}.{option}"]
