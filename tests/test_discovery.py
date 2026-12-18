"""Verify source discovery, removal, identity and device linking in Core."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, TypedDict
from unittest.mock import patch

import pytest
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import EntityPlatform
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import DOOR, OCCUPANCY, advance, load, occupancy, set_door

if TYPE_CHECKING:
    from homeassistant.core import Event, HomeAssistant


class RegistryChange(TypedDict, total=False):
    """Device class and availability changes supported by the source registry."""

    device_class: str
    original_device_class: str
    disabled_by: er.RegistryEntryDisabler


async def test_source_added_after_setup_pulses_immediately(
    hass: HomeAssistant, entry: MockConfigEntry, caplog: pytest.LogCaptureFixture
) -> None:
    """Discover a just-added door before its first physical transition."""
    await load(hass, entry)
    set_door(hass, "off")
    set_door(hass, "on")
    await hass.async_block_till_done()
    assert occupancy(hass) == "on"
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


async def test_device_class_changes_in_both_directions(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """A window cannot pulse; the same entity can become a door and back."""
    set_door(hass, "off", "window")
    await load(hass, entry)
    assert hass.states.get(OCCUPANCY) is None

    set_door(hass, "off")
    await hass.async_block_till_done()
    assert occupancy(hass) == "off"

    set_door(hass, "on", "window")
    await hass.async_block_till_done()
    assert hass.states.get(OCCUPANCY) is None


@pytest.mark.parametrize(
    "change",
    [
        {"device_class": "window"},
        {"disabled_by": er.RegistryEntryDisabler.USER},
        {"original_device_class": "window"},
    ],
)
async def test_registry_change_updates_eligibility(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    source: er.RegistryEntry,
    change: RegistryChange,
) -> None:
    """Reconcile metadata changes even when HA has not written a new state."""
    registry = er.async_get(hass)
    hass.states.async_set(DOOR, "off")
    await load(hass, entry)
    assert occupancy(hass) == "off"

    registry.async_update_entity(source.entity_id, **change)
    await hass.async_block_till_done()
    assert hass.states.get(OCCUPANCY) is None
    assert registry.async_get(OCCUPANCY) is not None


@pytest.mark.parametrize("restored", [False, True])
async def test_disappearing_source_keeps_registry_until_source_deleted(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    source: er.RegistryEntry,
    *,
    restored: bool,
) -> None:
    """A source reload preserves user settings; deletion drops the sensor entry."""
    set_door(hass, "off")
    await load(hass, entry)
    registry = er.async_get(hass)
    saved = registry.async_update_entity(
        OCCUPANCY, new_entity_id="binary_sensor.hall_occupied", name="Hall occupied"
    )
    await hass.async_block_till_done()
    assert occupancy(hass, saved.entity_id) == "off"

    if restored:
        source.write_unavailable_state(hass)
    else:
        hass.states.async_remove(DOOR)
    await hass.async_block_till_done()
    assert hass.states.get(saved.entity_id) is None
    assert registry.async_get(saved.entity_id) == saved

    set_door(hass, "off")
    await hass.async_block_till_done()
    assert occupancy(hass, saved.entity_id) == "off"

    hass.states.async_remove(DOOR)
    await hass.async_block_till_done()
    registry.async_remove(DOOR)
    await hass.async_block_till_done()
    assert registry.async_get(saved.entity_id) is None

    set_door(hass, "off")
    await hass.async_block_till_done()
    assert occupancy(hass) == "off"


async def test_registry_removal_drops_sensor_with_live_source_state(
    hass: HomeAssistant, entry: MockConfigEntry, source: er.RegistryEntry
) -> None:
    """Registry removal must win even if the source state has not disappeared."""
    set_door(hass, "off")
    await load(hass, entry)
    registry = er.async_get(hass)
    registry.async_remove(source.entity_id)
    await hass.async_block_till_done()
    assert hass.states.get(OCCUPANCY) is None
    assert registry.async_get(OCCUPANCY) is None

    set_door(hass, "off", "window")
    set_door(hass, "on")
    await hass.async_block_till_done()
    assert hass.states.get(OCCUPANCY) is None


async def test_source_rename_preserves_occupancy_entity_id(
    hass: HomeAssistant, entry: MockConfigEntry, source: er.RegistryEntry
) -> None:
    """Retarget the same helper so existing automations keep their entity_id."""
    set_door(hass, "off")
    await load(hass, entry)
    registry = er.async_get(hass)
    renamed = registry.async_update_entity(
        DOOR, new_entity_id="binary_sensor.hall_door"
    )
    hass.states.async_remove(DOOR)
    await hass.async_block_till_done()
    saved = registry.async_get(OCCUPANCY)
    assert saved is not None
    assert saved.unique_id == source.id

    hass.states.async_set(renamed.entity_id, "off", {"device_class": "door"})
    await hass.async_block_till_done()

    hass.states.async_set(renamed.entity_id, "on", {"device_class": "door"})
    await hass.async_block_till_done()
    assert occupancy(hass) == "on"
    current = hass.states.get(OCCUPANCY)
    assert current is not None
    assert current.attributes["source_entity_id"] == renamed.entity_id
    saved = registry.async_get(OCCUPANCY)
    assert saved is not None
    assert saved.unique_id == source.id
    assert er.async_entries_for_config_entry(registry, entry.entry_id) == [saved]


@pytest.mark.parametrize(
    ("source_id", "registered"), [(DOOR, True), ("lock.back", False)]
)
async def test_migrate_legacy_entity_without_losing_settings(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    source: er.RegistryEntry,
    source_id: str,
    *,
    registered: bool,
) -> None:
    """Maintain both registry-backed and registry-less users' saved entity IDs."""
    if registered:
        set_door(hass, "off")
    else:
        hass.states.async_set(source_id, "locked")
    registry = er.async_get(hass)
    saved = registry.async_get_or_create(
        "binary_sensor",
        entry.domain,
        source_id.replace(".", "_") + "_occupancy",
        config_entry=entry,
        suggested_object_id="hall_occupied",
    )
    registry.async_update_entity(saved.entity_id, name="Hall occupied")
    if registered:
        registry.async_get_or_create(
            "binary_sensor",
            entry.domain,
            source.id,
            config_entry=entry,
            suggested_object_id="duplicate",
        )

    await load(hass, entry)
    current = registry.async_get(saved.entity_id)
    assert current is not None
    assert current.unique_id == (source.id if registered else source_id)
    assert current.name == "Hall occupied"
    assert occupancy(hass, saved.entity_id) == "off"
    assert er.async_entries_for_config_entry(registry, entry.entry_id) == [current]


