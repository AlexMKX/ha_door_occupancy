"""Exercise transitions and timeout handling with Home Assistant's event loop."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from .conftest import advance, load, occupancy, set_door

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant_custom_component.common import MockConfigEntry


@pytest.mark.freeze_time("2026-12-18T12:00:00Z", real_asyncio=True)
async def test_opening_pulses_and_extends_until_last_timeout(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Repeat access without losing occupancy to the previous pulse's timer."""
    set_door(hass, "off")
    await load(hass, entry)
    assert occupancy(hass) == "off"

    set_door(hass, "on")
    assert occupancy(hass) == "on"
    freezer.tick(8)
    set_door(hass, "off")
    set_door(hass, "on")

    await advance(hass, 7)
    assert occupancy(hass) == "on"
    await advance(hass, 14)
    assert occupancy(hass) == "on"
    await advance(hass, 15)
    assert occupancy(hass) == "off"


@pytest.mark.freeze_time("2026-12-18T12:00:00Z", real_asyncio=True)
async def test_default_closing_does_not_extend_occupancy(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Closing a door should not hold the room occupied for another timeout."""
    set_door(hass, "off")
    await load(hass, entry)
    set_door(hass, "on")
    freezer.tick(8)
    set_door(hass, "off")

    await advance(hass, 7)
    assert occupancy(hass) == "off"


@pytest.mark.parametrize("invalid", ["unavailable", "unknown"])
async def test_first_valid_state_is_baseline_and_invalid_states_do_not_replace_it(
    hass: HomeAssistant, entry: MockConfigEntry, invalid: str
) -> None:
    """Reconnecting is not access, but the next actual opening still pulses."""
    set_door(hass, invalid)
    await load(hass, entry)
    set_door(hass, "off")
    assert occupancy(hass) == "off"

    set_door(hass, invalid)
    set_door(hass, "on")
    assert occupancy(hass) == "on"


@pytest.mark.parametrize(
    ("source_id", "occupancy_id", "states"),
    [
        ("lock.back", "binary_sensor.lock_back_occupancy", ("unlocked", "locked")),
        ("cover.garage", "binary_sensor.cover_garage_occupancy", ("open", "closing")),
    ],
)
async def test_lock_and_cover_changes_pulse_in_either_direction(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    source_id: str,
    occupancy_id: str,
    states: tuple[str, str],
) -> None:
    """Door trigger settings do not restrict covers or locks to opening."""
    before, after = states
    hass.states.async_set(source_id, before)
    await load(hass, entry)
    assert occupancy(hass, occupancy_id) == "off"

    hass.states.async_set(source_id, after)
    assert occupancy(hass, occupancy_id) == "on"
    await advance(hass, 15)
    assert occupancy(hass, occupancy_id) == "off"

    hass.states.async_set(source_id, before)
    assert occupancy(hass, occupancy_id) == "on"


async def test_attribute_only_changes_do_not_pulse(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """A new battery reading is not a new access event."""
    hass.states.async_set("lock.back", "locked", {"battery_level": 90})
    await load(hass, entry)
    hass.states.async_set("lock.back", "locked", {"battery_level": 89})
    assert occupancy(hass, "binary_sensor.lock_back_occupancy") == "off"


async def test_first_known_lock_state_does_not_pulse(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Locks ignore an unavailable startup baseline, despite pulsing both ways."""
    hass.states.async_set("lock.back", "unavailable")
    await load(hass, entry)
    hass.states.async_set("lock.back", "locked")
    assert occupancy(hass, "binary_sensor.lock_back_occupancy") == "off"
