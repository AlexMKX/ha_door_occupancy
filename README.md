# Door Occupancy for Home Assistant

Auto-discovers doors, locks, and covers and creates occupancy
`binary_sensor` entities that pulse on access events. Use them as inputs
to presence-sensitive integrations such as Occupancy Fusion, Magic Areas,
and `auto_off`.

## Installation (HACS)

Requires Home Assistant 2026.12.2 or newer.

1. HACS → three-dot menu → **Custom repositories**
2. Add `https://github.com/AlexMKX/ha_door_occupancy` with category **Integration**
3. Search **Door Occupancy** in HACS and install
4. Restart Home Assistant
5. Settings → Devices & services → Add integration → **Door Occupancy**

## Configuration

Set during setup or under **Settings → Devices & services → Door Occupancy →
Configure**. Changes apply without restarting Home Assistant.

| Setting | Default | Effect |
| --- | --- | --- |
| Occupancy pulse duration (`occupancy_timeout`) | 15 s | How long a sensor stays on after a trigger (1–600 s). |
| Create occupancy sensors for covers (`include_covers`) | On | Include all covers. Turn off if automatic blinds or curtains should not signal presence. |
| Create occupancy sensors for locks (`include_locks`) | On | Include all locks. Turn off if automatic lock activity should not signal presence. |
| Door transitions (`door_trigger`) | Opening only | Choose **Opening and closing** to also pulse on door close. |

## What gets discovered

The integration creates one `binary_sensor.*_occupancy` entity for each:

- `binary_sensor.*` entity with `device_class: door`
- `lock.*` entity, if locks are included
- `cover.*` entity, if covers are included

Discovery runs at startup and reacts to sources being added, removed,
disabled, or reclassified. Renaming a registered source does not change
the occupancy entity ID.

## Occupancy sensor behavior

Each occupancy sensor starts `off`. A qualifying transition turns it `on`
for `occupancy_timeout` seconds. Another qualifying transition restarts
the timer. Doors pulse on opening by default; locks and covers pulse on
any change between valid states.

The first valid state sets the baseline without pulsing. `unknown`,
`unavailable`, and repeats of the last valid state do not pulse.

### Combining with a presence delay

If a downstream integration starts its own delay when the pulse turns off,
the two durations add up. A 15-second Door Occupancy pulse feeding a 60-second
Occupancy Fusion presence delay holds occupancy for about 75 seconds after the
last trigger, assuming no other activity.

## Entity binding

Each occupancy sensor appears on the same Home Assistant device card as its
source, if the source belongs to a device. Door Occupancy does not take
ownership of that device.

Home Assistant assigns the entity ID. For example, a standalone
`binary_sensor.front_door` typically gets
`binary_sensor.binary_sensor_front_door_occupancy`. The occupancy sensor
exposes its current source as the `source_entity_id` attribute.

## Running tests

With Python 3.14 and uv 0.13.8 or newer, run:

```sh
uv sync --locked --python 3.14
uv run --locked pytest --cov=custom_components/door_occupancy --cov-report=term-missing
```

The tests load the integration into Home Assistant and inspect states, timers,
and registries without hardware. The pinned fixture package declares an older
Core version; the test environment overrides that dependency to exercise
2026.12.2. See [CI](.github/workflows/ci.yml) for the lint, typing, dead-code,
duplicate-test, and mutation checks.

## Related

This integration was split out of
[`ha_auto_off`](https://github.com/AlexMKX/ha_auto_off) so it can be used
independently. `auto_off` consumes occupancy sensors (from this
integration or any other source) to drive auto-off logic for lights and
switches.