async def test_late_source_registration_preserves_occupancy_entity_id(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Switch fallback identities to UUIDs without making a second helper."""
    set_door(hass, "off")
    await load(hass, entry)
    registry = er.async_get(hass)
    before = registry.async_get(OCCUPANCY)
    assert before is not None
    assert before.unique_id == DOOR

    hass.states.async_remove(DOOR)
    source = registry.async_get_or_create(
        "binary_sensor", "test_source", "source", suggested_object_id="front_door"
    )
    set_door(hass, "off")
    await hass.async_block_till_done()
    after = registry.async_get(OCCUPANCY)
    assert after is not None
    assert (after.id, after.unique_id) == (before.id, source.id)
    assert er.async_entries_for_config_entry(registry, entry.entry_id) == [after]


async def test_retry_after_real_platform_registration_rejection(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    source: er.RegistryEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The first transition after a conflict clears retries and pulses."""
    registry = er.async_get(hass)
    saved = registry.async_get_or_create(
        "binary_sensor",
        entry.domain,
        source.id,
        config_entry=entry,
        suggested_object_id="binary_sensor_front_door_occupancy",
    )
    hass.states.async_set(saved.entity_id, "unavailable")
    set_door(hass, "off")
    await load(hass, entry)
    assert occupancy(hass) == "unavailable"

    caplog.clear()
    hass.states.async_set(DOOR, "off", {"device_class": "door", "battery_level": 92})
    await hass.async_block_till_done()
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]

    hass.states.async_remove(saved.entity_id)
    set_door(hass, "on")
    await hass.async_block_till_done()
    assert occupancy(hass) == "on"
    await advance(hass, 15)
    assert occupancy(hass) == "off"


