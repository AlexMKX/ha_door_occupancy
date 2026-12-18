"""Door Occupancy integration for Home Assistant."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, DOOR_DOMAIN, PLATFORMS, SOURCE_DOMAINS
from .discovery import DoorOccupancyManager

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

type DoorOccupancyConfigEntry = ConfigEntry[DoorOccupancyManager]

_LEGACY_UNIQUE_ID_SUFFIX = "_occupancy"


async def _migrate_legacy_unique_ids(
    hass: HomeAssistant, config_entry: DoorOccupancyConfigEntry
) -> None:
    """Keep legacy entity IDs and settings while adopting stable source UUIDs."""
    ent_reg = er.async_get(hass)

    def migrate(entry: er.RegistryEntry) -> dict[str, str] | None:
        stem = entry.unique_id.removesuffix(_LEGACY_UNIQUE_ID_SUFFIX)
        for domain in SOURCE_DOMAINS:
            prefix = f"{domain}_"
            if stem != entry.unique_id and stem.startswith(prefix):
                source_id = f"{domain}.{stem[len(prefix) :]}"
                source = ent_reg.async_get(source_id)
                unique_id = source.id if source is not None else source_id
                if duplicate := ent_reg.async_get_entity_id(
                    DOOR_DOMAIN, DOMAIN, unique_id
                ):
                    ent_reg.async_remove(duplicate)
                return {"new_unique_id": unique_id}
        return None

    await er.async_migrate_entries(hass, config_entry.entry_id, migrate)


def _remove_legacy_devices(
    hass: HomeAssistant, entry: DoorOccupancyConfigEntry
) -> None:
    devices = dr.async_get(hass)
    owned_ids = {
        device.id
        for device in dr.async_entries_for_config_entry(devices, entry.entry_id)
    }
    if not owned_ids:
        return
    registry = er.async_get(hass)
    # Core deletes same-entry entities still linked to a removed device.
    for saved in er.async_entries_for_config_entry(registry, entry.entry_id):
        if saved.device_id in owned_ids:
            source = registry.async_get(saved.unique_id)
            target = source.device_id if source is not None else None
            registry.async_update_entity(
                saved.entity_id, device_id=None if target in owned_ids else target
            )
    for device_id in owned_ids:
        devices.async_remove_device(device_id)


async def async_setup_entry(
    hass: HomeAssistant, entry: DoorOccupancyConfigEntry
) -> bool:
    """Set up a Door Occupancy config entry."""
    await _migrate_legacy_unique_ids(hass, entry)
    _remove_legacy_devices(hass, entry)
    entry.runtime_data = DoorOccupancyManager(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(
    hass: HomeAssistant, entry: DoorOccupancyConfigEntry
) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(
    hass: HomeAssistant, entry: DoorOccupancyConfigEntry
) -> bool:
    """Stop discovery before unloading the entity platform."""
    await entry.runtime_data.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
