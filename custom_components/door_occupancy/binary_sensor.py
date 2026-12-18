"""Occupancy binary sensor pulsing on real state changes of a door-like source."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.entity_platform import async_get_current_platform
from homeassistant.helpers.event import async_call_later

from .const import DOOR_DOMAIN, TRIGGER_BOTH

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from homeassistant.core import HomeAssistant, State
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from . import DoorOccupancyConfigEntry

_IGNORED_STATES = {STATE_UNKNOWN, STATE_UNAVAILABLE}


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: DoorOccupancyConfigEntry,
    _async_add_entities: AddEntitiesCallback,
) -> None:
    """Start discovery on the platform for this entry."""
    await entry.runtime_data.async_start(async_get_current_platform())


class DoorOccupancyBinarySensor(BinarySensorEntity):
    """Hold occupancy on for one timeout after the latest qualifying transition."""

    _attr_should_poll = False
    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY
    _attr_icon = "mdi:motion-sensor"
    _attr_is_on = False

    def __init__(
        self,
        hass: HomeAssistant,
        *,
        source: State,
        unique_id: str,
        occupancy_timeout: float,
        door_trigger: str,
    ) -> None:
        """Seed the baseline, and link to the source's device without owning it."""
        self._attr_unique_id = unique_id
        self._attr_name = f"{source.entity_id} Occupancy"
        self._attr_extra_state_attributes = {"source_entity_id": source.entity_id}
        self.device_entry = async_entity_id_to_device(hass, source.entity_id)
        self._is_door = source.domain == DOOR_DOMAIN
        self._timeout = occupancy_timeout
        self._both = door_trigger == TRIGGER_BOTH
        self._previous = None if source.state in _IGNORED_STATES else source.state
        self._cancel_reset: Callable[[], None] | None = None

    @callback
    def async_source_changed(self, state: str) -> None:
        """Pulse on a qualifying transition, excluding invalid or initial states."""
        if state in _IGNORED_STATES:
            return
        previous = self._previous
        self._previous = state
        if previous is None or previous == state:
            return
        if self._is_door and not (
            (previous, state) == (STATE_OFF, STATE_ON)
            or (self._both and (previous, state) == (STATE_ON, STATE_OFF))
        ):
            return

        self._attr_is_on = True
        if self._cancel_reset is not None:
            self._cancel_reset()
        self._cancel_reset = async_call_later(self.hass, self._timeout, self._reset)
        self.async_write_ha_state()

    @callback
    def _reset(self, _now: datetime) -> None:
        self._cancel_reset = None
        self._attr_is_on = False
        self.async_write_ha_state()

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Cancel the timer before Core removes the sensor."""
        if self._cancel_reset is not None:
            self._cancel_reset()
            self._cancel_reset = None
        self._attr_is_on = False