async def test_startup_removes_helper_for_source_deleted_while_unloaded(
    hass: HomeAssistant, entry: MockConfigEntry, source: er.RegistryEntry
) -> None:
    """Discard deleted UUID sources, but keep live UUID and registry-less helpers."""
    set_door(hass, "off")
    hass.states.async_set("lock.back", "locked")
    await load(hass, entry)
    registry = er.async_get(hass)
    other_source = registry.async_get_or_create(
        "lock", "test_source", "remote_lock", suggested_object_id="remote"
    )
    hass.states.async_set(other_source.entity_id, "locked")
    await hass.async_block_till_done()
    helpers = {
        saved.unique_id: saved.entity_id
        for saved in er.async_entries_for_config_entry(registry, entry.entry_id)
    }

    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_remove(source.entity_id)
    hass.states.async_remove(other_source.entity_id)
    registry.async_remove(source.entity_id)
    assert registry.async_get(helpers[source.id]) is not None

    await load(hass, entry)
    assert registry.async_get(helpers[source.id]) is None
    assert registry.async_get(helpers[other_source.id]) is not None
    assert registry.async_get(helpers["lock.back"]) is not None


async def test_user_disabled_helper_is_not_submitted_for_addition(
    hass: HomeAssistant, entry: MockConfigEntry, source: er.RegistryEntry
) -> None:
    """Don't hammer Core with add attempts for a user-disabled helper."""
    disabled = er.async_get(hass).async_get_or_create(
        "binary_sensor",
        entry.domain,
        source.id,
        config_entry=entry,
        suggested_object_id="hall_occupied",
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    set_door(hass, "off")
    with patch.object(
        EntityPlatform,
        "async_add_entities",
        autospec=True,
        side_effect=EntityPlatform.async_add_entities,
    ) as add:
        await load(hass, entry)
        set_door(hass, "on")
        set_door(hass, "off")
        await hass.async_block_till_done()

    add.assert_not_called()
    assert hass.states.get(disabled.entity_id) is None


async def test_delete_late_registered_source_while_its_state_is_gone(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Link the saved fallback identity before the newly registered source returns."""
    set_door(hass, "off")
    await load(hass, entry)
    assert occupancy(hass) == "off"

    hass.states.async_remove(DOOR)
    registry = er.async_get(hass)
    source = registry.async_get_or_create(
        "binary_sensor", "test_source", "source", suggested_object_id="front_door"
    )
    await hass.async_block_till_done()
    registry.async_remove(source.entity_id)
    await hass.async_block_till_done()
    assert registry.async_get(OCCUPANCY) is None


async def test_connection_only_device_is_linked_without_ownership(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """The occupancy sensor shares the foreign device without changing its owner."""
    owner = MockConfigEntry(domain="test_source")
    owner.add_to_hass(hass)
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(
        config_entry_id=owner.entry_id, connections={("mac", "02:00:00:00:00:01")}
    )
    registry = er.async_get(hass)
    source = registry.async_get_or_create(
        "binary_sensor",
        owner.domain,
        "source",
        config_entry=owner,
        device_id=device.id,
        suggested_object_id="front_door",
    )
    set_door(hass, "off")
    await load(hass, entry)

    (saved,) = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert saved.device_id == source.device_id
    linked_device = devices.async_get(device.id)
    assert linked_device is not None
    assert linked_device.config_entry_id == owner.entry_id
    assert dr.async_entries_for_config_entry(devices, entry.entry_id) == []
    assert occupancy(hass, saved.entity_id) == "off"

    set_door(hass, "on")
    registry.async_update_entity(source.entity_id, device_id=None)
    await hass.async_block_till_done()
    unlinked = registry.async_get(saved.entity_id)
    assert unlinked is not None
    assert unlinked.device_id is None
    assert occupancy(hass, saved.entity_id) == "on"

    registry.async_update_entity(source.entity_id, device_id=device.id)
    await hass.async_block_till_done()
    relinked = registry.async_get(saved.entity_id)
    assert relinked is not None
    assert relinked.device_id == device.id
    assert devices.async_get(device.id) == device
    assert occupancy(hass, saved.entity_id) == "on"


@pytest.mark.parametrize("source_device", ["foreign", "missing", "owned"])
async def test_migrate_legacy_owned_device_without_losing_entity_settings(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    source: er.RegistryEntry,
    source_device: str,
) -> None:
    """Keep the registry entry without relying on Core resurrecting it at discovery."""
    devices = dr.async_get(hass)
    registry = er.async_get(hass)
    identifiers = {("test_source", "front_door")}
    old_device = devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers=identifiers
    )
    target_id = None
    if source_device == "foreign":
        owner = MockConfigEntry(domain="test_source")
        owner.add_to_hass(hass)
        target = devices.async_get_or_create(
            config_entry_id=owner.entry_id, identifiers=identifiers
        )
        target_id = target.id
        registry.async_update_entity(source.entity_id, device_id=target_id)
    elif source_device == "owned":
        registry.async_update_entity(source.entity_id, device_id=old_device.id)
    else:
        registry.async_remove(source.entity_id)
    legacy = registry.async_get_or_create(
        "binary_sensor",
        entry.domain,
        "binary_sensor_front_door_occupancy",
        config_entry=entry,
        suggested_object_id="hall_occupied",
        device_id=old_device.id,
        disabled_by=er.RegistryEntryDisabler.USER
        if source_device == "missing"
        else None,
    )
    registry.async_update_entity(legacy.entity_id, name="Hall occupied")

    removed: set[str] = set()

    @callback
    def record_removal(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if event.data["action"] == "remove":
            removed.add(event.data["entity_id"])

    unsubscribe = hass.bus.async_listen(
        er.EVENT_ENTITY_REGISTRY_UPDATED, record_removal
    )
    try:
        await load(hass, entry)
    finally:
        unsubscribe()

    assert legacy.entity_id not in removed
    assert dr.async_entries_for_config_entry(devices, entry.entry_id) == []
    assert devices.async_get(old_device.id) is None
    migrated = registry.async_get(legacy.entity_id)
    assert migrated is not None
    assert migrated.id == legacy.id
    assert migrated.name == "Hall occupied"
    assert migrated.device_id == target_id
    assert hass.states.get(migrated.entity_id) is None

    set_door(hass, "off")
    await hass.async_block_till_done()
    if source_device == "missing":
        assert migrated.disabled
        assert hass.states.get(migrated.entity_id) is None
    else:
        assert occupancy(hass, migrated.entity_id) == "off"


async def test_unload_stops_discovery_and_removes_active_entities(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """After unload, discovery is detached and timer/source callbacks cannot pulse."""
    registry_events = er.EVENT_ENTITY_REGISTRY_UPDATED
    await load(hass, entry)
    set_door(hass, "off")
    await hass.async_block_till_done()
    set_door(hass, "on")
    assert occupancy(hass) == "on"
    before = hass.bus.async_listeners()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    after = hass.bus.async_listeners()
    assert after.get(EVENT_STATE_CHANGED, 0) < before[EVENT_STATE_CHANGED]
    assert after.get(registry_events, 0) < before[registry_events]
    assert occupancy(hass) == "unavailable"

    hass.states.async_set("lock.back", "locked")
    set_door(hass, "off")
    set_door(hass, "on")
    await advance(hass, 15)
    assert hass.states.get("binary_sensor.lock_back_occupancy") is None
    assert occupancy(hass) == "unavailable"
