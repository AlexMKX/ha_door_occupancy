"""Let the older fixture distribution import Core 2026.12 before other plugins."""

from homeassistant.components import logger

# shortcut: remove this plugin and re-lock when the fixture package pins HA 2026.12.x.


def _clear_logger_overwrites(_hass: object) -> None:
    """Provide the removed logger helper; no test uses the logger integration."""
    raise NotImplementedError


# The fixture package imports this eagerly, even when its logger helper is unused.
logger.__dict__.setdefault("_clear_logger_overwrites", _clear_logger_overwrites)
