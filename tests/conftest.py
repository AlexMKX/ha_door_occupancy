"""Load the actual integration and share source and clock fixtures."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

DOOR = "binary_sensor.front_door"
OCCUPANCY = "binary_sensor.binary_sensor_front_door_occupancy"


@pytest.fixture
def hass_config_dir() -> str:
    """Mount this project, not the fixture package's sample custom components."""
    return str(Path(__file__).resolve().parents[1])


@pytest.fixture(autouse=True)
def allow_custom_integrations(request: pytest.FixtureRequest) -> None:
    """Enable Home Assistant's loader to find the integration under test."""
    request.getfixturevalue("enable_custom_integrations")


@pytest.fixture(name="entry")
def make_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Install a legacy config entry without starting its platform."""
    entry = MockConfigEntry(domain="door_occupancy", data={"poll_interval": 300})
    entry.add_to_hass(hass)
    return entry


async def load(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Start discovery and wait for Home Assistant to add entities."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def set_door(hass: HomeAssistant, state: str, device_class: str = "door") -> None:
    """Set an access source without needing real hardware."""
    hass.states.async_set(DOOR, state, {"device_class": device_class})


@pytest.fixture(name="source")
def register_source(hass: HomeAssistant) -> er.RegistryEntry:
    """Give the source a persistent identity for rename and lifecycle tests."""
    return er.async_get(hass).async_get_or_create(
        "binary_sensor",
        "test_source",
        "source",
        suggested_object_id="front_door",
        original_device_class="door",
    )


async def advance(hass: HomeAssistant, seconds: int) -> None:
    """Advance Home Assistant's timers without waiting in real time."""
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


def occupancy(hass: HomeAssistant, entity_id: str = OCCUPANCY) -> str:
    """Read the exposed state, requiring the sensor to exist in Home Assistant."""
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state
