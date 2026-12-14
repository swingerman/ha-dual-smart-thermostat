# Home Assistant Dual Smart Thermostat component


The `dual_smart_thermostat` is an enhanced version of generic thermostat implemented in Home Assistant.

[![hacs_badge](https://img.shields.io/badge/HACS-Default-41BDF5.svg?style=for-the-badge)](https://github.com/swingerman/ha-dual-smart-thermostat) ![Release](https://img.shields.io/github/v/release/swingerman/ha-dual-smart-thermostat?style=for-the-badge) [![Python tests](https://img.shields.io/github/actions/workflow/status/swingerman/ha-dual-smart-thermostat/tests.yaml?style=for-the-badge&label=tests)](https://github.com/swingerman/ha-dual-smart-thermostat/actions/workflows/tests.yaml) [![Coverage](https://img.shields.io/sonar/coverage/swingerman_ha-dual-smart-thermostat?server=https%3A%2F%2Fsonarcloud.io&style=for-the-badge)](https://sonarcloud.io/dashboard?id=swingerman_ha-dual-smart-thermostat) [![Donate](https://img.shields.io/badge/Donate-PayPal-yellowgreen?style=for-the-badge&logo=paypal)](https://www.paypal.com/cgi-bin/webscr?cmd=_s-xclick&hosted_button_id=S6NC9BYVDDJMA&source=url)


[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=swingerman&repository=ha-dual-smart-thermostat&category=integration)


## Table of contents

- [Features](#features)
- [Examples](#examples)
- [Climate entities as devices](#climate-entities-as-devices)
- [Services](#services)
- [Configuration variables](#configuration-variables)
- [Troubleshooting](#troubleshooting)
- [Installation](#installation)

## Features

| Feature | Icon | Documentation |
| :--- | :---: | :---: |
| **Heater/Cooler Mode (Heat-Cool)** | ![cooler](docs/images/sun-snowflake-custom.png) | [docs](#heatcool-mode) |
| **Heater Only Mode** | ![heating](/docs/images/fire-custom.png) | [docs](#heater-only-mode) |
| **Cooler Only Mode** | ![cool](/docs/images/snowflake-custom.png) | [docs](#cooler-only-mode) |
| **Two Stage (AUX) Heating Mode** | ![heating](/docs/images/fire-custom.png) ![heating](/docs/images/radiator-custom.png) | [docs](#two-stage-aux-heating) |
| **Fan Only Mode** | ![fan](/docs/images/fan-custom.png) | [docs](#fan-only-mode) |
| **Fan With Cooler Mode** | ![fan](/docs/images/fan-custom.png)  ![cool](/docs/images/snowflake-custom.png) | [docs](#fan-with-cooler-mode) |
| **Fan Speed Control** | ![fan](/docs/images/fan-custom.png) | [docs](#fan-speed-control) |
| **Dry Mode (Humidity Control)** | ![humidity](docs/images/water-percent-custom.png) | [docs](#dry-mode) |
| **Heat Pump Mode** | ![heat/cool](docs/images/sun-snowflake-custom.png) | [docs](#heat-pump-one-switch-heatcool-mode) |
| **Floor Temperature Control** | ![heating-coil](docs/images/heating-coil-custom.png) ![snowflake-thermometer](docs/images/snowflake-thermometer-custom.png)  ![thermometer-alert](docs/images/thermometer-alert-custom.png) | [docs](#floor-heating-temperature-control) |
| **Window/Door Sensor Integration (Openings)** | ![window-open](docs/images/window-open-custom.png)  ![window-open](docs/images/door-open-custom.png) ![chevron-right](docs/images/chevron-right-custom.png) ![timer-cog](docs/images/timer-cog-outline-custom.png)  ![chevron-right](docs/images/chevron-right-custom.png) ![hvac-off](docs/images/hvac-off-custom.png)| [docs](#openings) |
| **Preset Modes Support** |  | [docs](#presets) |
| **Auto Mode (Priority Engine)** | | [docs](#auto-mode) |
| **HVAC Action Reason Tracking** | | [docs](#hvac-action-reason) |

## Examples

Looking for ready-to-use configurations? Check out our **[examples directory](examples/)** with:

- **[Basic Configurations](examples/basic_configurations/)** - Simple setups for heater-only, cooler-only, heat pumps, and dual-mode systems
- **[Advanced Features](examples/advanced_features/)** - Floor heating limits, two-stage heating, opening detection, and presets
- **[Integration Patterns](examples/integrations/)** - Smart scheduling and automation examples
- **[Single-Mode Thermostat Wrapper](examples/single_mode_wrapper/)** - Create Nest-like "Keep Between" functionality on single-mode thermostats

Each example includes complete YAML configurations with detailed explanations, troubleshooting tips, and best practices.

### Template Climate (Home Assistant 2026.10+)

Home Assistant 2026.10 adds a [template climate](https://www.home-assistant.io/integrations/template/#climate) entity. It complements this integration rather than replacing it:

- **Template climate** maps templates and actions onto a `climate` entity. It has no control loop: it never decides on its own when to heat or cool.
- **Dual Smart Thermostat** is the control loop: tolerances, min cycle duration, openings, floor limits, presets, auto mode, stale-sensor safety.

When to use which:

- **The device already regulates itself** (IR/RF air conditioner driven by scripts, a thermostat with an awkward interface, values spread across several helpers): a template climate is enough on its own. If you also want windows, presets or a separate room sensor, add Dual Smart Thermostat and give it the climate entity as a device (no dummy switches needed).
- **The device is a plain switch/valve/relay** that needs to be cycled from a temperature sensor: use Dual Smart Thermostat.
- **Both**: any `climate` entity, a template climate included, can be a `heater`, `cooler`, `fan` or `dryer` of Dual Smart Thermostat (see [Climate entities as devices](#climate-entities-as-devices)). Use the template climate to describe the device (scripts, helpers), and Dual Smart Thermostat on top for tolerances, min cycle, openings, presets and mixing it with other devices (for example an IR AC as `cooler` and a smart-plug `heater`). You no longer need dummy template switches around a device that has its own climate entity. Template [switches](https://www.home-assistant.io/integrations/switch.template/) and [fans](#upgrading-switch-based-fans) remain the way to adapt odd switch-like hardware.

The [Single-Mode Thermostat Wrapper](examples/single_mode_wrapper/) example covers one case where a template climate is an alternative.

## Climate entities as devices

Any of `heater`, `cooler`, `fan`, `dryer` (and the `heater` of a [heat pump](#heat-pump-one-switch-heatcool-mode)) may be a `climate.*` entity instead of a switch. The role is detected from the entity domain, so you can mix freely: an infrared AC as `cooler` with a smart plug as `heater`. Dual Smart Thermostat then sets the climate's HVAC mode and target temperature instead of switching it on and off. See [examples/basic_configurations/climate_entity_roles.yaml](examples/basic_configurations/climate_entity_roles.yaml).

| Role | Climate mode used | Target temperature pushed |
|---|---|---|
| `heater` | `heat` | yes |
| `cooler` | `cool` | yes |
| `fan` | `fan_only` | no |
| `dryer` | `dry` | no |
| heat pump | `heat` or `cool`, following `heat_pump_cooling` | yes |

### Control style

`control_style` applies to all climate devices of the thermostat:

| Value | Who decides |
|---|---|
| `on_off` (default) | The thermostat decides when to run the device, with tolerances and `min_cycle_duration`: it sets the climate to the role's mode and target, and turns it off with `climate.turn_off`. |
| `setpoint` | The device stays on and regulates itself. The thermostat mirrors target, mode, presets and openings to it and adds no cycling of its own. Only a climate heater or cooler can be `setpoint`; a fan or dryer climate is always `on_off` (`setpoint` with only a fan or dryer climate is rejected). |

`setpoint` is not supported for a climate heat pump, nor with one climate entity as both heater and cooler while heat/cool mode is enabled; both are rejected with a clear error.

### Following the device

`follow_device_changes` (default `true`, needs a climate device) makes a change on the device itself the thermostat's new setting. It is shown in the "Climate Entity Control" step. With `false` the thermostat stays authoritative and re-asserts its setting on its next control run.

### Setpoint offsets

`heater_setpoint_offset` and `cooler_setpoint_offset` (per role, signed, default `0`) are added to the target temperature sent to that role's device, which is then limited to the device's own range and step. Use them when the device's own sensor reads differently from your room sensor, or a negative cooler offset to keep an AC cooling. An offset is only valid when its own role is a climate entity (a heat pump uses the heater offset while heating and the cooler offset while cooling). Fan and dryer push no temperature, so they have none. An offset is a temperature difference: in a Fahrenheit setup enter it in °F.

### Behaviour notes

- **A thermostat cannot be its own device.** Its own entity is hidden from the device pickers in the UI and rejected in YAML.
- **Off means off, once.** When the thermostat is set to Off it turns every climate device off, whatever mode the device was in (also one set from the device's own remote). While it stays Off it leaves the climate alone, keep-alive included, so you can still switch the AC on with its own remote. A switch or valve device gets one turn_off per keep-alive tick while Off.
- **Keep-alive.** `keep_alive` re-sends the mode only to a climate entity that reports `assumed_state`. It works together with `min_cycle_duration`: it never switches the device inside the minimum cycle. An infrared AC whose integration reports its own last command as its state (such as the Xiaomi IR mate) is not re-sent, because it would beep every interval; keep-alive therefore does not resync it after a press on its physical remote.
- **Changes made on the device.** By default the thermostat follows changes made on the device itself (remote, vendor app, an automation): the new mode, target, fan speed or off becomes the thermostat's setting at once, and nothing is sent back. A mode the thermostat has no role for turns it off and leaves the device alone. Open windows, floor limits, a stale sensor and the minimum cycle still take precedence. After a Home Assistant restart or a reconnect the thermostat re-asserts its own setting (a remote change made while Home Assistant was down is overridden once). Turn `follow_device_changes` off to keep the thermostat in charge: it then puts the device back on its next control run. While the thermostat is Off nothing is sent to the device (keep-alive included), so the remote works freely. Devices that report an assumed state (infrared) are not followed.
- **Fan reset after our command.** Some devices fall back to their power-on fan setting when they receive a command. If the device reports a fan reset within 5 s of the thermostat's own command, it is treated as the device dropping the command, not as your choice: the thermostat sends its fan setting once more and does not adopt the reset. A fan change after that window is followed as usual.
- **Temperature source.** `target_sensor` is optional when a device is a climate entity: its own `current_temperature` is then used (also for the stale sensor protection).
- **Fan speed.** A climate device's own fan modes become the thermostat's fan mode (see [Fan Speed Control](#fan-speed-control)).
- **One climate in several roles.** One climate entity can be heater, cooler, fan and dryer at once; it runs one mode at a time. `fan_on_with_ac` and `fan_on_with_heater` are ignored for a fan on the same climate (its own cool mode already runs its fan).
- **Safety.** `min_cycle_duration` is respected in `on_off` style, also when you change the target (a climate's compressor is protected: if a target change would start or stop the device, that start or stop waits until the minimum cycle has passed; turning the thermostat Off, openings and floor limits act at once), an unavailable device is not commanded, and openings and floor limits work as with switches.
- **Limits.** Humidity is not read from the climate entity (a dryer still needs `humidity_sensor`), the climate's own `hvac_action` is not mirrored, and `secondary_heater` stays switch-only.

In the UI, a "Climate Entity Control" step appears when a device is a climate entity (in the configuration, reconfigure and options flows).

## Heat/Cool Mode

If both [`heater`](#heater) and [`cooler`](#cooler) entities configured. The thermostat can control heating and cooling and you are able to set min/max low and min/max high temperatures.
In this mode you can turn the thermostat to heat only, cooler only and back to heat/cool mode.

## Heat/Cool With Fan Mode

If the [`fan`](#fan) entity is set the thermostat can control the fan mode of the AC. The fan will turn on when the temperature is above the target temperature and the fan_hot_tolerance is not reached. If the temperature is above the target temperature and the fan_hot_tolerance is reached the AC will turn on.

[all features ⤴️](#features)

## Heater Only Mode

If only the [`heater`](#heater) entity is set the thermostat works only in heater mode.

[all features ⤴️](#features)

## Two Stage (AUX) Heating

Two stage or AUX heating can be enabled by adding the [required configuration](#two-stage-heating-example) entities: [`secondary_heater`](#secondary_heater), [`secondary heater_timeout`](#secondary_heater_timeout). If these are set the feature will enable automatically.
Optionally you can set [`secondary_heater_dual_mode`](#secondary_heater_dual_mode) to choose what happens to the primary heater when the secondary heater starts, and [`secondary_heater_reset`](#secondary_heater_reset) to choose how long the thermostat remembers that the secondary heater was needed.

### How Two Stage Heating Works?

Each heating cycle starts with the primary [`heater`](#heater). If the timeout ends and the primary heater was on for the whole time without reaching the target, the secondary heater starts. What happens next depends on [`secondary_heater_dual_mode`](#secondary_heater_dual_mode):

| `secondary_heater_dual_mode` | When the timeout ends | Later heating cycles (with `secondary_heater_reset: day`) |
|---|---|---|
| `false` (default) | The primary heater turns **off** and the secondary heater takes over. The primary stays off until the target is reached. | Only the secondary heater runs. |
| `true` | The primary heater **stays on** and the secondary heater is added. Both turn off together at the target. | Both heaters start together. |

With [`secondary_heater_reset`](#secondary_heater_reset) `day` (default) the primary heater gets the first try again on the following day. With `cycle`, reaching the target is enough: the next heating cycle starts on the primary heater again, and the secondary heater only joins after the timeout.

### Two Stage Heating Example

```yaml
secondary_heater: switch.study_secondary_heater   # <-- required
secondary_heater_timeout: 00:00:30                 # <-- required
secondary_heater_dual_mode: true                 # <-- optional
```

## Fan Only Mode

If the [`fan_mode`](#fan_mode) entity is set to true the thermostat works only in fan mode. The heater entity will be treated as a fan only device.

### Fan Only Mode Example

```yaml
heater: switch.study_heater
fan_mode: true
```

## Fan With Cooler Mode

If the [`ac_mode`](#ac_mode) is set to true and the [`fan`](#fan) entity is also set, the heater entity will be treated as a cooler (AC) device with an additional fan device. This will allow not only the use of a separate physical fan device but also turning on the fan mode of an AC using advanced switches.
With this setup, you can use your AC's fan mode more easily.

### Fan With Cooler Mode Example

```yaml
heater: switch.study_heater
ac_mode: true
fan: switch.study_fan
```
#### Fan Hot Tolerance

If you also set the [`fan_hot_tolerance`](#fan_hot_tolerance) the fan will turn on when the temperature is above the target temperature and the fan_hot_tolerance is not reached. If the temperature is above the target temperature and the fan_hot_tolerance is reached the AC will turn on.

##### Cooler With Auto Fan Mode Example

```yaml
heater: switch.study_heater
ac_mode: true
fan: switch.study_fan
fan_hot_tolerance: 0.5
```

#### Outside Temperature And Fan Hot Tolerance

If you set the [`fan_hot_tolerance`](#fan_hot_tolerance), [`outside_sensor`](#outside_sensor)  and the [`fan_air_outside`](#fan_air_outside) the fan will turn on only if the outside temperature is colder than the inside temperature and the fan_hot_tolerance is not reached. If the outside temperature is colder than the inside temperature and the fan_hot_tolerance is reached the AC will turn on.

## Fan Speed Control

The `dual_smart_thermostat` automatically detects and enables fan speed control when you configure a `fan` entity that supports speed capabilities. This allows you to control your HVAC fan speeds (low, medium, high, auto) directly from the thermostat interface, just like built-in thermostats.

### Automatic Detection

The thermostat automatically detects whether your fan entity supports speed control based on its capabilities:

- **Native fan entities** (`fan` domain) with `preset_mode` or `percentage` attributes → Fan speed control enabled automatically
- **Switch entities** (`switch` domain) → Traditional on/off control (backward compatible)
- **Climate entities** (`climate` domain) with `fan_modes` → the device's own fan modes are used as they are (`quiet`, `strong`, ...). This works for a climate in any role (a cooler-only AC included) unless a separate `fan` entity is configured, which then owns the fan mode and leaves the AC's own fan speed untouched. With two different climate entities, the fan speed goes to the first climate role (`heater` before `cooler`, then `fan`, `dryer`); to use the other one, make it the `fan` role. The selected speed is sent again after every turn on of the climate, because many ACs reset it when their mode changes.

**No configuration changes required** - the thermostat detects capabilities at runtime. In the UI, pick it in the **Fan** field (fan step).

### Fan Speed Control Example

```yaml
climate:
  - platform: dual_smart_thermostat
    name: My Thermostat
    heater: switch.study_heater
    fan: fan.hvac_fan  # Native fan entity - speeds automatically detected
    target_sensor: sensor.study_temperature
```

With this configuration, you'll see fan speed controls in the thermostat UI allowing you to select speeds like "auto", "low", "medium", "high" depending on what your fan entity supports.

### Backward Compatibility

Existing configurations using switch entities continue working unchanged:

```yaml
climate:
  - platform: dual_smart_thermostat
    name: My Thermostat
    heater: switch.study_heater
    fan: switch.fan_relay  # Switch entity - on/off only (no speed control)
    target_sensor: sensor.study_temperature
```

### Integration with Existing Features

Fan speed control works seamlessly with all existing fan-related features:

- **FAN_ONLY Mode**: Fan runs at selected speed in fan-only mode
- **Fan with AC** (`fan_on_with_ac`): Fan runs at selected speed when AC is active
- **Fan with heater** (`fan_on_with_heater`): Fan runs alongside the heater/heat pump in heating/cooling modes (e.g. when the fan is the unit's air handler)
- **Fan Hot Tolerance**: Fan activates at selected speed when temperature tolerance is exceeded
- **Heat Pump Mode**: Fan speed applies to both heating and cooling operations

Your fan speed selection persists across heating/cooling cycles and restarts.

### Upgrading Switch-Based Fans

If you currently use a `switch` entity for your fan but want speed control, you can create a template fan entity that wraps your switch. Here are several examples:

#### Template Fan with Input Select (Preset Modes)

This example uses an input_select helper to provide speed presets:

```yaml
# Helper for fan speed selection
input_select:
  hvac_fan_speed:
    name: HVAC Fan Speed
    options:
      - "auto"
      - "low"
      - "medium"
      - "high"
    initial: "auto"

# Template fan wrapping switch + speed control
fan:
  - platform: template
    fans:
      hvac_fan:
        friendly_name: "HVAC Fan"
        value_template: "{{ is_state('switch.fan_relay', 'on') }}"
        preset_mode_template: "{{ states('input_select.hvac_fan_speed') }}"
        preset_modes:
          - "auto"
          - "low"
          - "medium"
          - "high"
        turn_on:
          service: switch.turn_on
          target:
            entity_id: switch.fan_relay
        turn_off:
          service: switch.turn_off
          target:
            entity_id: switch.fan_relay
        set_preset_mode:
          service: input_select.select_option
          target:
            entity_id: input_select.hvac_fan_speed
          data:
            option: "{{ preset_mode }}"

# Use in thermostat
climate:
  - platform: dual_smart_thermostat
    name: My Thermostat
    heater: switch.study_heater
    fan: fan.hvac_fan  # Uses template fan with speed control
    target_sensor: sensor.study_temperature
```

#### Template Fan with Percentage Control

This example uses an input_number helper for percentage-based speed control:

```yaml
# Helper for fan percentage
input_number:
  hvac_fan_speed:
    name: HVAC Fan Speed
    min: 0
    max: 100
    step: 1
    unit_of_measurement: "%"

# Template fan with percentage support
fan:
  - platform: template
    fans:
      hvac_fan:
        friendly_name: "HVAC Fan"
        value_template: "{{ is_state('switch.fan_relay', 'on') }}"
        percentage_template: "{{ states('input_number.hvac_fan_speed') | int }}"
        turn_on:
          service: switch.turn_on
          target:
            entity_id: switch.fan_relay
        turn_off:
          service: switch.turn_off
          target:
            entity_id: switch.fan_relay
        set_percentage:
          - service: input_number.set_value
            target:
              entity_id: input_number.hvac_fan_speed
            data:
              value: "{{ percentage }}"

# Use in thermostat
climate:
  - platform: dual_smart_thermostat
    name: My Thermostat
    heater: switch.study_heater
    fan: fan.hvac_fan  # Percentage-based speed control
    target_sensor: sensor.study_temperature
```

#### Template Fan for IR/RF Controlled Fans

For fans controlled via Broadlink, IR blaster, or RF remote:

```yaml
# Helpers to track state
input_boolean:
  fan_state:
    name: Fan State

input_select:
  hvac_fan_speed:
    name: HVAC Fan Speed
    options:
      - "low"
      - "medium"
      - "high"
    initial: "low"

# Template fan for IR/RF control
fan:
  - platform: template
    fans:
      hvac_fan:
        friendly_name: "HVAC Fan"
        value_template: "{{ is_state('input_boolean.fan_state', 'on') }}"
        preset_mode_template: "{{ states('input_select.hvac_fan_speed') }}"
        preset_modes:
          - "low"
          - "medium"
          - "high"
        turn_on:
          - service: input_boolean.turn_on
            target:
              entity_id: input_boolean.fan_state
          - service: remote.send_command
            target:
              entity_id: remote.living_room
            data:
              command: "fan_on"
        turn_off:
          - service: input_boolean.turn_off
            target:
              entity_id: input_boolean.fan_state
          - service: remote.send_command
            target:
              entity_id: remote.living_room
            data:
              command: "fan_off"
        set_preset_mode:
          - service: input_select.select_option
            target:
              entity_id: input_select.hvac_fan_speed
            data:
              option: "{{ preset_mode }}"
          - service: remote.send_command
            target:
              entity_id: remote.living_room
            data:
              command: "fan_{{ preset_mode }}"

# Use in thermostat
climate:
  - platform: dual_smart_thermostat
    name: My Thermostat
    heater: switch.study_heater
    fan: fan.hvac_fan  # IR/RF controlled with speed support
    target_sensor: sensor.study_temperature
```

**Benefits of Template Fans:**
- Use existing switch hardware without buying new devices
- Add speed control functionality to any fan
- Automatic detection by the thermostat
- Full UI integration with speed controls
- Works with IR/RF remotes, relays, or any controllable device

**Reference:** [Home Assistant Template Fan Documentation](https://www.home-assistant.io/integrations/fan.template/)

[all features ⤴️](#features)

## AC With Fan Switch Support

Some AC systems have independent fan controls to cycle the house air for filtering or humidity control, without using the heating or cooling elements. Central AC systems require the thermostat to turn on both the AC wire ("Y" wire) and the air-handler/fan wire ("G" wire) to activate the AC

This feature lets you do just that.

To use this feature, you need to set the [`heater`](#heater) entity, the [`ac_mode`](#ac_mode), and the [`fan)`](#fan) entity and the [`fan_on_with_ac`](#fan_on_with_ac) to `true`.


### example
```yaml
heater: switch.study_heater
ac_mode: true
fan: switch.study_fan
fan_on_with_ac: true
```

## Cooler Only Mode

If only the [`cooler`](#cooler) entity is set, the thermostat works only in cooling mode.

[all features ⤴️](#features)

## Dry mode

If the [`dryer`](#dryer) entity is set, the thermostat can switch to dry mode. The dryer will turn on when the humidity is above the target humidity and the [`moist_tolerance`](#moist_tolerance) is not reached. If the humidity is above the target humidity and the [`moist_tolerance`](#moist_tolerance) is reached, the dryer will stop.


### Dry Mode Example with cooler

```yaml
heater: switch.study_heater
target_sensor: sensor.study_temperature
ac_mode: true
dryer: switch.study_dryer
humidity_sensor: sensor.study_humidity
moist_tolerance: 5
dry_tolerance: 5
```

### Dryer example in dual mode

```yaml
heater: switch.study_heater
cooler: switch.study_cooler
target_sensor: sensor.study_temperature
dryer: switch.study_dryer
humidity_sensor: sensor.study_humidity
moist_tolerance: 5
dry_tolerance: 5
```

### Heat Pump (one switch heat/cool) mode

This setup allows you to use a single switch for both heating and cooling. To enable this mode, you define only a single switch for the heater and set your heat pump's current state (heating or cooling) as for the [`heat_pump_cooling`](#heat_pump_cooling) attribute. This must be an entity ID of a sensor with a state of `on` or `off`.

The entity can be a Boolean input for manual control or an entity provided by the heat pump.

```yaml
heater: switch.study_heat_pump
target_sensor: sensor.study_temperature
heat_pump_cooling: sensor.study_heat_pump_state
```

#### Heat Pump HVAC Modes

##### Heat-Cool Mode

```yaml
heater: switch.study_heat_pump
target_sensor: sensor.study_temperature
heat_pump_cooling: sensor.study_heat_pump_state
heat_cool_mode: true
```

**heating** _(heat_pump_cooling: false)_:
- heat/cool
- heat
- off

**cooling** _(heat_pump_cooling: true)_:
- heat/cool
- cool
- off

##### Single mode

```yaml
heater: switch.study_heat_pump
target_sensor: sensor.study_temperature
heat_pump_cooling: sensor.study_heat_pump_state
heat_cool_mode: false # <-- or not set
```

**heating** _(heat_pump_cooling: false)_:
- heat
- off

**cooling** _(heat_pump_cooling: true)_:
- cool
- off


## Openings

The `dual_smart_thermostat` can turn off heating or cooling when a window or door is opened and turn it back on when the door or window is closed, saving energy.
The `openings` configuration variable accepts a list of opening entities and opening objects.

### Opening entities and objects

An opening entity is a sensor that can be in two states: `on` or `off`. If the state is `on`, the opening is considered open; if the state is `off`, the opening is considered closed.
The opening object can contain a `timeout` and a `closing_timeout` property that defines the time for which the opening is still considered closed or open, even if the state is `on` or `off`. This is useful if you want to ignore windows that are only open or closed for a short time.

### Openings Scope

The `openings_scope` configuration variable defines the scope of the openings. If set to `all` or not defined, any open openings will turn off the current HVAC device, and it will be in the idle state. If set, only devices that are operating in the defined HVAC modes will be turned off. For example, if set to `heat`, only the heater will be turned off if any of the openings are open.

### Openings Scope Configuration

```yaml
openings_scope: [heat, cool, heat_cool, fan_only, dry]
```

```yaml
openings_scope:
  - heat
  - cool
```

## Openings Configuration

```yaml
# Example configuration.yaml entry
climate:
  - platform: dual_smart_thermostat
    name: Study
    heater: switch.study_heater
    cooler: switch.study_cooler
    openings:
      - binary_sensor.window1
      - entity_id: binary_sensor.window2
        timeout: 00:00:30
      - entity_id: binary_sensor.window3
        timeout: 00:00:30
        closing_timeout: 00:00:15
    openings_scope: [heat, cool]
    target_sensor: sensor.study_temperature
```

[all features ⤴️](#features)

## Floor heating temperature control

The `dual_smart_thermostat` can control the floor heating temperature. The thermostat can turn off if the floor heating reaches the maximum allowed temperature you define in order to protect the floor from overheating and damage.
These limits also can be set in presets.

### Maximum floor temperature

The `dual_smart_thermostat` can turn off if the floor heating reaches the maximum allowed temperature you define in order to protect the floor from overheating and damage.
There is a default value of 28 degrees Celsius as per industry recommendations.
To enable this protection you need to set two variables:

```yaml
floor_sensor: sensor.floor_temp
max_floor_temp: 28
```

#### Set in presets

You can also set the `max_floor_temp` in the presets configuration. This will allow you to set different maximum floor temperatures for different presets.

```yaml
floor_sensor: sensor.floor_temp
max_floor_temp: 28
preset_name:
  max_floor_temp: 25
```

### Minimum floor temperature

The `dual_smart_thermostat` can turn on if the floor temperature reaches the minimum required temperature you define in order to protect the floor from freezing or to keep it on a comfortable temperature.

```yaml
floor_sensor: sensor.floor_temp
min_floor_temp: 5
```

#### Set in presets

You can also set the `min_floor_temp` in the presets configuration. This will allow you to set different minimum floor temperatures for different presets.

```yaml
floor_sensor: sensor.floor_temp
min_floor_temp: 5
preset_name:
  min_floor_temp: 8
```

### Comfort floor temperature

Keeps the floor warm even when the room has already reached its target: while the floor is below `comfort_floor_temp` the heater keeps running, as long as the room stays within `comfort_floor_max_air_overshoot` (default `1.0`) of its target. Once the room hits that limit, heating for the floor resumes only after the room has dropped below it by the cold tolerance, so the heater doesn't cycle at the limit. `comfort_floor_temp` must be below `max_floor_temp`. `max_floor_temp` and open windows always win. When comfort floor is why the heater runs, `hvac_action_reason` is `comfort_floor`. Applies in `heat` mode only, to heater and heater + secondary heater setups (comfort floor uses the first stage only, never the secondary heater) and a climate entity as the heater with `control_style: on_off`. It is ignored in `heat_cool` mode and for heat pumps. With `control_style: setpoint` the climate device regulates the room to the pushed target itself, so comfort floor does not apply there (floor limits and `floor_tolerance` still do).

```yaml
floor_sensor: sensor.floor_temp
comfort_floor_temp: 24
comfort_floor_max_air_overshoot: 1.0
```

### Floor tolerance

`floor_tolerance` adds hysteresis to every floor threshold (`min_floor_temp`, `max_floor_temp`, `comfort_floor_temp`): a limit engages at its threshold and only releases once the floor has moved `floor_tolerance` back past it, so the heater doesn't cycle on and off at the threshold. Default `0` keeps the previous behaviour.

```yaml
floor_sensor: sensor.floor_temp
max_floor_temp: 28
floor_tolerance: 0.5  # off at 28, back on below 27.5
```

### Floor Temperature Control Configuration

```yaml
# Example configuration.yaml entry
climate:
  - platform: dual_smart_thermostat
    name: Study
    unique_id: study
    heater: switch.study_heater
    cooler: switch.study_cooler
    target_sensor: sensor.study_temperature
    floor_sensor: sensor.floor_temp
    max_floor_temp: 28
    min_floor_temp: 5
```

[all features ⤴️](#features)

## Presets

Currently supported presets are:

- none
- [home](#home)
- [away](#away)
- [eco](#eco)
- [sleep](#sleep)
- [comfort](#comfort)
- [anti freeze](#anti_freeze)
- [activity](#activity)
- [boost](#boost)

To set presets you need to add entries for them in the configuration file like this:

You have 6 options here:

1. Set the `temperature` for heat, cool or fan-only mode
2. Set the `target_temp_low` and `target_temp_high` for heat_cool mode. If `temperature` is not set but `target_temp_low` and `target_temp_high` are set, the `temperature` will be picked based on hvac mode. For heat mode it will be `target_temp_low` and for cool, fan_only mode it will be `target_temp_high`
3. Set the `humidity` for dry mode
4. Set `min_floor_temp` for floor heating temperature control
5. Set `max_floor_temp` for floor heating temperature control
6. Set all above

### Presets Configuration

```yaml
preset_name:
  temperature: 13
  humidity: 50 # <-- only if dry mode configured
  target_temp_low: 12
  target_temp_high: 14
  min_floor_temp: 5
  max_floor_temp: 28
```

## Auto Mode

When the thermostat is configured with at least two distinct climate capabilities (any of heating, cooling, drying, fan), the integration exposes `auto` as one of its HVAC modes. In Auto Mode the integration picks between HEAT, COOL, DRY, and FAN_ONLY automatically based on the current environment, configured tolerances, and a fixed priority table:

1. **Safety** — floor-temperature limit and window/door openings preempt all other decisions.
2. **Urgent** (2× tolerance) — temperature or humidity beyond 2× the configured tolerance switches the mode immediately, even if a different mode is currently active.
3. **Normal** (1× tolerance) — temperature or humidity beyond the configured tolerance picks the matching mode.
4. **Comfort** — when the room is mildly above target and a fan is configured, run the fan instead of cooling.
5. **Idle** — when all targets are met, stop actuators.

The thermostat continues to report `auto` as its `hvac_mode`; the underlying actuator (heater / cooler / dryer / fan) reflects the chosen sub-mode in `hvac_action`. Mode-flap prevention keeps the chosen sub-mode running until its goal is reached or a higher-priority concern arises.

The active priority is exposed via the `hvac_action_reason` sensor as `auto_priority_temperature`, `auto_priority_humidity`, or `auto_priority_comfort`. See [HVAC Action Reason Auto values](#hvac-action-reason-auto-values).

Auto Mode requires a temperature sensor; the humidity-priority paths additionally require a humidity sensor. Phase 1.3 will add outside-temperature bias; Phase 1.4 will add apparent-temperature support; Phase 2 will add a PID controller option.

## HVAC Action Reason

The `dual_smart_thermostat` tracks **why** the current HVAC action is happening and exposes it in two places:

- **Sensor entity (preferred):** `sensor.<climate_name>_hvac_action_reason` — a diagnostic enum sensor created automatically alongside each climate entity. Use this for automations, templates, and dashboards going forward.
- **State attribute (deprecated):** `hvac_action_reason` on the climate entity. Still populated for backward compatibility; slated for removal in a future major release. Please migrate templates and automations to the sensor entity above.

Both surfaces carry the same raw enum value at all times.

### HVAC Action Reason values

The reason is grouped into three categories:

- [Internal values](#hvac-action-reason-internal-values) — set by the component itself.
- [External values](#hvac-action-reason-external-values) — set by automations or scripts via the `set_hvac_action_reason` service.
- [Auto values](#hvac-action-reason-auto-values) — reserved for Auto Mode (Phase 1 of the Auto Mode roadmap, issue #563). Declared in the sensor's options list but not yet emitted by any controller.

#### HVAC Action Reason Internal values

| Value | Description |
|-------|-------------|
| `none` | No action reason |
| `target_temp_not_reached` | The target temperature has not been reached |
| `target_temp_not_reached_with_fan` | The target temperature has not been reached trying it with a fan |
| `target_temp_reached` | The target temperature has been reached |
| `target_humidity_reached` | The target humidity has been reached |
| `target_humidity_not_reached` | The target humidity has not been reached |
| `misconfiguration` | The thermostat is misconfigured |
| `opening` | The thermostat is idle because an opening is open |
| `limit` | The thermostat is idle because the floor temperature is at the limit |
| `overheat` | The thermostat is idle because the floor temperature is too high |
| `comfort_floor` | The room target is reached but the thermostat keeps heating because the floor is below `comfort_floor_temp` |
| `temperature_sensor_stalled` | The thermostat is idle because the temperature sensor is `unavailable` or `unknown`, or has not provided data for the defined time, which could indicate a malfunctioning sensor |
| `humidity_sensor_sstalled` | The thermostat is idle because the temperature sensor is not provided data for the defined time that could indicate a malfunctioning sensor |

#### HVAC Action Reason External values

| Value | Description |
|-------|-------------|
| `none` | No action reason |
| `presence`| the last HVAc action was triggered by presence |
| `schedule` | the last HVAc action was triggered by schedule |
| `emergency` | the last HVAc action was triggered by emergency |
| `malfunction` | the last HVAc action was triggered by malfunction |

#### HVAC Action Reason Auto values

> **Reserved.** These values are declared so the sensor's `options` list is stable across Auto Mode development phases. They are **not yet emitted** by any controller. Phase 1 (see issue #563) will wire the priority engine to emit them.

| Value | Description |
|-------|-------------|
| `auto_priority_humidity` | Auto Mode prioritised humidity control (→ DRY) |
| `auto_priority_temperature` | Auto Mode prioritised temperature control (→ HEAT / COOL) |
| `auto_priority_comfort` | Auto Mode chose fan for comfort (→ FAN_ONLY) |

[all features ⤴️](#features)

## Services

### Set HVAC Action Reason

`dial_smart_thermostat.set_hvac_action_reason` is exposed for automations to set the `hvac_action_reason` attribute. The service accepts the following parameters:

| Parameter | Description | Type | Required |
|-----------|-------------|------|----------|
| entity_id | The entity id of the thermostat | string | yes |
| hvac_action_reason | The reason for the current action of the thermostat | [HVACActionReasonExternal](#hvac-action-reason-external-values) | yes |

> The service updates both the deprecated `hvac_action_reason` state attribute and the new `sensor.<climate_name>_hvac_action_reason` entity. Automations reading either surface continue to work.

## Configuration variables

### name

  _(required) (string)_ Name of thermostat

  _default: Dual Smart_

### unique_id

  _(optional) (string)_ the unique id for the thermostat. It allows you to customize it in the UI and to assign the component to an area.

  _default: none

### heater

  _(required) (string)_ "`entity_id` for heater switch, must be a toggle device or a `climate` entity (see [Climate entities as devices](#climate-entities-as-devices)). Becomes air conditioning switch when `ac_mode` is set to `true`"

### secondary_heater

  _(optional, **required for two stage heating**) (string)_ "`entity_id` for secondary heater switch, must be a toggle device.

### secondary_heater_timeout

  _(optional, **required for two stage heating**) (time, integer)_  Set a minimum amount of time that the switch specified in the _heater_ option must be in its ON state before secondary heater devices needs to be turned on.

### secondary_heater_dual_mode

  _(optional, (bool)_  What happens to the primary heater when the secondary heater starts. `false` (default): the primary heater turns off and the secondary heater takes over for the rest of the day. `true`: the primary heater stays on and runs together with the secondary heater. Shown in the UI as "Keep primary heater on when secondary starts". See [How Two Stage Heating Works?](#how-two-stage-heating-works).

### secondary_heater_reset

  _(optional, (string)_  How long the thermostat remembers that the secondary heater was needed. `day` (default): once the secondary heater has run, later heating cycles the same day start on the secondary straight away. `cycle`: reaching the target clears that, so every cycle starts on the primary heater and the secondary only joins after [`secondary_heater_timeout`](#secondary_heater_timeout). Useful when the primary is a heat pump and the secondary only helps when the primary falls behind. See [How Two Stage Heating Works?](#how-two-stage-heating-works).

### cooler

  _(optional) (string)_ "`entity_id` for cooler switch, must be a toggle device or a `climate` entity (see [Climate entities as devices](#climate-entities-as-devices))."

### fan_mode

  _(optional) (bool)_ If set to `true` the heater entity will be treated as a fan only device.

### fan

  _(optional) (string)_ "`entity_id` for the fan: a toggle device, a `fan` entity (speeds enable [Fan Speed Control](#fan-speed-control)) or a `climate` entity (see [Climate entities as devices](#climate-entities-as-devices)). A climate fan runs in its `fan_only` mode."

### fan_hot_tolerance

  _(optional) (float)_ Temperature range above `hot_tolerance` where the fan is used instead of the AC. This creates an intermediate zone where the fan attempts to cool before engaging the AC.

  **Example:** With target temperature 25°C, `hot_tolerance` 1°C, and `fan_hot_tolerance` 0.5°C:
  - At 26°C (target + hot_tolerance): Fan turns on
  - At 26.5°C (target + hot_tolerance + fan_hot_tolerance): AC turns on (fan turns off)

  This feature helps save energy by using the fan for minor temperature increases before engaging the more power-intensive AC.

  _default: 0.5_

  _requires: `fan`_

### fan_hot_tolerance_toggle

  _(optional) (string)_ `entity_id` for an `input_boolean` or `binary_sensor` that dynamically enables/disables the `fan_hot_tolerance` feature.

  - When the toggle entity is `on` (or not configured): The fan_hot_tolerance feature is active
  - When the toggle entity is `off`: The AC is used immediately when `hot_tolerance` is exceeded (bypasses fan zone)

  Useful for automations that disable fan-first behavior during extreme heat, high humidity, or other conditions where immediate AC is preferred.

  _default: Feature enabled (behaves as if toggle is `on`)_

  _requires: `fan`_

### fan_on_with_ac

  _(optional) (boolean)_ If set to `true` the fan will be turned on together with the AC. This is useful for central AC systems that require the fan to be turned on together with the AC.

  _requires: `fan`_

### fan_on_with_heater

  _(optional) (boolean)_ If set to `true` the fan runs together with the heater or heat pump while in a heating/cooling mode, instead of being turned off. This is useful when the fan is the unit's air handler (e.g. a heat pump configured via `heat_pump_cooling` plus a separate `fan` entity). Defaults to `false` (the fan only runs in fan mode).

  _requires: `fan`_

### fan_air_outside

  _(optional) (boolean)_ "If set to `true` the fan will be turned on only if the outside temperature is colder than the inside temperature and the `fan_hot_tolerance` is not reached. If the outside temperature is colder than the inside temperature and the `fan_hot_tolerance` is reached the AC will turn on."

  _requires: `fan` , `sensor_outside`_


### control_style

  _(optional) (string)_ `on_off` (default) or `setpoint`; how climate devices are controlled. `on_off`: the thermostat decides when to run the device. `setpoint`: the device regulates itself and the thermostat mirrors target, mode, presets and openings.

  _default: `on_off`_

  _requires: at least one device that is a `climate` entity. `setpoint` is only for a climate heater or cooler (a fan or dryer climate is always `on_off`), and not for a climate heat pump or one climate as both heater and cooler with heat/cool mode on._ See [Climate entities as devices](#climate-entities-as-devices).

### follow_device_changes

  _(optional) (boolean)_ adopt changes made on a `climate` device (remote, app, automation) as the thermostat's own setting. _default: true_. With `false` the thermostat stays in charge and puts the device back on its next control run.

  _requires: at least one device that is a `climate` entity._ See [Climate entities as devices](#climate-entities-as-devices).

### heater_setpoint_offset

  _(optional) (float, signed)_ added to the target temperature sent to the heater device, then limited to the device's own range and step. Use it when the device's own sensor reads differently from your room sensor. _default: 0_

  _requires: `heater` is a `climate` entity (a heat pump uses it while heating)._ See [Climate entities as devices](#climate-entities-as-devices).

### cooler_setpoint_offset

  _(optional) (float, signed)_ added to the target temperature sent to the cooler device, then limited to the device's own range and step. A negative value keeps an AC cooling. _default: 0_

  _requires: `cooler` is a `climate` entity (a heat pump uses it while cooling)._ See [Climate entities as devices](#climate-entities-as-devices).

### dryer

  _(optional) (string)_ "`entity_id` for dryer switch, must be a toggle device or a `climate` entity (see [Climate entities as devices](#climate-entities-as-devices)). A climate dryer runs in its `dry` mode; `humidity_sensor` is still required."

### moist_tolerance

  _(optional) (float)_ Set a minimum amount of difference between the humidity read by the sensor specified in the _humidity_sensor_ option and the target humidity that must change prior to being switched on. For example, if the target humidity is 50 and the tolerance is 5 the dryer will start when the sensor equals or goes below 45.

  _requires: `dryer`, `humidity_sensor`_

### dry_tolerance

  _(optional) (float)_ Set a minimum amount of difference between the humidity read by the sensor specified in the _humidity_sensor_ option and the target humidity that must change prior to being switched off. For example, if the target humidity is 50 and the tolerance is 5 the dryer will stop when the sensor equals or goes above 55.

  _requires: `dryer`, `humidity_sensor`_

### humidity_sensor

  _(optional) (string)_ "`entity_id` for a humidity sensor, humidity_sensor.state must be humidity."

### target_sensor

  _(required, optional when a device is a `climate` entity) (string)_  "`entity_id` for a temperature sensor, target_sensor.state must be temperature. Without it, a climate device's own `current_temperature` is used."

### sensor_stale_duration

  _(optional) (timedelta)_  Set a delay for the target sensor to be considered not stalled. If the sensor doesn't get updated for the specified time the thermostat will be turned off. A sensor that becomes `unavailable` or `unknown` turns the thermostat off, with or without this option. With `min_cycle_duration` set, this emergency stop waits for the minimum cycle to pass and is skipped if the sensor is back by then.

  _requires: `target_sensor` and/or `huidity_sensor`_

### floor_sensor

  _(optional) (string)_  "`entity_id` for the floor temperature sensor, floor_sensor.state must be temperature."

### outside_sensor

  _(optional) (string)_  "`entity_id` for the outside temperature sensor, oustide_sensor.state must be temperature."

### openings

  _(optional) (list)_  "list of opening `entity_id`'s and/or objects for detecting open windows or doors that will idle the thermostat until any of them are open. Note: if min_floor_temp is set and the floor temperature is below the minimum temperature, the thermostat will not idle even if any of the openings are open."

  `entity_id: <value>` The entity id of the opening bstate sensor (string)</br>

  `timeout: <value>` The time for which the opening is still considered closed even if the state of the sensor is `on` (timedelta)</br>

  `closing_timeout: <value>` The time for which the opening is still considered open even if the state of the sensor is `off` (timedelta)</br>

### openings_scope

  _(optional) (array[string])_  "The scope of the openings. If set to [`all`] or not defined, any open openings will turn off the current hvac device and it will be in the idle state. If set, only devices that operating in the defined HVAC modes will be turned off. For example, if set to `heat` only the heater will be turned off if any of the openings are open."

  _default: `all`_

  options:
    - `all`
    - `heat`
    - `cool`
    - `heat_cool`
    - `fan_only`

### heat_pump_cooling

  _(optional) (string)_  "`entity_id` for the heat pump cooling state sensor, heat_pump_cooling.state must be `on` or `off`."
  enables [heat pump mode](#heat-pump-one-switch-heatcool-mode)

### min_temp

  _(optional) (float)_

  _default: 7_

### max_temp

  _(optional) (float)_

  _default: 35_

### max_floor_temp

  _(optional) (float)_

  _default: 28_

### min_floor_temp

  _(optional) (float)_

### floor_tolerance

  _(optional) (float)_ Hysteresis applied to every floor threshold. Requires `floor_sensor`.

  _default: 0_

### comfort_floor_temp

  _(optional) (float)_ Keep heating while the floor is below this, even after the room target is reached. Must be below `max_floor_temp`. Requires `floor_sensor`.

### comfort_floor_max_air_overshoot

  _(optional) (float)_ How far above its target the room may go while heating for comfort floor; heating resumes once the room is the cold tolerance below that limit. Requires `comfort_floor_temp`.

  _default: 1.0_

### target_temp

  _(optional) (float)_ Set initial target temperature. If this variable is not set, it will retain the target temperature set before restart if available.

### target_temp_low

  _(optional) (float)_ Set initial target low temperature. If this variable is not set, it will retain the target low temperature set before restart if available.

### target_temp_high

  _(optional) (float)_ Set initial target high temperature. If this variable is not set, it will retain the target high temperature set before restart if available.

### ac_mode

  _(optional) (boolean)_ Set the switch specified in the `heater` option to be treated as a cooling device instead of a heating device. This parameter will be ignored if `cooler` entity is defined.

  _default: false_

### heat_cool_mode

  _(optional) (boolean)_ If variable `target_temp_low` and `target_temp_high` are not set, this parameter must be set to _true_ to enable the `heat_cool` mode.

  _default: false_

### min_cycle_duration

  _(optional) (time, integer)_  Set a minimum amount of time that the switch specified in the _heater_  and/or _cooler_ option must be in its current state prior to being switched either off or on. It works together with `keep_alive`: a keep-alive call never switches the device inside this time, it only re-sends the current state.

### cold_tolerance

  _(optional) (float)_ Set a minimum amount of difference between the temperature read by the sensor specified in the _target_sensor_ option and the target temperature that must change prior to being switched on. For example, if the target temperature is 25 and the tolerance is 0.5 the heater will start when the sensor equals or goes below 24.5.

  _default: 0.3_

### hot_tolerance

  _(optional) (float)_ Set a minimum amount of difference between the temperature read by the sensor specified in the _target_sensor_ option and the target temperature that must change prior to being switched off. For example, if the target temperature is 25 and the tolerance is 0.5 the heater will stop when the sensor equals or goes above 25.5.

  _default: 0.3_

### heat_tolerance

  _(optional) (float)_ **[Dual-mode systems only]** Set a mode-specific tolerance for heating operations. Only available for systems that support both heating and cooling (`heater_cooler` or `heat_pump` system types).

  When configured, this tolerance is used instead of `cold_tolerance` when the system is actively heating. This allows you to have different tolerance values for heating vs cooling operations.

  **Example use case:** Tight temperature control during heating (±0.3°C) while allowing looser control during cooling (±2.0°C) for energy savings.

  **Priority:** If set, `heat_tolerance` takes priority over `cold_tolerance` for heating operations.

  **Availability:**
  - ✅ Available: `heater_cooler`, `heat_pump` (dual-mode systems)
  - ❌ Not available: `simple_heater`, `ac_only` (single-mode systems use legacy tolerances)

  _default: Uses `cold_tolerance` if not set_

### cool_tolerance

  _(optional) (float)_ **[Dual-mode systems only]** Set a mode-specific tolerance for cooling operations. Only available for systems that support both heating and cooling (`heater_cooler` or `heat_pump` system types).

  When configured, this tolerance is used instead of `hot_tolerance` when the system is actively cooling. This allows you to have different tolerance values for heating vs cooling operations.

  **Example use case:** Allow wider temperature swings during cooling to reduce energy consumption while maintaining comfort.

  **Priority:** If set, `cool_tolerance` takes priority over `hot_tolerance` for cooling operations.

  **Availability:**
  - ✅ Available: `heater_cooler`, `heat_pump` (dual-mode systems)
  - ❌ Not available: `simple_heater`, `ac_only` (single-mode systems use legacy tolerances)

  _default: Uses `hot_tolerance` if not set_

### keep_alive

  _(optional) (time, integer)_ Set a keep-alive interval. If set, the switch specified in the _heater_ and/or _cooler_ option will be triggered every time the interval elapses. Use with heaters and A/C units that shut off if they don't receive a signal from their remote for a while. Use also with switches that might lose state. The keep-alive call is done with the current valid climate integration state (either on or off). If `min_cycle_duration` is also set, keep-alive only re-sends the current state while the minimum cycle runs; it never switches the device early.

  _default: 300 seconds (5 minutes)_

  **Note:** Some AC units (like certain Hitachi models) beep with each command they receive. If your AC beeps excessively every few minutes, the keep-alive feature may be sending redundant commands. You can disable keep-alive by setting it to `0`:

  ```yaml
  keep_alive: 0  # Disables keep-alive to prevent beeping
  ```

### initial_hvac_mode

  _(optional) (string)_ Set the initial HVAC mode. Valid values are `off`, `heat`, `cool` or `heat_cool`. Value has to be double quoted. If this parameter is not set, it is preferable to set a _keep_alive_ value. This is helpful to align any discrepancies between _dual_smart_thermostat_ _heater_ and _cooler_ state.

  **NOTE! If this is set, the saved state will not be restored after HA restarts.**

### away

  _(optional) (list)_ Set the temperatures used by `preset_mode: away`. If this is not specified, the preset mode feature will not be available.

  Possible values are:

  `temperature: <value>` The preset temperature to use in `heat` or `cool` mode (float)</br>
  `target_temp_low: <value>` The preset low temperature to use in `heat_cool` mode (float)</br>
  `target_temp_high: <value>` The preset high temperature to use in `heat_cool` mode (float)</br>

### eco

  _(optional) (list)_ Set the temperature used by `preset_mode: eco`. If this is not specified, the preset mode feature will not be available.

  Possible values are:

  `temperature: <value>` The preset temperature to use in `heat` or `cool` mode (float)</br>
  `target_temp_low: <value>` The preset low temperature to use in `heat_cool` mode (float)</br>
  `target_temp_high: <value>` The preset high temperature to use in `heat_cool` mode (float)</br>

### home

  _(optional) (list)_ Set the temperature used by `preset_mode: home`. If this is not specified, the preset mode feature will not be available.

  Possible values are:

  `temperature: <value>` The preset temperature to use in `heat` or `cool` mode (float)</br>
  `target_temp_low: <value>` The preset low temperature to use in `heat_cool` mode (float)</br>
  `target_temp_high: <value>` The preset high temperature to use in `heat_cool` mode (float)</br>

### comfort

  _(optional) (list)_ Set the temperature used by `preset_mode: comfort`. If this is not specified, the preset mode feature will not be available.

  Possible values are:

  `temperature: <value>` The preset temperature to use in `heat` or `cool` mode (float)</br>
  `target_temp_low: <value>` The preset low temperature to use in `heat_cool` mode (float)</br>
  `target_temp_high: <value>` The preset high temperature to use in `heat_cool` mode (float)</br>

### sleep

  _(optional) (list)_ Set the temperature used by `preset_mode: sleep`. If this is not specified, the preset mode feature will not be available.

  Possible values are:

  `temperature: <value>` The preset temperature to use in `heat` or `cool` mode (float)</br>
  `target_temp_low: <value>` The preset low temperature to use in `heat_cool` mode (float)</br>
  `target_temp_high: <value>` The preset high temperature to use in `heat_cool` mode (float)</br>

### anti_freeze

  _(optional) (list)_ Set the temperature used by `preset_mode: Anti Freeze`. If this is not specified, the preset mode feature will not be available.

  Possible values are:

  `temperature: <value>` The preset temperature to use in `heat` or `cool` mode (float)</br>
  `target_temp_low: <value>` The preset low temperature to use in `heat_cool` mode (float)</br>
  `target_temp_high: <value>` The preset high temperature to use in `heat_cool` mode (float)</br>

### activity

  _(optional) (list)_ Set the temperature used by `preset_mode: Activity`. If this is not specified, the preset mode feature will not be available.

  Possible values are:

  `temperature: <value>` The preset temperature to use in `heat` or `cool` mode (float)</br>
  `target_temp_low: <value>` The preset low temperature to use in `heat_cool` mode (float)</br>
  `target_temp_high: <value>` The preset high temperature to use in `heat_cool` mode (float)</br>

### boost

  _(optional) (list)_ Set the temperature used by `preset_mode: Boost`. If this is not specified, the preset mode feature will not be available.
  This preset mode only works in `heat` or `cool` mode because boosting temperatures on heat_cools
  mode will require setting `target_temp_low` higher than `target_temp_high` and vice versa.

  Possible values are:

  `temperature: <value>` The preset temperature to use in `heat` or `cool` mode (float)</br>

### precision

  _(optional) (float)_ The desired precision for this device. Can be used to match your actual thermostat's precision. Supported values are `0.1`, `0.5` and `1.0`.

  _default: `0.5` for Celsius and `1.0` for Fahrenheit._

### target_temp_step

  _(optional) (float)_ The desired step size for setting the target temperature. Supported values are `0.1`, `0.5` and `1.0`.

  _default: Value used for `precision`_

## Troubleshooting

### AC/Heater beeping excessively

**Problem:** Your air conditioner or heater beeps every few minutes (typically every 5 minutes) even when no temperature changes occur.

**Root Cause:** The `keep_alive` feature defaults to 300 seconds (5 minutes) and sends periodic commands to keep devices synchronized. Some HVAC units (like certain Hitachi AC models) beep audibly with each command they receive, including these keep-alive commands.

**Solution:** Disable the keep-alive feature by setting it to `0` in your configuration:

```yaml
climate:
  - platform: dual_smart_thermostat
    name: My Thermostat
    heater: switch.my_heater
    target_sensor: sensor.my_temperature
    keep_alive: 0  # Disables keep-alive to prevent beeping
```

**When to use keep_alive:** The keep-alive feature is useful for:
- HVAC units that turn off automatically if they don't receive commands regularly
- Switches that might lose state over time
- Maintaining synchronization between the thermostat and physical device

If your HVAC device doesn't have these issues, you can safely disable keep-alive.

**Related:** [GitHub Issue #461](https://github.com/swingerman/ha-dual-smart-thermostat/issues/461)

## Installation

Use the button at the top of this page, or install it by hand:

Requires **Home Assistant 2026.11 or newer**. Open **Settings** > **Marketplace** and search for Dual Smart Thermostat. The [Marketplace](https://www.home-assistant.io/integrations/marketplace/) is built into Home Assistant and replaces HACS. If you installed this integration with HACS before, it moved to the Marketplace automatically and keeps getting updates. On Home Assistant 2026.10 or older, stay on the previous release.

To try beta versions, turn on the **Pre-release** switch for this repository in the Marketplace (or HACS).

## Heater Mode Example

```yaml
climate:
  - platform: dual_smart_thermostat
    name: Study
    heater: switch.study_heater
    target_sensor: sensor.study_temperature
    initial_hvac_mode: "heat"
```

## Two Stage Heating Mode Example

For two stage heating both the `heater` and `secondary_heater` must be defined. The `secondary_heater` will be turned on only if the `heater` is on for the amount of time defined in `secondary_heater_timeout`.

```yaml
climate:
  - platform: dual_smart_thermostat
    name: Study
    heater: switch.study_heater

    secondary_heater: switch.study_secondary_heater # <-requred
    secondary_heater_timeout: 00:00:30 # <-requred

    target_sensor: sensor.study_temperature
    initial_hvac_mode: "heat"
```

## Cooler Mode Example

```yaml
climate:
  - platform: dual_smart_thermostat
    name: Study
    heater: switch.study_cooler
    ac_mode: true # <-important
    target_sensor: sensor.study_temperature
    initial_hvac_mode: "cool"
```

## Floor Temperature Caps Example

```yaml
climate:
  - platform: dual_smart_thermostat
    name: Study
    heater: switch.study_heater
    target_sensor: sensor.study_temperature
    initial_hvac_mode: "heat"
    floor_sensor: sensor.floor_temp # <-required
    max_floor_temp: 28 # <-required
    min_floor_temp: 20 # <-required
```

## DUAL Heat-Cool Mode Example

This mode is used when you want (and can) control both the heater and the cooler. In this mode the `target_temp_low` and `target_temp_high` must be set.
In this mode you can switch between heating and cooling by setting the `hvac_mode` to `heat` or `cool` or `heat_cool`.

```yaml
climate:
  - platform: dual_smart_thermostat
    name: Study
    heater: switch.study_heater # <-required
    cooler: switch.study_cooler # <-required
    target_sensor: sensor.study_temperature
    heat_cool_mode: true # <-required
    initial_hvac_mode: "heat_cool"
```

## OPENINGS Example

```yaml
climate:
  - platform: dual_smart_thermostat
    name: Study
    heater: switch.study_heater
    cooler: switch.study_cooler
    target_sensor: sensor.study_temperature
    openings: # <-required
      - binary_sensor.window1
      - binary_sensor.window2
      - entity_id: binary_sensor.window3
        timeout: 00:00:30 # <-optional
```

## Tolerances

The `dual_smart_thermostat` supports multiple tolerance configurations to prevent the heater or cooler from switching on and off too frequently.

### Legacy Tolerances (All System Types)

The basic tolerance variables `cold_tolerance` and `hot_tolerance` work for all system types. These variables are used to prevent the heater or cooler from switching on and off too frequently. For example, if the target temperature is 25 and the tolerance is 0.5 the heater will start when the sensor equals or goes below 24.5. The heater will stop when the sensor equals or goes above 25.5. This prevents the heater from switching on and off too frequently when the temperature is close to the target temperature.

If the thermostat is set to heat_cool mode the tolerance will work in the same way for both the heater and the cooler.

### Mode-Specific Tolerances (Dual-Mode Systems Only)

For systems that support both heating and cooling (`heater_cooler` or `heat_pump` system types), you can optionally configure separate tolerances for heating vs cooling operations using `heat_tolerance` and `cool_tolerance`.

**Tolerance Selection Priority:**
1. **Mode-specific tolerance** (if configured): `heat_tolerance` for heating, `cool_tolerance` for cooling
2. **Legacy tolerance**: `cold_tolerance` / `hot_tolerance`
3. **Default**: 0.3°C/°F

**Example:** Tight heating control with loose cooling for energy savings:

```yaml
climate:
  - platform: dual_smart_thermostat
    name: Living Room
    heater: switch.heater
    cooler: switch.ac_unit
    target_sensor: sensor.temperature
    heat_tolerance: 0.3   # Tight control during heating (±0.3°C)
    cool_tolerance: 2.0   # Loose control during cooling (±2.0°C) - saves energy
```

**System Type Availability:**
- ✅ `heater_cooler` - Full support for heat_tolerance and cool_tolerance
- ✅ `heat_pump` - Full support for heat_tolerance and cool_tolerance
- ❌ `simple_heater` - Use cold_tolerance only (heating-only system)
- ❌ `ac_only` - Use hot_tolerance only (cooling-only system)

```yaml
climate:
  - platform: dual_smart_thermostat
    name: Study
    heater: switch.study_heater
    cooler: switch.study_cooler
    target_sensor: sensor.study_temperature
    cold_tolerance: 0.3
    hot_tolerance: 0
```

## Full configuration example

```yaml
climate:
  - platform: dual_smart_thermostat
    name: Study
    heater: switch.study_heater
    cooler: switch.study_cooler
    secondary_heater: switch.study_secondary_heater
    secondary_heater_timeout: 00:00:30
    target_sensor: sensor.study_temperature
    floor_sensor: sensor.floor_temp
    max_floor_temp: 28
    openings:
      - binary_sensor.window1
      - binary_sensor.window2
      - entity_id: binary_sensor.window3
        timeout: 00:00:30
    min_temp: 10
    max_temp: 28
    ac_mode: false
    target_temp: 17
    target_temp_high: 26
    target_temp_low: 23
    cold_tolerance: 0.3
    hot_tolerance: 0
    min_cycle_duration:
      minutes: 5
    keep_alive:
      minutes: 3
    initial_hvac_mode: "off" # hvac mode will reset to this value after restart
    away: # this preset will be available for all hvac modes
      temperature: 13
      target_temp_low: 12
      target_temp_high: 14
    home: # this preset will be available only for heat or cool hvac mode
      temperature: 21
    precision: 0.1
    target_temp_step: 0.5
```

### Donate

I am happy to help the Home Assistant community but I do it in my free time at the cost of spending less time with my family. Feel free to motivate me and appreciate my sacrifice by donating:

[![Donate](https://img.shields.io/badge/Donate-PayPal-yellowgreen?style=for-the-badge&logo=paypal)](https://www.paypal.com/cgi-bin/webscr?cmd=_s-xclick&hosted_button_id=S6NC9BYVDDJMA&source=url)
[![coffee](https://www.buymeacoffee.com/assets/img/custom_images/black_img.png)](https://www.buymeacoffee.com/swingerman)

### Development

The Dual Smart Thermostat supports two development workflows: **Docker-based** and **VS Code DevContainer**. Both approaches provide consistent, isolated development environments with Home Assistant 2025.1.0+.

📚 **[Comprehensive Docker Development Guide](README-DOCKER.md)** - Complete documentation for Docker-based development, testing with multiple HA versions, and CI/CD integration.

📋 **[Development Guidelines](CLAUDE.md)** - Detailed coding standards, architecture overview, and contribution requirements.

#### Quick Start

**Option 1: Docker Workflow (Recommended for CI/CD and version testing)**

```bash
# Build development environment with HA 2025.1.0
docker-compose build dev

# Run all tests
./scripts/docker-test

# Run linting checks
./scripts/docker-lint

# Open interactive shell
./scripts/docker-shell

# Test with different HA version
HA_VERSION=2025.2.0 docker-compose build dev
```

**Option 2: VS Code DevContainer (Recommended for interactive development)**

Open the project in VS Code and select "Reopen in Container" when prompted. The DevContainer will automatically set up the development environment.

#### Testing

**Run all tests:**
```bash
pytest
# or with Docker:
./scripts/docker-test
```

**Run specific test file:**
```bash
pytest tests/test_heater_mode.py
# or with Docker:
./scripts/docker-test tests/test_heater_mode.py
```

**Run specific test function:**
```bash
pytest tests/test_heater_mode.py::test_heater_mode_on
```

**Run tests with pattern matching:**
```bash
pytest -k "heater"
```

**Run with verbose output and debug logging:**
```bash
pytest -v --log-cli-level=DEBUG
```

**Run with coverage report:**
```bash
pytest --cov --cov-report=html
```

**Run config flow tests only:**
```bash
pytest tests/config_flow/
```

#### Code Quality & Linting

**All code must pass linting checks before committing.** The following tools are required:

```bash
# Check all linting rules
isort . --check-only --diff    # Import sorting
black --check .                 # Code formatting
flake8 .                        # Style/linting
codespell                       # Spell checking

# Auto-fix issues
isort .                         # Fix imports
black .                         # Fix formatting

# Or use Docker to run all checks
./scripts/docker-lint           # Check all
./scripts/docker-lint --fix     # Auto-fix
```

**Pre-commit hooks** (automatically runs linting on commit):
```bash
pre-commit install              # Install hooks
pre-commit run --all-files      # Run manually
```

#### Testing with Different Home Assistant Versions

The Docker workflow makes it easy to test with different HA versions:

```bash
# Test with HA 2025.1.0 (default)
docker-compose build dev
./scripts/docker-test

# Test with HA 2025.2.0
HA_VERSION=2025.2.0 docker-compose build dev
./scripts/docker-test

# Test with latest HA
HA_VERSION=latest docker-compose build dev
./scripts/docker-test
```

#### Development Resources

- **[README-DOCKER.md](README-DOCKER.md)** - Docker workflow, troubleshooting, and advanced usage
- **[CLAUDE.md](CLAUDE.md)** - Architecture, development rules, and testing strategy
- **[Examples Directory](examples/)** - Ready-to-use configuration examples
- **[GitHub Issues](https://github.com/swingerman/ha-dual-smart-thermostat/issues)** - Bug reports and feature requests
- **[Home Assistant Developer Docs](https://developers.home-assistant.io/)** - Official HA development documentation

#### Contributing

Before submitting a pull request:

1. ✅ All tests pass: `pytest` or `./scripts/docker-test`
2. ✅ All linting passes: `./scripts/docker-lint` or run linters individually
3. ✅ Add tests for new features
4. ✅ Update documentation if needed
5. ✅ Follow the patterns in [CLAUDE.md](CLAUDE.md)

**Configuration Flow Changes:** If you add or modify configuration options, you **must** integrate them into the appropriate configuration flows (config, reconfigure, or options). See [CLAUDE.md Configuration Flow Integration](CLAUDE.md#configuration-flow-integration) for detailed requirements.
