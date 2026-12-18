"""Constants for the Door Occupancy integration."""

from __future__ import annotations

from typing import Final

from homeassistant.components.binary_sensor import BinarySensorDeviceClass

DOMAIN: Final = "door_occupancy"

# Storage keys of the config entry's data (set by the config flow).
CONF_OCCUPANCY_TIMEOUT: Final = "occupancy_timeout"
CONF_INCLUDE_COVERS: Final = "include_covers"
CONF_INCLUDE_LOCKS: Final = "include_locks"
CONF_DOOR_TRIGGER: Final = "door_trigger"

# Which door transitions pulse occupancy (issue #16).
TRIGGER_OPENING: Final = "opening"
TRIGGER_BOTH: Final = "both"

DEFAULT_OCCUPANCY_TIMEOUT: Final = 15
DEFAULT_INCLUDE_COVERS: Final = True
DEFAULT_INCLUDE_LOCKS: Final = True
DEFAULT_DOOR_TRIGGER: Final = TRIGGER_OPENING

# Source domains that can represent an access point. Only binary sensors with
# device class "door" qualify; covers and locks qualify as a whole domain.
SOURCE_DOMAINS: Final = ("binary_sensor", "cover", "lock")
DOOR_DOMAIN: Final = "binary_sensor"

DOOR_DEVICE_CLASS: Final = BinarySensorDeviceClass.DOOR

# Platforms forwarded by async_setup_entry.
PLATFORMS: Final = ("binary_sensor",)
