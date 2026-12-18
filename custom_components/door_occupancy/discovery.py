"""Reconcile occupancy sensors when Home Assistant sources change."""

from __future__ import annotations

from asyncio import Lock
from typing import TYPE_CHECKING

from homeassistant.const import EVENT_STATE_CHANGED, EntityStateAttribute
from homeassistant.core import callback, split_entity_id
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device import async_entity_id_to_device_id
from homeassistant.helpers.event import (
    async_track_state_added_domain,
    async_track_state_removed_domain,
)

from .binary_sensor import DoorOccupancyBinarySensor
from .const import (
    CONF_DOOR_TRIGGER,
    CONF_INCLUDE_COVERS,
    CONF_INCLUDE_LOCKS,
    CONF_OCCUPANCY_TIMEOUT,
    DEFAULT_DOOR_TRIGGER,
    DEFAULT_INCLUDE_COVERS,
    DEFAULT_INCLUDE_LOCKS,
    DEFAULT_OCCUPANCY_TIMEOUT,
    DOMAIN,
    DOOR_DEVICE_CLASS,
    DOOR_DOMAIN,
    SOURCE_DOMAINS,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State
    from homeassistant.helpers.entity_platform import EntityPlatform

    from . import DoorOccupancyConfigEntry


class DoorOccupancyManager:
    """Own the source listeners and the occupancy entities accepted by Core."""

    def __init__(self, hass: HomeAssistant, entry: DoorOccupancyConfigEntry) -> None:
        """Read settings and remember registry IDs even while sources lack states."""
        self._hass = hass
        self._entry = entry
        self._registry = er.async_get(hass)
        self._sources = {
            source.entity_id: source.id
            for source in self._registry.entities.values()
            if source.domain in SOURCE_DOMAINS and source.platform != DOMAIN
        }
        self._sensors: dict[str, DoorOccupancyBinarySensor] = {}
        self._platform: EntityPlatform | None = None
        self._lock = Lock()
        self._unsubs: list[Callable[[], None]] = []
        self._domains = {DOOR_DOMAIN}
        if entry.data.get(CONF_INCLUDE_COVERS, DEFAULT_INCLUDE_COVERS):
            self._domains.add("cover")
        if entry.data.get(CONF_INCLUDE_LOCKS, DEFAULT_INCLUDE_LOCKS):
            self._domains.add("lock")

    async def async_start(self, platform: EntityPlatform) -> None:
        """Watch discovery events and reconcile sources already present at setup."""
        self._platform = platform
        hass = self._hass
        self._unsubs = [
            async_track_state_added_domain(
                hass, self._domains, self._state_added_removed
            ),
            async_track_state_removed_domain(
                hass, self._domains, self._state_added_removed
            ),
            hass.bus.async_listen(
                EVENT_STATE_CHANGED,
                self._state_changed,
                event_filter=self._tracks_change,
            ),
            hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED, self._registry_changed
            ),
        ]
        for entity_id in hass.states.async_entity_ids(self._domains):
            await self._reconcile(entity_id)

    async def async_stop(self) -> None:
        """Unsubscribe and drain any in-flight reconciliation before platform unload."""
        platform = self._platform
        self._platform = None
        for unsub in self._unsubs:
            unsub()
        async with self._lock:
            if platform is not None:
                for sensor in self._sensors.values():
                    if platform.entities.get(sensor.entity_id) is sensor:
                        await sensor.async_remove(force_remove=True)
            self._sensors.clear()

    def _eligible(self, state: State, source: er.RegistryEntry | None) -> bool:
        if state.domain not in self._domains or state.attributes.get(
            EntityStateAttribute.RESTORED
        ):
            return False
        if source is not None and source.disabled:
            return False
        if state.domain != DOOR_DOMAIN:
            return True
        device_class = state.attributes.get(EntityStateAttribute.DEVICE_CLASS)
        if source is not None:
            device_class = (
                source.device_class or device_class or source.original_device_class
            )
        return device_class == DOOR_DEVICE_CLASS

    @staticmethod
    def _eligibility_changed(old: State, new: State) -> bool:
        return old.attributes.get(EntityStateAttribute.RESTORED) != new.attributes.get(
            EntityStateAttribute.RESTORED
        ) or (
            new.domain == DOOR_DOMAIN
            and old.attributes.get(EntityStateAttribute.DEVICE_CLASS)
            != new.attributes.get(EntityStateAttribute.DEVICE_CLASS)
        )

    @callback
    def _tracks_change(self, data: EventStateChangedData) -> bool:
        old, new = data["old_state"], data["new_state"]
        return (
            old is not None
            and new is not None
            and new.domain in self._domains
            and (new.entity_id in self._sensors or self._eligibility_changed(old, new))
        )

    @callback
    def _state_changed(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        assert old is not None  # noqa: S101 - guaranteed by the event filter
        assert new is not None  # noqa: S101 - guaranteed by the event filter
        if self._eligibility_changed(old, new):
            self._schedule_reconcile(new.entity_id)
        elif (
            (sensor := self._sensors.get(new.entity_id)) is not None
            and self._platform is not None
            and self._platform.entities.get(sensor.entity_id) is sensor
        ):
            sensor.async_source_changed(new.state)

    @callback
    def _state_added_removed(self, event: Event[EventStateChangedData]) -> None:
        self._schedule_reconcile(event.data["entity_id"])

    @callback
    def _registry_changed(
        self, event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        data = event.data
        entity_id = data["entity_id"]
        if split_entity_id(entity_id)[0] not in SOURCE_DOMAINS:
            return
        if data["action"] == "update" and (old := data.get("old_entity_id")):
            self._schedule_reconcile(old)
        self._schedule_reconcile(entity_id)

    @callback
    def _schedule_reconcile(self, entity_id: str) -> None:
        self._entry.async_create_task(
            self._hass, self._reconcile(entity_id), "Discover source"
        )

    async def _reconcile(self, entity_id: str) -> None:
        """Match the live sensor to its source without discarding user settings."""
        async with self._lock:
            if (platform := self._platform) is None:
                return
            registry = self._registry
            source = registry.async_get(entity_id)
            if source is not None and source.platform == DOMAIN:
                return

            state = self._hass.states.get(entity_id)
            unique_id = self._sources.get(entity_id, entity_id)
            if source is not None:
                unique_id = self._sources[entity_id] = source.id
                self._migrate_fallback(entity_id, unique_id)
            deleted = source is None and unique_id != entity_id
            if deleted or state is None or not self._eligible(state, source):
                await self._remove_sensor(entity_id, platform)
                if deleted:
                    self._forget_deleted_source(entity_id, unique_id, state)
                return

            await self._ensure_sensor(state, unique_id, platform)

    async def _remove_sensor(self, entity_id: str, platform: EntityPlatform) -> None:
        sensor = self._sensors.pop(entity_id, None)
        if sensor is not None and platform.entities.get(sensor.entity_id) is sensor:
            await sensor.async_remove(force_remove=True)

    def _forget_deleted_source(
        self, entity_id: str, unique_id: str, state: State | None
    ) -> None:
        registry = self._registry
        # A rename also retires the old entity_id, but its UUID still exists.
        if registry.entities.get_entry(unique_id) is None and (
            saved_id := registry.async_get_entity_id(DOOR_DOMAIN, DOMAIN, unique_id)
        ):
            registry.async_remove(saved_id)
        if state is None:
            del self._sources[entity_id]

    async def _ensure_sensor(
        self, state: State, unique_id: str, platform: EntityPlatform
    ) -> None:
        entity_id = state.entity_id
        sensor = self._sensors.get(entity_id)
        if (
            sensor is not None
            and platform.entities.get(sensor.entity_id) is sensor
            and sensor.unique_id == unique_id
            and (saved := sensor.registry_entry) is not None
        ):
            device_id = async_entity_id_to_device_id(self._hass, entity_id)
            if saved.device_id != device_id:
                self._registry.async_update_entity(
                    sensor.entity_id, device_id=device_id
                )
            return

        await self._remove_sensor(entity_id, platform)
        if self._platform is None:
            return
        sensor = DoorOccupancyBinarySensor(
            self._hass,
            source=state,
            unique_id=unique_id,
            occupancy_timeout=self._entry.data.get(
                CONF_OCCUPANCY_TIMEOUT, DEFAULT_OCCUPANCY_TIMEOUT
            ),
            door_trigger=self._entry.data.get(CONF_DOOR_TRIGGER, DEFAULT_DOOR_TRIGGER),
        )
        # The setup callback only schedules an add; awaiting the platform gives
        # us its actual result (disabled/colliding entities are not accepted).
        await platform.async_add_entities([sensor])
        if platform.entities.get(sensor.entity_id) is sensor:
            self._sensors[entity_id] = sensor

    def _migrate_fallback(self, entity_id: str, unique_id: str) -> None:
        """Keep the existing helper if an unregistered source acquires a UUID."""
        registry = self._registry
        if (
            saved_id := registry.async_get_entity_id(DOOR_DOMAIN, DOMAIN, entity_id)
        ) and registry.async_get_entity_id(DOOR_DOMAIN, DOMAIN, unique_id) is None:
            registry.async_update_entity(saved_id, new_unique_id=unique_id)
