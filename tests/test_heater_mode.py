"""The tests for the dual_smart_thermostat."""

import datetime
from datetime import timedelta
import logging
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant import config as hass_config
from homeassistant.components import input_boolean, input_number
from homeassistant.components.climate import (
    PRESET_ACTIVITY,
    PRESET_AWAY,
    PRESET_BOOST,
    PRESET_COMFORT,
    PRESET_ECO,
    PRESET_HOME,
    PRESET_NONE,
    PRESET_SLEEP,
    HVACAction,
    HVACMode,
)
from homeassistant.components.climate.const import ATTR_PRESET_MODE, DOMAIN as CLIMATE
from homeassistant.const import (
    ATTR_TEMPERATURE,
    SERVICE_CLOSE_VALVE,
    SERVICE_OPEN_VALVE,
    SERVICE_RELOAD,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_CLOSED,
    STATE_OFF,
    STATE_ON,
    STATE_OPEN,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import DOMAIN as HASS_DOMAIN, CoreState, HomeAssistant, State
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import METRIC_SYSTEM
import pytest
import voluptuous as vol

from custom_components.dual_smart_thermostat.const import (
    ATTR_HVAC_ACTION_REASON,
    DOMAIN,
    PRESET_ANTI_FREEZE,
)
from custom_components.dual_smart_thermostat.hvac_action_reason.hvac_action_reason import (
    SET_HVAC_ACTION_REASON_SIGNAL,
    HVACActionReason,
    HVACActionReasonExternal,
)
from custom_components.dual_smart_thermostat.hvac_action_reason.hvac_action_reason_internal import (
    HVACActionReasonInternal,
)

from . import (  # noqa: F401
    common,
    setup_boolean,
    setup_comp_1,
    setup_comp_heat,
    setup_comp_heat_cycle,
    setup_comp_heat_cycle_precision,
    setup_comp_heat_floor_opening_sensor,
    setup_comp_heat_presets,
    setup_comp_heat_safety_delay,
    setup_comp_heat_valve,
    setup_floor_sensor,
    setup_sensor,
    setup_switch,
    setup_valve,
)

COLD_TOLERANCE = 0.5
HOT_TOLERANCE = 0.5

_LOGGER = logging.getLogger(__name__)

###################
# COMMON FEATURES #
###################


async def test_unique_id(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, setup_comp_1  # noqa: F811
) -> None:
    """Test setting a unique ID."""
    unique_id = "some_unique_id"
    heater_switch = "input_boolean.test"
    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "unique_id": unique_id,
            }
        },
    )
    await hass.async_block_till_done()

    entry = entity_registry.async_get(common.ENTITY)
    assert entry
    assert entry.unique_id == unique_id


async def test_setup_defaults_to_unknown(hass: HomeAssistant) -> None:  # noqa: F811
    """Test the setting of defaults to unknown."""
    heater_switch = "input_boolean.test"

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
            }
        },
    )
    await hass.async_block_till_done()
    assert hass.states.get(common.ENTITY).state == HVACMode.OFF


async def test_setup_gets_current_temp_from_sensor(
    hass: HomeAssistant,
) -> None:
    """Test that current temperature is updated on entity addition."""
    hass.config.units = METRIC_SYSTEM
    setup_sensor(hass, 18)
    await hass.async_block_till_done()

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "cold_tolerance": 2,
                "hot_tolerance": 4,
                "heater": common.ENT_HEATER,
                "target_sensor": common.ENT_SENSOR,
            }
        },
    )
    await hass.async_block_till_done()
    assert hass.states.get(common.ENTITY).attributes["current_temperature"] == 18


async def test_default_setup_params(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test the setup with default parameters."""
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("min_temp") == 7
    assert state.attributes.get("max_temp") == 35
    assert state.attributes.get("temperature") == 7
    assert state.attributes.get("target_temp_step") == 0.1


@pytest.mark.parametrize(
    "hvac_mode",
    [HVACMode.OFF, HVACMode.HEAT],
)
async def test_restore_state(hass: HomeAssistant, hvac_mode) -> None:
    """Ensure states are restored on startup."""
    common.mock_restore_cache(
        hass,
        (
            State(
                "climate.test_thermostat",
                hvac_mode,
                {ATTR_TEMPERATURE: "14", ATTR_PRESET_MODE: PRESET_AWAY},
            ),
        ),
    )

    hass.set_state(CoreState.starting)

    await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test_thermostat",
                "heater": common.ENT_SWITCH,
                "target_sensor": common.ENT_SENSOR,
                "away": {"temperature": 14},
            }
        },
    )
    await hass.async_block_till_done()
    state = hass.states.get("climate.test_thermostat")
    assert state.attributes[ATTR_TEMPERATURE] == 14
    assert state.attributes[ATTR_PRESET_MODE] == PRESET_AWAY
    assert state.state == hvac_mode


async def test_no_restore_state(hass: HomeAssistant) -> None:
    """Ensure states are restored on startup if they exist.

    Allows for graceful reboot.
    """
    common.mock_restore_cache(
        hass,
        (
            State(
                "climate.test_thermostat",
                HVACMode.OFF,
                {
                    ATTR_TEMPERATURE: "20",
                    ATTR_PRESET_MODE: PRESET_AWAY,
                },
            ),
        ),
    )

    hass.set_state(CoreState.starting)

    await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test_thermostat",
                "heater": common.ENT_SWITCH,
                "target_sensor": common.ENT_SENSOR,
                "target_temp": 22,
            }
        },
    )
    await hass.async_block_till_done()
    state = hass.states.get("climate.test_thermostat")
    assert state.attributes[ATTR_TEMPERATURE] == 22
    assert state.state == HVACMode.OFF


async def test_reload(hass: HomeAssistant) -> None:
    """Test we can reload."""

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": "switch.any",
                "target_sensor": "sensor.any",
            }
        },
    )

    await hass.async_block_till_done()
    assert len(hass.states.async_all("climate")) == 1
    assert hass.states.get(common.ENTITY) is not None

    yaml_path = common.get_fixture_path("configuration.yaml", DOMAIN)
    with patch.object(hass_config, "YAML_CONFIG_FILE", yaml_path):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_RELOAD,
            {},
            blocking=True,
        )
        await hass.async_block_till_done()

    assert len(hass.states.async_all("climate")) == 1
    assert hass.states.get("climate.test") is None
    assert hass.states.get("climate.reload")


async def test_custom_setup_params(hass: HomeAssistant) -> None:
    """Test the setup with custom parameters."""
    result = await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": common.ENT_SWITCH,
                "target_sensor": common.ENT_SENSOR,
                "min_temp": common.MIN_TEMP,
                "max_temp": common.MAX_TEMP,
                "target_temp": common.TARGET_TEMP,
                "target_temp_step": 0.5,
            }
        },
    )
    assert result
    await hass.async_block_till_done()
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("min_temp") == common.MIN_TEMP
    assert state.attributes.get("max_temp") == common.MAX_TEMP
    assert state.attributes.get("temperature") == common.TARGET_TEMP
    assert state.attributes.get("target_temp_step") == common.TARGET_TEMP_STEP


###########
# SENSORS #
###########


async def test_sensor_bad_value(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test sensor that have None as state."""
    state = hass.states.get(common.ENTITY)
    temp = state.attributes.get("current_temperature")

    setup_sensor(hass, None)
    await hass.async_block_till_done()
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("current_temperature") == temp

    setup_sensor(hass, "inf")
    await hass.async_block_till_done()
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("current_temperature") == temp

    setup_sensor(hass, "nan")
    await hass.async_block_till_done()
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("current_temperature") == temp


async def test_sensor_unknown(hass: HomeAssistant) -> None:  # noqa: F811
    """Test when target sensor is Unknown."""
    hass.states.async_set("sensor.unknown", STATE_UNKNOWN)
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "unknown",
                "heater": common.ENT_HEATER,
                "target_sensor": "sensor.unknown",
            }
        },
    )
    await hass.async_block_till_done()
    state = hass.states.get("climate.unknown")
    assert state.attributes.get("current_temperature") is None


async def test_sensor_unavailable(hass: HomeAssistant) -> None:  # noqa: F811
    """Test when target sensor is Unknown."""
    hass.states.async_set("sensor.unknown", STATE_UNAVAILABLE)
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "unavailable",
                "heater": common.ENT_HEATER,
                "target_sensor": "sensor.unavailable",
            }
        },
    )
    await hass.async_block_till_done()
    state = hass.states.get("climate.unavailable")
    assert state.attributes.get("current_temperature") is None


async def test_floor_sensor_bad_value(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test sensor that have None as state."""
    state = hass.states.get(common.ENTITY)
    temp = state.attributes.get("current_floor_temperature")

    setup_floor_sensor(hass, None)
    await hass.async_block_till_done()
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("current_floor_temperature") == temp

    setup_floor_sensor(hass, "inf")
    await hass.async_block_till_done()
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("current_floor_temperature") == temp

    setup_floor_sensor(hass, "nan")
    await hass.async_block_till_done()
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("current_floor_temperature") == temp


async def test_floor_sensor_unknown(hass: HomeAssistant) -> None:  # noqa: F811
    """Test when target sensor is Unknown."""
    hass.states.async_set("sensor.unknown", STATE_UNKNOWN)
    hass.states.async_set("sensor.floor_unknown", STATE_UNKNOWN)
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "unknown",
                "heater": common.ENT_HEATER,
                "target_sensor": "sensor.unknown",
                "floor_sensor": "sensor.floor_unknown",
            }
        },
    )
    await hass.async_block_till_done()
    state = hass.states.get("climate.unknown")
    assert state.attributes.get("current_temperature") is None
    assert state.attributes.get("current_floor_temperature") is None


async def test_floor_sensor_unavailable(hass: HomeAssistant) -> None:  # noqa: F811
    """Test when target sensor is Unknown."""
    hass.states.async_set("sensor.unknown", STATE_UNAVAILABLE)
    hass.states.async_set("sensor.floor_unknown", STATE_UNAVAILABLE)
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "unavailable",
                "heater": common.ENT_HEATER,
                "target_sensor": "sensor.unavailable",
                "floor_sensor": "sensor.floor_unknown",
            }
        },
    )
    await hass.async_block_till_done()
    state = hass.states.get("climate.unavailable")
    assert state.attributes.get("current_temperature") is None
    assert state.attributes.get("current_floor_temperature") is None


async def test_heater_unknown_to_available(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:  # noqa: F811
    """Test when heater turns on after been Unknown and then becomes available."""
    heater_switch = "input_boolean.test"
    # hass.states.async_set(heater_switch, STATE_UNKNOWN)

    # Given
    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"test": None}},
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
            }
        },
    )
    await hass.async_block_till_done()

    # When
    setup_sensor(hass, 19)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 18)
    await hass.async_block_till_done()

    # Then
    assert hass.states.get(heater_switch).state == STATE_OFF
    assert (
        hass.states.get(common.ENTITY).attributes.get("hvac_action") == HVACAction.IDLE
    )

    # When
    # heater is in unknown state and target temperature is set
    hass.states.async_set(heater_switch, STATE_UNKNOWN)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 21)
    await hass.async_block_till_done()

    # Then
    assert hass.states.get(heater_switch).state == STATE_UNKNOWN
    assert (
        hass.states.get(common.ENTITY).attributes.get("hvac_action") == HVACAction.IDLE
    )

    # When
    # heater becomes available again
    calls = setup_switch(hass, False, heater_switch)
    await hass.async_block_till_done()

    # await asyncio.sleep(1)
    freezer.tick(timedelta(seconds=1))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    # Then
    assert len(calls) == 1
    assert calls[0].data.get("entity_id") == heater_switch


###################
# CHANGE SETTINGS #
###################


async def test_get_hvac_modes(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test that the operation list returns the correct modes."""
    state = hass.states.get(common.ENTITY)
    modes = state.attributes.get("hvac_modes")
    assert modes == [HVACMode.HEAT, HVACMode.OFF]


async def test_set_target_temp(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test the setting of the target temperature."""
    await common.async_set_temperature(hass, 30)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == 30.0
    with pytest.raises(vol.Invalid):
        await common.async_set_temperature(hass, None)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == 30.0


async def test_set_target_temp_and_hvac_mode(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test the setting of the target temperature and HVAC mode together."""

    # Given
    await common.async_set_hvac_mode(hass, HVACMode.OFF)
    await hass.async_block_till_done()
    state = hass.states.get(common.ENTITY)
    assert state.state == HVACMode.OFF

    # When
    await common.async_set_temperature(hass, temperature=30, hvac_mode=HVACMode.HEAT)
    await hass.async_block_till_done()

    # Then
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == 30.0
    assert state.state == HVACMode.HEAT


@pytest.mark.parametrize(
    ("preset", "temp"),
    [
        (PRESET_NONE, 23),
        (PRESET_AWAY, 16),
        (PRESET_COMFORT, 20),
        (PRESET_ECO, 18),
        (PRESET_HOME, 19),
        (PRESET_SLEEP, 17),
        (PRESET_ACTIVITY, 21),
        (PRESET_BOOST, 24),
        (PRESET_ANTI_FREEZE, 5),
    ],
)
async def test_set_preset_mode(
    hass: HomeAssistant, setup_comp_heat_presets, preset, temp  # noqa: F811
) -> None:
    """Test the setting preset mode."""
    await common.async_set_temperature(hass, 23)
    await common.async_set_preset_mode(hass, preset)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == temp


@pytest.mark.parametrize(
    ("preset", "temp"),
    [
        (PRESET_NONE, 23),
        (PRESET_AWAY, 16),
        (PRESET_COMFORT, 20),
        (PRESET_ECO, 18),
        (PRESET_HOME, 19),
        (PRESET_SLEEP, 17),
        (PRESET_ACTIVITY, 21),
        (PRESET_BOOST, 24),
        (PRESET_ANTI_FREEZE, 5),
    ],
)
async def test_set_preset_mode_and_restore_prev_temp(
    hass: HomeAssistant, setup_comp_heat_presets, preset, temp  # noqa: F811
) -> None:
    """Test the setting preset mode.

    Verify original temperature is restored.
    """
    await common.async_set_temperature(hass, 23)
    await common.async_set_preset_mode(hass, preset)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == temp
    await common.async_set_preset_mode(hass, PRESET_NONE)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == 23


@pytest.mark.parametrize(
    ("preset", "temp"),
    [
        (PRESET_NONE, 23),
        (PRESET_AWAY, 16),
        (PRESET_COMFORT, 20),
        (PRESET_ECO, 18),
        (PRESET_HOME, 19),
        (PRESET_SLEEP, 17),
        (PRESET_BOOST, 24),
        (PRESET_ACTIVITY, 21),
        (PRESET_ANTI_FREEZE, 5),
    ],
)
async def test_set_preset_modet_twice_and_restore_prev_temp(
    hass: HomeAssistant, setup_comp_heat_presets, preset, temp  # noqa: F811
) -> None:
    """Test the setting preset mode twice in a row.

    Verify original temperature is restored.
    """
    await common.async_set_temperature(hass, 23)
    await common.async_set_preset_mode(hass, preset)
    await common.async_set_preset_mode(hass, preset)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == temp
    await common.async_set_preset_mode(hass, PRESET_NONE)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == 23


async def test_set_preset_mode_invalid(
    hass: HomeAssistant, setup_comp_heat_presets  # noqa: F811
) -> None:
    """Test an invalid mode raises an error and ignore case when checking modes."""
    await common.async_set_temperature(hass, 23)
    await common.async_set_preset_mode(hass, "away")
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("preset_mode") == "away"
    await common.async_set_preset_mode(hass, "none")
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("preset_mode") == "none"
    with pytest.raises(ServiceValidationError):
        await common.async_set_preset_mode(hass, "Sleep")
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("preset_mode") == "none"


@pytest.mark.parametrize(
    ("preset", "temp"),
    [
        (PRESET_NONE, 23),
        (PRESET_AWAY, 16),
        (PRESET_COMFORT, 20),
        (PRESET_ECO, 18),
        (PRESET_HOME, 19),
        (PRESET_SLEEP, 17),
        (PRESET_BOOST, 24),
        (PRESET_ACTIVITY, 21),
        (PRESET_ANTI_FREEZE, 5),
    ],
)
async def test_set_preset_mode_set_temp_clears_preset_mode(
    hass: HomeAssistant, setup_comp_heat_presets, preset, temp  # noqa: F811
) -> None:
    """Test the setting preset mode then set temperature.

    Verify preset mode preserved while temperature updated.
    """
    target_temp = 32
    await common.async_set_temperature(hass, 23)
    await common.async_set_preset_mode(hass, preset)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == temp
    await common.async_set_temperature(hass, target_temp)
    assert state.attributes.get("supported_features") == 401
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == target_temp
    assert state.attributes.get("preset_mode") == PRESET_NONE
    assert state.attributes.get("supported_features") == 401

    await common.async_set_preset_mode(hass, PRESET_NONE)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == target_temp


@pytest.mark.parametrize(
    ("preset", "temp"),
    [
        (PRESET_AWAY, 16),
        (PRESET_COMFORT, 20),
        (PRESET_ECO, 18),
        (PRESET_HOME, 19),
        (PRESET_SLEEP, 17),
        (PRESET_BOOST, 24),
        (PRESET_ACTIVITY, 21),
        (PRESET_ANTI_FREEZE, 5),
    ],
)
async def test_set_same_preset_mode_restores_preset_temp_from_modified(
    hass: HomeAssistant, setup_comp_heat_presets, preset, temp  # noqa: F811
) -> None:
    """Test the setting preset mode again after modifying temperature.

    Verify preset mode called twice restores presete temperatures.
    """
    target_temp = 32
    await common.async_set_temperature(hass, 23)
    await common.async_set_preset_mode(hass, preset)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == temp
    await common.async_set_temperature(hass, target_temp)

    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == target_temp
    # a manual target off the preset clears it
    assert state.attributes.get("preset_mode") == PRESET_NONE

    await common.async_set_preset_mode(hass, preset)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == temp

    # none restores the setpoint saved when the preset was applied (the manual one)
    await common.async_set_preset_mode(hass, PRESET_NONE)
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("temperature") == target_temp


###################
# HVAC OPERATIONS #
###################


@pytest.mark.parametrize(
    ["from_hvac_mode", "to_hvac_mode"],
    [
        [HVACMode.OFF, HVACMode.HEAT],
        [HVACMode.HEAT, HVACMode.OFF],
    ],
)
async def test_toggle(
    hass: HomeAssistant, from_hvac_mode, to_hvac_mode, setup_comp_heat  # noqa: F811
) -> None:
    """Test change mode from OFF to COOL.

    Switch turns on when temp below setpoint and mode changes.
    """
    await common.async_set_hvac_mode(hass, from_hvac_mode)
    await common.async_toggle(hass)
    await hass.async_block_till_done()

    state = hass.states.get(common.ENTITY)
    assert state.state == to_hvac_mode

    await common.async_toggle(hass)
    await hass.async_block_till_done()

    state = hass.states.get(common.ENTITY)
    assert state.state == from_hvac_mode


async def test_sensor_chhange_dont_control_heater_when_off(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test if temperature change doesn't turn heater on when off."""
    # Given
    await common.async_set_hvac_mode(hass, HVACMode.OFF)
    await common.async_set_temperature(hass, 30)
    await hass.async_block_till_done()
    calls = setup_switch(hass, True)

    setup_sensor(hass, 25)
    await hass.async_block_till_done()
    assert len(calls) == 0

    # When
    setup_sensor(hass, 24)
    await hass.async_block_till_done()

    # Then
    assert len(calls) == 0


async def test_set_target_temp_heater_on(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test if target temperature turn heater on."""
    calls = setup_switch(hass, False)
    setup_sensor(hass, 25)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 30)

    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_ON
    assert call.data["entity_id"] == common.ENT_SWITCH


async def test_set_target_temp_heater_off(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test if target temperature turn heater off."""
    calls = setup_switch(hass, True)
    setup_sensor(hass, 30)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 25)
    assert len(calls) == 2
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_OFF
    assert call.data["entity_id"] == common.ENT_SWITCH


async def test_set_target_temp_heater_valve_open(
    hass: HomeAssistant, setup_comp_heat_valve  # noqa: F811
) -> None:
    """Test if target temperature turn heater on."""
    calls = setup_valve(hass, False)
    setup_sensor(hass, 25)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 30)
    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_OPEN_VALVE
    assert call.data["entity_id"] == common.ENT_VALVE


async def test_set_target_temp_heater_valve_close(
    hass: HomeAssistant, setup_comp_heat_valve  # noqa: F811
) -> None:
    """Test if target temperature turn heater off."""
    calls = setup_valve(hass, True)
    setup_sensor(hass, 30)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 25)
    assert len(calls) == 2
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_CLOSE_VALVE
    assert call.data["entity_id"] == common.ENT_VALVE


async def test_temp_change_heater_on_within_tolerance(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test if temperature change doesn't turn on within tolerance."""
    calls = setup_switch(hass, False)
    await common.async_set_temperature(hass, 30)
    setup_sensor(hass, 29)
    await hass.async_block_till_done()
    assert len(calls) == 0


async def test_temp_change_heater_on_outside_tolerance(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test if temperature change turn heater on outside cold tolerance."""
    calls = setup_switch(hass, False)
    await common.async_set_temperature(hass, 30)
    setup_sensor(hass, 27)
    await hass.async_block_till_done()
    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_ON
    assert call.data["entity_id"] == common.ENT_SWITCH


async def test_temp_change_heater_off_within_tolerance(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test if temperature change doesn't turn off within tolerance."""
    calls = setup_switch(hass, True)
    await common.async_set_temperature(hass, 30)
    setup_sensor(hass, 33)
    await hass.async_block_till_done()
    assert len(calls) == 0


async def test_temp_change_heater_off_outside_tolerance(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test if temperature change turn heater off outside hot tolerance."""
    calls = setup_switch(hass, True)
    await common.async_set_temperature(hass, 30)
    setup_sensor(hass, 35)
    await hass.async_block_till_done()
    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_OFF
    assert call.data["entity_id"] == common.ENT_SWITCH


@pytest.mark.parametrize(
    "sensor_state",
    [18, STATE_UNAVAILABLE, STATE_UNKNOWN],
)
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_sensor_unknown_secure_heater_off_outside_stale_duration(
    hass: HomeAssistant, sensor_state, setup_comp_heat_safety_delay  # noqa: F811
) -> None:
    """Test if sensor unavailable for defined delay turns off heater."""

    setup_sensor(hass, 18)
    await common.async_set_temperature(hass, 30)
    calls = setup_switch(hass, True)

    # set up sensor in th edesired state
    hass.states.async_set(common.ENT_SENSOR, sensor_state)
    await hass.async_block_till_done()

    # Wait 3 minutes
    common.async_fire_time_changed(
        hass, dt_util.utcnow() + datetime.timedelta(minutes=3)
    )
    await hass.async_block_till_done()

    # Unavailable stops at once and the timer repeats it: the mock switch never
    # turns off. What matters is that it was only ever turned off.
    assert calls
    for call in calls:
        assert call.domain == HASS_DOMAIN
        assert call.service == SERVICE_TURN_OFF
        assert call.data["entity_id"] == common.ENT_SWITCH

    # Turns back on if sensor is restored
    calls = setup_switch(hass, False)
    setup_sensor(hass, 19)
    await hass.async_block_till_done()

    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_ON
    assert call.data["entity_id"] == common.ENT_SWITCH


@pytest.mark.parametrize(
    "sensor_state",
    [18, STATE_UNAVAILABLE, STATE_UNKNOWN],
)
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_sensor_unknown_secure_heater_off_outside_stale_duration_reason(
    hass: HomeAssistant, sensor_state, setup_comp_heat_safety_delay  # noqa: F811
) -> None:
    """Test if sensor unavailable for defined delay turns off heater."""

    # Given
    setup_sensor(hass, 28)
    await common.async_set_temperature(hass, 30)
    calls = setup_switch(hass, True)  # noqa: F841
    await hass.async_block_till_done()

    # set up sensor in th edesired state
    hass.states.async_set(common.ENT_SENSOR, sensor_state)
    await hass.async_block_till_done()

    # When
    # Wait 3 minutes
    common.async_fire_time_changed(
        hass, dt_util.utcnow() + datetime.timedelta(minutes=3)
    )
    await hass.async_block_till_done()

    # Then
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReasonInternal.TEMPERATURE_SENSOR_STALLED
    )


@pytest.mark.parametrize(
    "sensor_state",
    [18, STATE_UNAVAILABLE, STATE_UNKNOWN],
)
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_sensor_restores_after_state_changes(
    hass: HomeAssistant, sensor_state, setup_comp_heat_safety_delay  # noqa: F811
) -> None:
    """Test if sensor unavailable for defined delay turns off heater."""
    # Given
    setup_sensor(hass, 28)
    await common.async_set_temperature(hass, 30)
    calls = setup_switch(hass, True)  # noqa: F841
    await hass.async_block_till_done()

    # set up sensor in th edesired state
    hass.states.async_set(common.ENT_SENSOR, sensor_state)
    await hass.async_block_till_done()

    # When
    # Wait 3 minutes
    common.async_fire_time_changed(
        hass, dt_util.utcnow() + datetime.timedelta(minutes=3)
    )
    await hass.async_block_till_done()

    # Then
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReasonInternal.TEMPERATURE_SENSOR_STALLED
    )

    # When
    # Sensor state changes
    hass.states.async_set(common.ENT_SENSOR, 31)
    await hass.async_block_till_done()

    # Then
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.NONE
    )


@pytest.mark.parametrize("sensor_state", [STATE_UNAVAILABLE, STATE_UNKNOWN])
async def test_sensor_unavailable_secure_heater_off_at_once(
    hass: HomeAssistant, sensor_state, setup_comp_heat  # noqa: F811
) -> None:
    """Test a sensor going unavailable turns the heater off, with no stale delay."""
    # Given
    setup_sensor(hass, 28)
    await common.async_set_temperature(hass, 30)
    calls = setup_switch(hass, True)
    await hass.async_block_till_done()

    # When
    hass.states.async_set(common.ENT_SENSOR, sensor_state)
    await hass.async_block_till_done()

    # Then
    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_OFF
    assert call.data["entity_id"] == common.ENT_SWITCH
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReasonInternal.TEMPERATURE_SENSOR_STALLED
    )

    # Turns back on if sensor is restored
    calls = setup_switch(hass, False)
    setup_sensor(hass, 19)
    await hass.async_block_till_done()

    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_ON
    assert call.data["entity_id"] == common.ENT_SWITCH


async def _setup_min_cycle_heater(hass: HomeAssistant, sensor: int | None) -> str:
    """A real input_boolean heater, min cycle 60 s, no sensor_stale_duration."""
    heater = "input_boolean.test"
    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )
    if sensor is not None:
        setup_sensor(hass, sensor)
    else:
        hass.states.async_set(common.ENT_SENSOR, STATE_UNKNOWN)
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "min_cycle_duration": timedelta(seconds=60),
            }
        },
    )
    await hass.async_block_till_done()
    return heater


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: int):
    freezer.tick(timedelta(seconds=seconds))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()


@pytest.mark.parametrize("expected_lingering_timers", [True])
@pytest.mark.parametrize("sensor_state", [STATE_UNAVAILABLE, STATE_UNKNOWN])
async def test_sensor_unavailable_stop_waits_for_min_cycle(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    setup_comp_1,  # noqa: F811
    sensor_state,
) -> None:
    """Unavailable sensor: a blip inside min cycle stops nothing, a long one does."""
    hass.config.units = METRIC_SYSTEM
    heater = await _setup_min_cycle_heater(hass, 18)
    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()
    assert hass.states.get(heater).state == STATE_ON

    # gone for good: stopped once the min cycle has elapsed, with the reason
    await _tick(hass, freezer, 5)
    hass.states.async_set(common.ENT_SENSOR, sensor_state)
    await hass.async_block_till_done()
    assert hass.states.get(heater).state == STATE_ON
    await _tick(hass, freezer, 30)
    assert hass.states.get(heater).state == STATE_ON
    await _tick(hass, freezer, 31)
    assert hass.states.get(heater).state == STATE_OFF
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReasonInternal.TEMPERATURE_SENSOR_STALLED
    )

    # recovery resumes control
    await _tick(hass, freezer, 61)
    setup_sensor(hass, 18)
    await hass.async_block_till_done()
    assert hass.states.get(heater).state == STATE_ON

    # blip: unavailable, then back inside the min cycle -> never stopped
    hass.states.async_set(common.ENT_SENSOR, sensor_state)
    await hass.async_block_till_done()
    assert hass.states.get(heater).state == STATE_ON
    await _tick(hass, freezer, 5)
    setup_sensor(hass, 18)
    await hass.async_block_till_done()
    await _tick(hass, freezer, 120)  # the cancelled wait must not fire
    assert hass.states.get(heater).state == STATE_ON
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        != HVACActionReasonInternal.TEMPERATURE_SENSOR_STALLED
    )


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_sensor_unknown_at_startup_does_nothing(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    setup_comp_1,  # noqa: F811
) -> None:
    """Sensor unknown at startup: no turn-off, no turn-on; first reading controls."""
    hass.config.units = METRIC_SYSTEM
    heater = await _setup_min_cycle_heater(hass, None)
    assert hass.states.get(heater).state == STATE_OFF
    await common.async_set_temperature(hass, 23)
    await _tick(hass, freezer, 120)
    assert hass.states.get(heater).state == STATE_OFF

    setup_sensor(hass, 18)
    await hass.async_block_till_done()
    assert hass.states.get(heater).state == STATE_ON


@pytest.mark.parametrize("expected_lingering_timers", [True])
@pytest.mark.parametrize("sensor_state", [STATE_UNAVAILABLE, STATE_UNKNOWN])
async def test_sensor_unavailable_stop_holds_until_reading(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    setup_comp_1,  # noqa: F811
    sensor_state,
) -> None:
    """After the emergency stop, nothing restarts the heater on the last reading."""
    hass.config.units = METRIC_SYSTEM
    heater = await _setup_min_cycle_heater(hass, 18)
    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()
    assert hass.states.get(heater).state == STATE_ON

    # past the min cycle, so the stop is immediate
    await _tick(hass, freezer, 61)
    hass.states.async_set(common.ENT_SENSOR, sensor_state)
    await hass.async_block_till_done()
    assert hass.states.get(heater).state == STATE_OFF

    # the min-cycle poll and a new target leave it stopped
    await _tick(hass, freezer, 61)
    assert hass.states.get(heater).state == STATE_OFF
    await common.async_set_temperature(hass, 24)
    await hass.async_block_till_done()
    assert hass.states.get(heater).state == STATE_OFF
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReasonInternal.TEMPERATURE_SENSOR_STALLED
    )

    # a reading resumes control
    setup_sensor(hass, 18)
    await hass.async_block_till_done()
    assert hass.states.get(heater).state == STATE_ON


async def test_running_when_hvac_mode_is_off(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test that the switch turns off when enabled is set False."""
    calls = setup_switch(hass, True)
    await common.async_set_temperature(hass, 30)
    await common.async_set_hvac_mode(hass, HVACMode.OFF)
    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_OFF
    assert call.data["entity_id"] == common.ENT_SWITCH


async def test_no_state_change_when_hvac_mode_off(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test that the switch doesn't turn on when enabled is False."""
    calls = setup_switch(hass, False)
    await common.async_set_temperature(hass, 30)
    await common.async_set_hvac_mode(hass, HVACMode.OFF)
    setup_sensor(hass, 25)
    await hass.async_block_till_done()
    assert len(calls) == 0


async def test_hvac_mode_heat(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test change mode from OFF to HEAT.

    Switch turns on when temp below setpoint and mode changes.
    """
    await common.async_set_hvac_mode(hass, HVACMode.OFF)
    await common.async_set_temperature(hass, 30)
    setup_sensor(hass, 25)
    await hass.async_block_till_done()
    calls = setup_switch(hass, False)
    await common.async_set_hvac_mode(hass, HVACMode.HEAT)
    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_ON
    assert call.data["entity_id"] == common.ENT_SWITCH


##
@pytest.mark.parametrize("sw_on", [True, False])
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_temp_change_heater_trigger_long_enough_xx(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    sw_on,
    setup_comp_heat_cycle,  # noqa: F811
) -> None:
    """Test if temperature change turn heater on or off."""
    calls = setup_switch(hass, sw_on)
    await common.async_set_temperature(hass, 18)
    setup_sensor(hass, 16 if sw_on else 22)
    await hass.async_block_till_done()

    freezer.tick(timedelta(minutes=6))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    # set temperature to switch
    setup_sensor(hass, 22 if sw_on else 16)
    await hass.async_block_till_done()

    # no call, not enough time
    assert len(calls) == 0

    # move back to no switch temp
    setup_sensor(hass, 16 if sw_on else 22)
    await hass.async_block_till_done()

    # go over cycle time
    freezer.tick(timedelta(minutes=6))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    # no call, not needed
    assert len(calls) == 0

    # set temperature to switch
    setup_sensor(hass, 22 if sw_on else 16)
    await hass.async_block_till_done()

    # call triggered, time is enough and temp reached
    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_OFF if sw_on else SERVICE_TURN_ON
    assert call.data["entity_id"] == common.ENT_SWITCH


@pytest.mark.parametrize("sw_on", [True, False])
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_time_change_heater_trigger_long_enough(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    sw_on,
    setup_comp_heat_cycle,  # noqa: F811
) -> None:
    """Test if temperature change turn heater on or off when cycle time is past."""
    calls = setup_switch(hass, sw_on)
    await common.async_set_temperature(hass, 18)
    setup_sensor(hass, 16 if sw_on else 22)
    await hass.async_block_till_done()

    freezer.tick(timedelta(minutes=6))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    # set temperature to switch
    setup_sensor(hass, 22 if sw_on else 16)
    await hass.async_block_till_done()

    # no call, not enough time
    assert len(calls) == 0

    # complete cycle time
    freezer.tick(timedelta(minutes=5))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    # call triggered, time is enough
    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_OFF if sw_on else SERVICE_TURN_ON
    assert call.data["entity_id"] == common.ENT_SWITCH


@pytest.mark.parametrize("sw_on", [True, False])
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_mode_change_heater_trigger_not_long_enough(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    sw_on,
    setup_comp_heat_cycle,  # noqa: F811
) -> None:
    """Test if mode change turns heater off or on despite minimum cycle."""
    calls = setup_switch(hass, sw_on)
    await common.async_set_temperature(hass, 18)
    setup_sensor(hass, 16 if sw_on else 22)
    await hass.async_block_till_done()

    freezer.tick(timedelta(minutes=6))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    # set temperature to switch
    setup_sensor(hass, 22 if sw_on else 16)
    await hass.async_block_till_done()

    # no call, not enough time
    assert len(calls) == 0

    # change HVAC mode
    await common.async_set_hvac_mode(hass, HVACMode.OFF if sw_on else HVACMode.HEAT)

    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_OFF if sw_on else SERVICE_TURN_ON
    assert call.data["entity_id"] == common.ENT_SWITCH


# async def test_precision(
#     hass: HomeAssistant, setup_comp_heat_cycle_precision  # noqa: F811
# ) -> None:
#     """Test that setting precision to tenths works as intended."""
#     hass.config.units = US_CUSTOMARY_SYSTEM
#     await common.async_set_temperature(hass, 23.27)
#     state = hass.states.get(common.ENTITY)
#     assert state.attributes.get("temperature") == 23.3
#     # check that target_temp_step defaults to precision
#     assert state.attributes.get("target_temp_step") == 0.1


async def test_initial_hvac_off_force_heater_off(hass: HomeAssistant) -> None:
    """Ensure that restored state is coherent with real situation.

    'initial_hvac_mode: off' will force HVAC status, but we must be sure
    that heater don't keep on.
    """
    # switch is on
    calls = setup_switch(hass, True)
    assert hass.states.get(common.ENT_SWITCH).state == STATE_ON

    setup_sensor(hass, 16)

    await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test_thermostat",
                "heater": common.ENT_SWITCH,
                "target_sensor": common.ENT_SENSOR,
                "target_temp": 20,
                "initial_hvac_mode": HVACMode.OFF,
            }
        },
    )
    await hass.async_block_till_done()
    state = hass.states.get("climate.test_thermostat")
    # 'initial_hvac_mode' will force state but must prevent heather keep working
    assert state.state == HVACMode.OFF
    # heater must be switched off
    assert len(calls) == 1
    call = calls[0]
    assert call.domain == HASS_DOMAIN
    assert call.service == SERVICE_TURN_OFF
    assert call.data["entity_id"] == common.ENT_SWITCH


async def test_restore_will_turn_off_(hass: HomeAssistant) -> None:
    """Ensure that restored state is coherent with real situation.

    Thermostat status must trigger heater event if temp raises the target .
    """
    heater_switch = "input_boolean.test"
    common.mock_restore_cache(
        hass,
        (
            State(
                "climate.test_thermostat",
                HVACMode.HEAT,
                {ATTR_TEMPERATURE: "18", ATTR_PRESET_MODE: PRESET_NONE},
            ),
            State(heater_switch, STATE_ON, {}),
        ),
    )

    hass.set_state(CoreState.starting)

    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_sensor(hass, 22)

    await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test_thermostat",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "target_temp": 20,
            }
        },
    )
    await hass.async_block_till_done()
    state = hass.states.get("climate.test_thermostat")
    assert state.attributes[ATTR_TEMPERATURE] == 20
    assert state.state == HVACMode.HEAT
    assert hass.states.get(heater_switch).state == STATE_ON


# async def test_restore_will_turn_off_when_loaded_second(hass: HomeAssistant) -> None:
#     """Ensure that restored state is coherent with real situation.

#     Switch is not available until after component is loaded
#     """
#     heater_switch = "input_boolean.test"
#     common.mock_restore_cache(
#         hass,
#         (
#             State(
#                 "climate.test_thermostat",
#                 HVACMode.HEAT,
#                 {ATTR_TEMPERATURE: "18", ATTR_PRESET_MODE: PRESET_NONE},
#             ),
#             State(heater_switch, STATE_ON, {}),
#         ),
#     )

#     hass.set_state(CoreState.starting)

#     await hass.async_block_till_done()
#     assert hass.states.get(heater_switch) is None

#     setup_sensor(hass, 16)

#     await async_setup_component(
#         hass,
#         CLIMATE,
#         {
#             "climate": {
#                 "platform": DOMAIN,
#                 "name": "test_thermostat",
#                 "heater": heater_switch,
#                 "target_sensor": common.ENT_SENSOR,
#                 "target_temp": 20,
#                 "initial_hvac_mode": HVACMode.OFF,
#             }
#         },
#     )
#     await hass.async_block_till_done()
#     state = hass.states.get("climate.test_thermostat")
#     assert state.attributes[ATTR_TEMPERATURE] == 20
#     assert state.state == HVACMode.OFF

#     calls_on = common.async_mock_service(hass, HASS_DOMAIN, SERVICE_TURN_ON)
#     calls_off = common.async_mock_service(hass, HASS_DOMAIN, SERVICE_TURN_OFF)

#     assert await async_setup_component(
#         hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
#     )
#     await hass.async_block_till_done()
#     # heater must be switched off
#     assert len(calls_on) == 0
#     assert len(calls_off) == 1
#     call = calls_off[0]
#     assert call.domain == HASS_DOMAIN
#     assert call.service == SERVICE_TURN_OFF
#     assert call.data["entity_id"] == "input_boolean.test"


async def test_restore_state_uncoherence_case(hass: HomeAssistant) -> None:
    """Test restore from a strange state.

    - Turn the generic thermostat off
    - Restart HA and restore state from DB
    """
    _mock_restore_cache(hass, temperature=20)

    calls = setup_switch(hass, False)
    setup_sensor(hass, 15)

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "cold_tolerance": 2,
                "hot_tolerance": 4,
                "away_temp": 30,
                "heater": common.ENT_SWITCH,
                "target_sensor": common.ENT_SENSOR,
                "ac_mode": True,
            }
        },
    )
    await hass.async_block_till_done()

    state = hass.states.get(common.ENTITY)
    assert state.attributes[ATTR_TEMPERATURE] == 20
    assert state.state == HVACMode.OFF
    assert len(calls) == 0

    calls = setup_switch(hass, False)
    await hass.async_block_till_done()
    state = hass.states.get(common.ENTITY)
    assert state.state == HVACMode.OFF


async def test_heater_mode_from_off_to_idle(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Test thermostat switch state if HVAC mode changes."""
    heater_switch = "input_boolean.test"
    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.OFF,
                "target_temp": 25,
            }
        },
    )
    await hass.async_block_till_done()

    setup_sensor(hass, 26)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(common.ENTITY).attributes["hvac_action"] == HVACAction.OFF

    await common.async_set_hvac_mode(hass, HVACMode.HEAT)

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(common.ENTITY).attributes["hvac_action"] == HVACAction.IDLE


async def test_cooler_mode_off_switch_change_keeps_off(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Test thermostat switch state if HVAC mode changes."""
    heater_switch = "input_boolean.test"
    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.OFF,
                "target_temp": 25,
            }
        },
    )
    await hass.async_block_till_done()

    setup_sensor(hass, 26)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(common.ENTITY).attributes["hvac_action"] == HVACAction.OFF

    hass.states.async_set(heater_switch, STATE_ON)

    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(common.ENTITY).attributes["hvac_action"] == HVACAction.OFF


async def test_heater_mode_aux_heater(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Test thermostat secondary heater switch in heating mode."""

    secondaty_heater_timeout = 10
    heater_switch = "input_boolean.heater_switch"
    secondary_heater_switch = "input_boolean.secondary_heater_switch"

    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"heater_switch": None, "secondary_heater_switch": None}},
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "secondary_heater": secondary_heater_switch,
                "secondary_heater_timeout": {"seconds": secondaty_heater_timeout},
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
            }
        },
    )
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("supported_features") == 385

    setup_sensor(hass, 18)
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF

    # until secondary heater timeout everything should be the same
    # await asyncio.sleep(secondaty_heater_timeout - 4)
    freezer.tick(timedelta(seconds=secondaty_heater_timeout - 4))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF

    # after secondary heater timeout secondary heater should be on
    # await asyncio.sleep(secondaty_heater_timeout + 5)
    freezer.tick(timedelta(seconds=secondaty_heater_timeout + 5))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # triggers reaching target temp should turn off secondary heater
    setup_sensor(hass, 24)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF

    # if temp is below target temp secondary heater should be on again for the same day
    setup_sensor(hass, 18)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_ON


async def test_heater_mode_aux_heater_keep_primary_heater_on(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Test thermostat secondary heater switch in heating mode."""

    secondaty_heater_timeout = 10
    heater_switch = "input_boolean.heater_switch"
    secondary_heater_switch = "input_boolean.secondary_heater_switch"

    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"heater_switch": None, "secondary_heater_switch": None}},
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "secondary_heater": secondary_heater_switch,
                "secondary_heater_timeout": {"seconds": secondaty_heater_timeout},
                "secondary_heater_dual_mode": True,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
            }
        },
    )
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get("supported_features") == 385

    setup_sensor(hass, 18)
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF

    # until secondary heater timeout everything should be the same
    # await asyncio.sleep(secondaty_heater_timeout - 4)
    freezer.tick(timedelta(seconds=secondaty_heater_timeout - 4))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF

    # after secondary heater timeout secondary heater should be on
    # await asyncio.sleep(secondaty_heater_timeout + 3)
    freezer.tick(timedelta(seconds=secondaty_heater_timeout + 3))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # triggers reaching target temp should turn off secondary heater
    setup_sensor(hass, 24)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF

    # if temp is below target temp secondary heater should be on again for the same day
    setup_sensor(hass, 18)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_ON


async def test_heater_mode_tolerance(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Test thermostat heater switch in heating mode."""
    heater_switch = "input_boolean.test"
    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "cold_tolerance": COLD_TOLERANCE,
                "hot_tolerance": HOT_TOLERANCE,
            }
        },
    )
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_sensor(hass, 18.6)
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 19)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_sensor(hass, 18.5)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_sensor(hass, 19)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_sensor(hass, 19.4)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_sensor(hass, 19.5)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF


async def test_heater_mode_floor_temp(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Test thermostat heater switch with floor temp in heating mode."""
    heater_switch = "input_boolean.test"
    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "temp", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {
                    "name": "floor_temp",
                    "initial": 10,
                    "min": 0,
                    "max": 40,
                    "step": 1,
                }
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "floor_sensor": common.ENT_FLOOR_SENSOR,
                "min_floor_temp": 5,
                "max_floor_temp": 28,
                "cold_tolerance": COLD_TOLERANCE,
                "hot_tolerance": HOT_TOLERANCE,
            }
        },
    )
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_sensor(hass, 18.6)
    setup_floor_sensor(hass, 10)
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 18)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_sensor(hass, 17)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_floor_sensor(hass, 28)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_floor_sensor(hass, 26)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_sensor(hass, 22)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_floor_sensor(hass, 4)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_floor_sensor(hass, 3)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_floor_sensor(hass, 10)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF


async def test_heater_mode_floor_min_unset_not_forced_on_after_mode_change(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Unset min_floor_temp must not fall back to the 28 max default (#647)."""
    heater_switch = "input_boolean.test"
    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "floor_sensor": common.ENT_FLOOR_SENSOR,
                "cold_tolerance": COLD_TOLERANCE,
                "hot_tolerance": HOT_TOLERANCE,
            }
        },
    )
    await hass.async_block_till_done()

    setup_sensor(hass, 22)
    setup_floor_sensor(hass, 20)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 18)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    await common.async_set_hvac_mode(hass, HVACMode.OFF)
    await hass.async_block_till_done()
    await common.async_set_hvac_mode(hass, HVACMode.HEAT)
    await hass.async_block_till_done()
    setup_floor_sensor(hass, 21)
    await hass.async_block_till_done()

    # room is warm, floor 21 is above any sane min: heater must stay off
    assert hass.states.get(heater_switch).state == STATE_OFF


async def test_heater_mode_floor_temp_presets(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Test thermostat heater switch with floor temp in heating mode."""
    heater_switch = "input_boolean.test"
    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "temp", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {
                    "name": "floor_temp",
                    "initial": 10,
                    "min": 0,
                    "max": 40,
                    "step": 1,
                }
            }
        },
    )

    # Given
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "floor_sensor": common.ENT_FLOOR_SENSOR,
                "min_floor_temp": 5,
                "max_floor_temp": 28,
                "cold_tolerance": COLD_TOLERANCE,
                "hot_tolerance": HOT_TOLERANCE,
                "away": {"temperature": 30, "min_floor_temp": 10, "max_floor_temp": 25},
            }
        },
    )
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF

    # When
    # Temperature is below target
    # Floor temperature is above min_floor_temp
    setup_sensor(hass, 18.6)
    setup_floor_sensor(hass, 10)
    await common.async_set_temperature(hass, 18)
    await hass.async_block_till_done()

    # Then
    # Heater should be off
    assert hass.states.get(heater_switch).state == STATE_OFF

    # When
    # Temperature is below target
    setup_sensor(hass, 17)
    await hass.async_block_till_done()

    # Then
    # Heater should be on
    assert hass.states.get(heater_switch).state == STATE_ON

    # When
    # Floor temperature reaches max_floor_temp
    setup_floor_sensor(hass, 28)
    await hass.async_block_till_done()

    # Then
    # Heater should be off
    assert hass.states.get(heater_switch).state == STATE_OFF

    # When
    # Floor temperature is below max_floor_temp
    setup_floor_sensor(hass, 26)
    await hass.async_block_till_done()

    # Then
    # Heater should be on
    assert hass.states.get(heater_switch).state == STATE_ON

    # When
    # Temperature reaches target
    setup_sensor(hass, 22)
    await hass.async_block_till_done()

    # Then
    # Heater should be off
    assert hass.states.get(heater_switch).state == STATE_OFF

    # When
    # Floor temperature is below min_floor_temp
    setup_floor_sensor(hass, 4)
    await hass.async_block_till_done()

    # Then
    # Heater should be on
    assert hass.states.get(heater_switch).state == STATE_ON

    # When
    # Floor temperature is below min_floor_temp
    setup_floor_sensor(hass, 3)
    await hass.async_block_till_done()

    # Then
    # Heater should be on
    assert hass.states.get(heater_switch).state == STATE_ON

    # When
    # Floor temperature reaches min_floor_temp
    setup_floor_sensor(hass, 10)
    await hass.async_block_till_done()

    # Then
    assert hass.states.get(heater_switch).state == STATE_OFF

    # away mode
    # When
    # Temperature is below target from preset away
    await common.async_set_preset_mode(hass, "away")
    await hass.async_block_till_done()

    # Then
    # Heater should be on
    assert hass.states.get(heater_switch).state == STATE_ON

    # When
    # Floor temperature is above max_floor_temp from preset away
    setup_floor_sensor(hass, 26)
    await hass.async_block_till_done()

    # Then
    # Heater should be off
    assert hass.states.get(heater_switch).state == STATE_OFF

    # When
    # Floor temperature is within range from preset away
    setup_floor_sensor(hass, 20)
    await hass.async_block_till_done()

    # Then
    # Heater should be on
    assert hass.states.get(heater_switch).state == STATE_ON

    # When
    # Floor temperature reaches max_floor_temp from preset away
    setup_floor_sensor(hass, 25)
    await hass.async_block_till_done()

    # Then
    # Heater should be off
    assert hass.states.get(heater_switch).state == STATE_OFF

    # When
    # Floor temperature is within range from preset away
    setup_floor_sensor(hass, 20)
    await hass.async_block_till_done()

    # Then
    # Heater should be on
    assert hass.states.get(heater_switch).state == STATE_ON

    # When
    # No preset mode
    await common.async_set_preset_mode(hass, "none")
    # Temperature is below target
    # Floor temperature is above min_floor_temp
    setup_sensor(hass, 18.6)
    setup_floor_sensor(hass, 10)
    await common.async_set_temperature(hass, 18)
    await hass.async_block_till_done()

    # Then
    # Heater should be off
    assert hass.states.get(heater_switch).state == STATE_OFF

    # When
    # Temperature is below target
    setup_sensor(hass, 17)
    await hass.async_block_till_done()

    # Then
    # Heater should be on
    assert hass.states.get(heater_switch).state == STATE_ON

    # When
    # Floor temperature reaches max_floor_temp
    setup_floor_sensor(hass, 28)
    await hass.async_block_till_done()

    # Then
    # Heater should be off
    assert hass.states.get(heater_switch).state == STATE_OFF

    # When
    # Floor temperature is below max_floor_temp
    setup_floor_sensor(hass, 26)
    await hass.async_block_till_done()

    # Then
    # Heater should be on
    assert hass.states.get(heater_switch).state == STATE_ON

    # When
    # Temperature reaches target
    setup_sensor(hass, 22)
    await hass.async_block_till_done()

    # Then
    # Heater should be off
    assert hass.states.get(heater_switch).state == STATE_OFF

    # When
    # Floor temperature is below min_floor_temp
    setup_floor_sensor(hass, 4)
    await hass.async_block_till_done()

    # Then
    # Heater should be on
    assert hass.states.get(heater_switch).state == STATE_ON

    # When
    # Floor temperature is below min_floor_temp
    setup_floor_sensor(hass, 3)
    await hass.async_block_till_done()

    # Then
    # Heater should be on
    assert hass.states.get(heater_switch).state == STATE_ON

    # When
    # Floor temperature reaches min_floor_temp
    setup_floor_sensor(hass, 10)
    await hass.async_block_till_done()

    # Then
    assert hass.states.get(heater_switch).state == STATE_OFF


######################
# HVAC ACTION REASON #
######################


async def test_hvac_action_reason_default(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    """Test if action reason is set."""
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get(ATTR_HVAC_ACTION_REASON) == HVACActionReason.NONE


async def test_hvac_action_reason_service(
    hass: HomeAssistant, setup_comp_heat  # noqa: F811
) -> None:
    state = hass.states.get(common.ENTITY)
    assert state.attributes.get(ATTR_HVAC_ACTION_REASON) == HVACActionReason.NONE

    signal_output_call = common.async_mock_signal(
        hass, SET_HVAC_ACTION_REASON_SIGNAL.format(common.ENTITY)
    )

    await common.async_set_hvac_action_reason(
        hass, common.ENTITY, HVACActionReason.SCHEDULE
    )
    await hass.async_block_till_done()

    state = hass.states.get(common.ENTITY)
    assert len(signal_output_call) == 1
    assert (
        state.attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReasonExternal.SCHEDULE
    )


async def test_heater_mode_floor_temp_hvac_action_reason(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Test thermostat heater switch with floor temp in heating mode."""
    heater_switch = "input_boolean.test"
    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "temp", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {
                    "name": "floor_temp",
                    "initial": 10,
                    "min": 0,
                    "max": 40,
                    "step": 1,
                }
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "floor_sensor": common.ENT_FLOOR_SENSOR,
                "min_floor_temp": 5,
                "max_floor_temp": 28,
                "cold_tolerance": COLD_TOLERANCE,
                "hot_tolerance": HOT_TOLERANCE,
            }
        },
    )
    await hass.async_block_till_done()

    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.NONE
    )

    setup_sensor(hass, 18.6)
    setup_floor_sensor(hass, 10)
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 18)
    await hass.async_block_till_done()
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.TARGET_TEMP_REACHED
    )

    setup_sensor(hass, 17)
    await hass.async_block_till_done()
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.TARGET_TEMP_NOT_REACHED
    )

    setup_floor_sensor(hass, 28)
    await hass.async_block_till_done()
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.OVERHEAT
    )

    setup_floor_sensor(hass, 26)
    await hass.async_block_till_done()
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.TARGET_TEMP_NOT_REACHED
    )

    setup_sensor(hass, 22)
    await hass.async_block_till_done()
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.TARGET_TEMP_REACHED
    )

    setup_floor_sensor(hass, 4)
    await hass.async_block_till_done()
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.LIMIT
    )

    setup_floor_sensor(hass, 3)
    await hass.async_block_till_done()
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.LIMIT
    )

    setup_floor_sensor(hass, 10)
    await hass.async_block_till_done()
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.TARGET_TEMP_REACHED
    )


FLOOR_HEATER = "input_boolean.test"
SECONDARY_HEATER = "input_boolean.secondary"


def _floor_heater_config(**extra) -> dict:
    """Heater with floor sensor and max_floor_temp 28."""
    return {
        "platform": DOMAIN,
        "name": "test",
        "heater": FLOOR_HEATER,
        "target_sensor": common.ENT_SENSOR,
        "floor_sensor": common.ENT_FLOOR_SENSOR,
        "max_floor_temp": 28,
        "cold_tolerance": COLD_TOLERANCE,
        "hot_tolerance": HOT_TOLERANCE,
        **extra,
    }


async def _setup_floor_heater(hass: HomeAssistant, **extra) -> str:
    """Floor heater in HEAT mode with a window opening (and a spare secondary)."""
    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"test": None, "window": None, "secondary": None}},
    )
    config = _floor_heater_config(
        initial_hvac_mode=HVACMode.HEAT, openings=["input_boolean.window"], **extra
    )
    assert await async_setup_component(hass, CLIMATE, {"climate": config})
    await hass.async_block_till_done()
    return FLOOR_HEATER


async def _setup_aux_floor_heater(hass: HomeAssistant, timeout: int = 10):
    """Floor heater + secondary heater with comfort floor configured."""
    heater = await _setup_floor_heater(
        hass,
        secondary_heater=SECONDARY_HEATER,
        secondary_heater_timeout={"seconds": timeout},
        **COMFORT_FLOOR,
    )
    return heater, SECONDARY_HEATER


COMFORT_FLOOR = {"comfort_floor_temp": 24, "comfort_floor_max_air_overshoot": 1.0}


async def test_heater_mode_comfort_floor_heats_past_air_target(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Comfort floor keeps heating after the room target, up to the overshoot."""
    heater_switch = await _setup_floor_heater(hass, **COMFORT_FLOOR)
    setup_sensor(hass, 20.6)
    setup_floor_sensor(hass, 20)
    await common.async_set_temperature(hass, 20)
    await hass.async_block_till_done()

    # room above target + hot tolerance, floor below comfort: heat from off
    assert hass.states.get(heater_switch).state == STATE_ON
    assert common.get_hvac_action_reason(hass) == HVACActionReason.COMFORT_FLOOR

    setup_sensor(hass, 20.9)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON
    assert common.get_hvac_action_reason(hass) == HVACActionReason.COMFORT_FLOOR

    # room reaches target + overshoot: stop
    setup_sensor(hass, 21)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF
    assert common.get_hvac_action_reason(hass) == HVACActionReason.TARGET_TEMP_REACHED


async def test_heater_mode_comfort_floor_stops_when_floor_comfortable(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    heater_switch = await _setup_floor_heater(hass, **COMFORT_FLOOR)
    setup_sensor(hass, 20.6)
    setup_floor_sensor(hass, 20)
    await common.async_set_temperature(hass, 20)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_floor_sensor(hass, 24.5)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF
    assert common.get_hvac_action_reason(hass) == HVACActionReason.TARGET_TEMP_REACHED


async def test_heater_mode_max_floor_temp_wins_over_comfort_floor(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    # A preset can lower max_floor_temp below comfort_floor_temp (only the
    # global max is validated); the safety limit must still win.
    heater_switch = await _setup_floor_heater(
        hass, **COMFORT_FLOOR, away={"temperature": 20, "max_floor_temp": 22}
    )
    setup_sensor(hass, 20.6)
    setup_floor_sensor(hass, 20)
    await common.async_set_temperature(hass, 20)
    await common.async_set_preset_mode(hass, "away")
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_floor_sensor(hass, 22)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF
    assert common.get_hvac_action_reason(hass) == HVACActionReason.OVERHEAT

    # still hot: comfort must not turn it back on
    setup_sensor(hass, 20.4)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF


async def test_heater_mode_opening_wins_over_comfort_floor(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    heater_switch = await _setup_floor_heater(hass, **COMFORT_FLOOR)
    setup_sensor(hass, 20.6)
    setup_floor_sensor(hass, 20)
    await common.async_set_temperature(hass, 20)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_boolean(hass, "input_boolean.window", "open")
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF
    assert common.get_hvac_action_reason(hass) == HVACActionReason.OPENING


async def test_heater_mode_floor_tolerance_prevents_cycling_at_max(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    heater_switch = await _setup_floor_heater(hass, floor_tolerance=0.5)
    setup_sensor(hass, 18)
    setup_floor_sensor(hass, 26)
    await common.async_set_temperature(hass, 22)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_floor_sensor(hass, 28)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF
    assert common.get_hvac_action_reason(hass) == HVACActionReason.OVERHEAT

    # within tolerance of the limit: stays off (no cycling)
    setup_floor_sensor(hass, 27.8)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_floor_sensor(hass, 27.4)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON


# aux heater check timer is scheduled on turn-on
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_heater_mode_aux_heater_comfort_floor(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Heater + secondary heater: comfort floor turns the heater on from off."""
    heater_switch, secondary_heater_switch = await _setup_aux_floor_heater(hass)

    setup_sensor(hass, 20.6)
    setup_floor_sensor(hass, 20)
    await common.async_set_temperature(hass, 20)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF
    assert common.get_hvac_action_reason(hass) == HVACActionReason.COMFORT_FLOOR

    setup_sensor(hass, 21)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_heater_mode_aux_heater_not_used_for_comfort_floor(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Comfort floor alone never starts or keeps the secondary heater (#647)."""
    timeout = 10
    heater_switch, secondary_heater_switch = await _setup_aux_floor_heater(
        hass, timeout
    )

    def heater_states():
        return (
            hass.states.get(heater_switch).state,
            hass.states.get(secondary_heater_switch).state,
        )

    async def tick(seconds):
        freezer.tick(timedelta(seconds=seconds))
        common.async_fire_time_changed(hass)
        await hass.async_block_till_done()

    # Room cold: first stage, then the secondary after the timeout.
    setup_sensor(hass, 18)
    setup_floor_sensor(hass, 20)
    await common.async_set_temperature(hass, 20)
    await hass.async_block_till_done()
    await tick(timeout + 5)
    assert heater_states() == (STATE_OFF, STATE_ON)

    # Room reaches target, floor still cold: back to the first stage only.
    setup_sensor(hass, 20.5)
    await hass.async_block_till_done()
    assert heater_states() == (STATE_ON, STATE_OFF)
    assert common.get_hvac_action_reason(hass) == HVACActionReason.COMFORT_FLOOR

    # A long comfort-only run never escalates.
    await tick(timeout + 5)
    assert heater_states() == (STATE_ON, STATE_OFF)

    # Floor comfortable: everything off.
    setup_floor_sensor(hass, 25)
    await hass.async_block_till_done()
    assert heater_states() == (STATE_OFF, STATE_OFF)

    # Secondary already ran today, yet a comfort-only start uses the first stage.
    setup_floor_sensor(hass, 20)
    await hass.async_block_till_done()
    assert heater_states() == (STATE_ON, STATE_OFF)
    assert common.get_hvac_action_reason(hass) == HVACActionReason.COMFORT_FLOOR


async def test_heater_mode_floor_limits_without_new_keys_unchanged(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """YAML with only floor_sensor/min/max: plain <=/>= limits, no hysteresis."""
    heater_switch = await _setup_floor_heater(hass, min_floor_temp=5)
    setup_sensor(hass, 18)
    setup_floor_sensor(hass, 20)
    await common.async_set_temperature(hass, 22)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_floor_sensor(hass, 28)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_floor_sensor(hass, 27.9)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    # room warm: only the min limit can force the heater on
    setup_sensor(hass, 25)
    setup_floor_sensor(hass, 10)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_floor_sensor(hass, 5)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON
    assert common.get_hvac_action_reason(hass) == HVACActionReason.LIMIT

    setup_floor_sensor(hass, 5.1)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF


async def test_heater_mode_floor_tolerance_holds_min_forced_on(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Min limit forces the heater on until the floor passes min + tolerance."""
    heater_switch = await _setup_floor_heater(
        hass, min_floor_temp=5, floor_tolerance=0.5
    )
    setup_sensor(hass, 25)
    setup_floor_sensor(hass, 10)
    await common.async_set_temperature(hass, 22)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_floor_sensor(hass, 5)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    for held in (5.4, 5.5):
        setup_floor_sensor(hass, held)
        await hass.async_block_till_done()
        assert hass.states.get(heater_switch).state == STATE_ON

    setup_floor_sensor(hass, 5.6)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF


async def test_heater_mode_floor_tolerance_holds_comfort_floor(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Comfort demand releases only once the floor passes comfort + tolerance."""
    heater_switch = await _setup_floor_heater(
        hass, floor_tolerance=0.5, **COMFORT_FLOOR
    )
    setup_sensor(hass, 20.6)
    setup_floor_sensor(hass, 23)
    await common.async_set_temperature(hass, 20)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_floor_sensor(hass, 24.4)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_floor_sensor(hass, 24.6)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    # back inside the band: stays released until it falls to the threshold
    setup_floor_sensor(hass, 24.2)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_floor_sensor(hass, 24)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON


# the control interval timer outlives the ticking clock
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_heater_mode_min_cycle_beats_comfort_floor(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Comfort start/stop wait for min_cycle_duration like any goal change."""
    heater_switch = await _setup_floor_heater(
        hass, min_cycle_duration=timedelta(seconds=15), **COMFORT_FLOOR
    )
    setup_sensor(hass, 20.6)
    setup_floor_sensor(hass, 25)
    await common.async_set_temperature(hass, 20)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    # floor turns uncomfortable right after the heater was last off
    setup_floor_sensor(hass, 22)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    freezer.tick(timedelta(seconds=16))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()
    setup_floor_sensor(hass, 21.9)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    # comfort ends inside the min cycle: keeps running
    setup_floor_sensor(hass, 25)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    freezer.tick(timedelta(seconds=16))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()
    setup_floor_sensor(hass, 25.1)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF


async def test_heater_mode_preset_floor_limit_change_starts_unlatched(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """A preset that changes max_floor_temp does not inherit the old latch."""
    heater_switch = await _setup_floor_heater(
        hass,
        floor_tolerance=0.5,
        away={"temperature": 25, "max_floor_temp": 30},
    )
    setup_sensor(hass, 18)
    setup_floor_sensor(hass, 26)
    await common.async_set_temperature(hass, 22)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_floor_sensor(hass, 28)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    # inside the band of the latched 28 limit: still hot
    setup_floor_sensor(hass, 27.8)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF

    await common.async_set_preset_mode(hass, "away")
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    # back to the 28 limit: fresh, so 27.8 is below it and not hot
    await common.async_set_preset_mode(hass, PRESET_NONE)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON


async def _restart_with_restored_state(hass, attributes, **extra) -> str:
    common.mock_restore_cache(
        hass, (State("climate.test_thermostat", HVACMode.HEAT, attributes),)
    )
    hass.set_state(CoreState.starting)
    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )
    await hass.async_block_till_done()
    config = _floor_heater_config(name="test_thermostat", **extra)
    assert await async_setup_component(hass, CLIMATE, {"climate": config})
    await hass.async_block_till_done()
    hass.set_state(CoreState.running)
    return FLOOR_HEATER


async def test_restore_old_state_applies_comfort_floor_from_config(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """State saved before the new options existed restores; config drives comfort."""
    setup_sensor(hass, 20.6)
    setup_floor_sensor(hass, 20)
    heater_switch = await _restart_with_restored_state(
        hass, {ATTR_TEMPERATURE: "20", ATTR_PRESET_MODE: PRESET_NONE}, **COMFORT_FLOOR
    )
    state = hass.states.get("climate.test_thermostat")
    assert state.state == HVACMode.HEAT
    assert state.attributes[ATTR_TEMPERATURE] == 20

    setup_sensor(hass, 20.7)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON
    assert common.get_hvac_action_reason(hass, "climate.test_thermostat") == (
        HVACActionReason.COMFORT_FLOOR
    )


async def test_restore_starts_floor_limits_unlatched(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """After a restart, a floor inside the tolerance band below max may heat."""
    setup_sensor(hass, 18)
    setup_floor_sensor(hass, 27.8)
    heater_switch = await _restart_with_restored_state(
        hass,
        {ATTR_TEMPERATURE: "22", ATTR_PRESET_MODE: PRESET_NONE},
        floor_tolerance=0.5,
    )
    setup_sensor(hass, 17.9)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON


# aux heater check timer is scheduled on turn-on
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_heater_mode_aux_heater_comfort_floor_keeps_running(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Heater + secondary: comfort keeps the running heater past the air target."""
    heater_switch, secondary_heater_switch = await _setup_aux_floor_heater(hass)

    setup_sensor(hass, 18)
    setup_floor_sensor(hass, 20)
    await common.async_set_temperature(hass, 20)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    # air passes target + hot tolerance while the floor is still cold
    for air in (20.6, 20.9):
        setup_sensor(hass, air)
        await hass.async_block_till_done()
        assert hass.states.get(heater_switch).state == STATE_ON
        assert common.get_hvac_action_reason(hass) == HVACActionReason.COMFORT_FLOOR

    setup_floor_sensor(hass, 25)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF


async def test_heater_mode_opening_hvac_action_reason(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Test thermostat cooler switch in cooling mode."""
    heater_switch = "input_boolean.test"
    opening_1 = "input_boolean.opening_1"
    opening_2 = "input_boolean.opening_2"

    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"test": None, "opening_1": None, "opening_2": None}},
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "openings": [
                    opening_1,
                    {
                        "entity_id": opening_2,
                        "timeout": {"seconds": 5},
                        "closing_timeout": {"seconds": 3},
                    },
                ],
            }
        },
    )
    await hass.async_block_till_done()
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.NONE
    )

    setup_sensor(hass, 18)
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()
    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.TARGET_TEMP_NOT_REACHED
    )

    setup_boolean(hass, opening_1, "open")
    await hass.async_block_till_done()

    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.OPENING
    )

    setup_boolean(hass, opening_1, "closed")
    await hass.async_block_till_done()

    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.TARGET_TEMP_NOT_REACHED
    )

    setup_boolean(hass, opening_2, "open")
    await hass.async_block_till_done()

    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.TARGET_TEMP_NOT_REACHED
    )

    # wait 5 seconds
    freezer.tick(timedelta(seconds=6))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.OPENING
    )

    setup_boolean(hass, opening_2, "closed")
    await hass.async_block_till_done()

    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.OPENING
    )

    # wait openings
    freezer.tick(timedelta(seconds=4))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert (
        hass.states.get(common.ENTITY).attributes.get(ATTR_HVAC_ACTION_REASON)
        == HVACActionReason.TARGET_TEMP_NOT_REACHED
    )


############
# OPENINGS #
############


@pytest.mark.parametrize(
    ["duration", "result_state"],
    [
        (timedelta(seconds=10), STATE_ON),
        (timedelta(seconds=30), STATE_OFF),
    ],
)
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_heater_mode_cycle(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    duration,
    result_state,
    setup_comp_1,  # noqa: F811
) -> None:
    """Test thermostat heater switch in heating mode with min_cycle_duration."""
    heater_switch = "input_boolean.test"
    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "min_cycle_duration": timedelta(seconds=15),
            }
        },
    )
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_sensor(hass, 18)
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    freezer.tick(duration)
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    setup_sensor(hass, 24)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == result_state


async def test_heater_mode_opening(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Test thermostat cooler switch in cooling mode."""
    heater_switch = "input_boolean.test"
    opening_1 = "input_boolean.opening_1"
    opening_2 = "input_boolean.opening_2"

    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"test": None, "opening_1": None, "opening_2": None}},
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "openings": [
                    opening_1,
                    {
                        "entity_id": opening_2,
                        "timeout": {"seconds": 5},
                        "closing_timeout": {"seconds": 3},
                    },
                ],
            }
        },
    )
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_sensor(hass, 18)
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    setup_boolean(hass, opening_1, "open")
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_boolean(hass, opening_1, "closed")
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON

    setup_boolean(hass, opening_2, "open")
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON

    # wait 5 seconds
    freezer.tick(timedelta(seconds=6))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_boolean(hass, opening_2, "closed")
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF

    # wait openings
    freezer.tick(timedelta(seconds=4))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON


def _mock_restore_cache(hass, temperature=20, hvac_mode=HVACMode.OFF):
    common.mock_restore_cache(
        hass,
        (
            State(
                common.ENTITY,
                hvac_mode,
                {ATTR_TEMPERATURE: str(temperature), ATTR_PRESET_MODE: PRESET_AWAY},
            ),
        ),
    )


@pytest.mark.parametrize(
    ["hvac_mode", "oepning_scope", "switch_state"],
    [
        ([HVACMode.HEAT, ["all"], STATE_OFF]),
        ([HVACMode.HEAT, [HVACMode.HEAT], STATE_OFF]),
        ([HVACMode.HEAT, [HVACMode.FAN_ONLY], STATE_ON]),
    ],
)
async def test_heater_mode_opening_scope(
    hass: HomeAssistant,
    hvac_mode,
    oepning_scope,
    switch_state,
    setup_comp_1,  # noqa: F811
) -> None:
    """Test thermostat cooler switch in cooling mode."""
    heater_switch = "input_boolean.test"

    opening_1 = "input_boolean.opening_1"

    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {
            "input_boolean": {
                "test": None,
                "opening_1": None,
            }
        },
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": hvac_mode,
                "openings": [
                    opening_1,
                ],
                "openings_scope": oepning_scope,
            }
        },
    )
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF

    setup_sensor(hass, 23)
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 24)
    await hass.async_block_till_done()
    assert (
        hass.states.get(heater_switch).state == STATE_ON
        if hvac_mode == HVACMode.HEAT
        else STATE_OFF
    )

    setup_boolean(hass, opening_1, STATE_OPEN)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == switch_state

    setup_boolean(hass, opening_1, STATE_CLOSED)
    await hass.async_block_till_done()

    assert (
        hass.states.get(heater_switch).state == STATE_ON
        if hvac_mode == HVACMode.HEAT
        else STATE_OFF
    )


################################################
# FUNCTIONAL TESTS - TOLERANCE CONFIGURATIONS #
################################################


async def test_legacy_config_heat_mode_behaves_identically(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Test legacy config in HEAT mode behaves identically.

    This test verifies backward compatibility - configurations using only
    cold_tolerance and hot_tolerance (no heat_tolerance) should work
    correctly in HEAT mode.
    """
    heater_switch = "input_boolean.test"

    assert await async_setup_component(
        hass, input_boolean.DOMAIN, {"input_boolean": {"test": None}}
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    # Configure with ONLY cold_tolerance=0.5, hot_tolerance=0.5 (NO heat_tolerance)
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "cold_tolerance": 0.5,
                "hot_tolerance": 0.5,
            }
        },
    )
    await hass.async_block_till_done()

    # Set target to 20°C
    await common.async_set_temperature(hass, 20)
    await hass.async_block_till_done()

    # Set current to 19.4°C
    # Should activate heater (19.4 <= 20 - 0.5 = 19.5)
    setup_sensor(hass, 19.4)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON

    # Verify heating uses legacy tolerances
    # At 20.6°C, heater should deactivate (20.6 >= 20 + 0.5 = 20.5)
    setup_sensor(hass, 20.6)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF


async def test_aux_heater_turns_off_with_primary_at_target_non_dual(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Test that secondary heater turns off at target+tolerance in non-dual mode.

    Issue #533: In non-dual mode, the primary heater is turned off when the aux
    heater activates. When temperature reaches target + tolerance, the aux heater
    should turn off. This verifies the aux doesn't overshoot beyond tolerance.
    """
    secondaty_heater_timeout = 10
    heater_switch = "input_boolean.heater_switch"
    secondary_heater_switch = "input_boolean.secondary_heater_switch"

    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"heater_switch": None, "secondary_heater_switch": None}},
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {
                    "name": "test",
                    "initial": 10,
                    "min": 0,
                    "max": 40,
                    "step": 1,
                }
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "secondary_heater": secondary_heater_switch,
                "secondary_heater_timeout": {"seconds": secondaty_heater_timeout},
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "cold_tolerance": 0.5,
                "hot_tolerance": 0.5,
            }
        },
    )
    await hass.async_block_till_done()

    # Start heating
    setup_sensor(hass, 18)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF

    # Wait for aux heater timeout - aux turns on, heater turns off (non-dual)
    freezer.tick(timedelta(seconds=secondaty_heater_timeout + 5))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # Temperature reaches target but NOT target + tolerance
    # At 23.0°C with target=23 and hot_tolerance=0.5:
    # is_too_hot = 23.0 >= 23.5 → False
    # The aux heater should stay on (within tolerance band)
    setup_sensor(hass, 23)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # Temperature reaches target + tolerance (23.5)
    # is_too_hot = 23.5 >= 23.5 → True → aux should turn off
    setup_sensor(hass, 23.5)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF


async def test_aux_heater_dual_mode_both_turn_off_together(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Test that both heaters turn off together in dual mode (issue #533).

    In dual mode, both the primary and secondary heaters run simultaneously.
    When temperature reaches target + tolerance, BOTH should turn off at the same
    control cycle. The secondary heater should NOT stay on after the primary turns off.
    """
    secondaty_heater_timeout = 10
    heater_switch = "input_boolean.heater_switch"
    secondary_heater_switch = "input_boolean.secondary_heater_switch"

    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"heater_switch": None, "secondary_heater_switch": None}},
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {
                    "name": "test",
                    "initial": 10,
                    "min": 0,
                    "max": 40,
                    "step": 1,
                }
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "secondary_heater": secondary_heater_switch,
                "secondary_heater_timeout": {"seconds": secondaty_heater_timeout},
                "secondary_heater_dual_mode": True,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "cold_tolerance": 0.5,
                "hot_tolerance": 0.5,
            }
        },
    )
    await hass.async_block_till_done()

    # Start heating
    setup_sensor(hass, 18)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF

    # Wait for aux timeout - in dual mode both should be on
    freezer.tick(timedelta(seconds=secondaty_heater_timeout + 5))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # Temperature reaches target but NOT target + tolerance (23.2 < 23.5)
    # Both heaters should stay on (within tolerance band)
    setup_sensor(hass, 23.2)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # Temperature reaches target + tolerance (23.5)
    # BOTH heaters should turn off together
    setup_sensor(hass, 23.5)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF


async def test_aux_heater_dual_mode_secondary_not_left_on(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Test secondary heater is not left on if primary turns off first (issue #533).

    This is the exact edge case from the bug report: in dual mode, if the primary
    heater turns off (e.g., via the else branch delegating to heater_device),
    the secondary heater should also turn off in the same or next control cycle.

    The else branch in _async_control_devices_when_on only controls the primary
    heater device. If it turns off, the secondary must also be turned off.
    """
    secondaty_heater_timeout = 10
    heater_switch = "input_boolean.heater_switch"
    secondary_heater_switch = "input_boolean.secondary_heater_switch"

    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"heater_switch": None, "secondary_heater_switch": None}},
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {
                    "name": "test",
                    "initial": 10,
                    "min": 0,
                    "max": 40,
                    "step": 1,
                }
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "secondary_heater": secondary_heater_switch,
                "secondary_heater_timeout": {"seconds": secondaty_heater_timeout},
                "secondary_heater_dual_mode": True,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "cold_tolerance": 0.5,
                "hot_tolerance": 0.5,
            }
        },
    )
    await hass.async_block_till_done()

    # Start heating
    setup_sensor(hass, 18)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON

    # Wait for aux timeout - in dual mode both should be on
    freezer.tick(timedelta(seconds=secondaty_heater_timeout + 5))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # Simulate reaching exactly at target + tolerance boundary
    setup_sensor(hass, 23.5)
    await hass.async_block_till_done()

    # Both must be off - secondary must NOT be left on
    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF

    # Verify they come back together when temp drops below cold tolerance
    setup_sensor(hass, 22.4)
    await hass.async_block_till_done()

    # too_cold: 22.4 <= 23 - 0.5 = 22.5 → True
    # aux has already ran today so aux should turn on directly
    assert hass.states.get(secondary_heater_switch).state == STATE_ON


async def test_aux_heater_dual_mode_heat_cool_mode_both_stay_on(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Test aux heater turns off with primary in HEAT_COOL mode (issue #533).

    In HEAT_COOL mode with heater+cooler+secondary_heater in dual mode:
    1. HeaterCoolerDevice wraps HeaterAUXHeaterDevice + CoolerDevice
    2. When mode is HEAT_COOL, HeaterCoolerDevice sets heater_device.hvac_mode=HEAT
    3. MultiHvacDevice propagates mode to children via set_sub_devices_hvac_mode
    4. The inner HeaterDevice gets the correct HEAT mode

    When temperature rises above target_temp_low in the else branch of
    _async_control_devices_when_on(), the primary heater turns off and
    the aux heater follows.
    """
    secondary_heater_timeout = 10
    heater_switch = "input_boolean.heater_switch"
    cooler_switch = "input_boolean.cooler_switch"
    secondary_heater_switch = "input_boolean.secondary_heater_switch"

    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {
            "input_boolean": {
                "heater_switch": None,
                "cooler_switch": None,
                "secondary_heater_switch": None,
            }
        },
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {
                    "name": "test",
                    "initial": 10,
                    "min": 0,
                    "max": 40,
                    "step": 1,
                }
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "cooler": cooler_switch,
                "secondary_heater": secondary_heater_switch,
                "secondary_heater_timeout": {"seconds": secondary_heater_timeout},
                "secondary_heater_dual_mode": True,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.OFF,
                "target_temp_low": 23,
                "target_temp_high": 28,
                "cold_tolerance": 0.5,
                "hot_tolerance": 0.5,
            }
        },
    )
    await hass.async_block_till_done()

    # Switch to HEAT_COOL range mode, then set cold sensor → heating starts
    await common.async_set_hvac_mode(hass, HVACMode.HEAT_COOL)
    await hass.async_block_till_done()

    setup_sensor(hass, 18)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(cooler_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF

    # Wait for aux heater timeout → both heaters should be ON (dual mode)
    freezer.tick(timedelta(seconds=secondary_heater_timeout + 5))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # Temperature at 23.2: above target_temp_low (23) but below target + hot_tolerance (23.5)
    # Fix for issue #506: heater should STAY ON because tolerance provides hysteresis
    setup_sensor(hass, 23.2)
    await hass.async_block_till_done()

    # Both heaters stay ON: 23.2 < 23.0 + 0.5 (target_low + hot_tolerance)
    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # Temperature reaches 23.5: target_temp_low + hot_tolerance → both heaters turn OFF
    setup_sensor(hass, 23.5)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF


async def test_heater_cooler_with_fan_keeps_fan_running_while_heating(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """fan_on_with_heater must work when a cooler is configured too.

    Regression test for issue #637: with heater + cooler + fan and
    ``fan_on_with_heater`` enabled, the fan never ran in HEAT. The factory only
    wrapped the heater in HeaterFanDevice on the heater-only path, and the
    cooler's wrapper - which shares the same fan device - turned the fan back
    off on every control cycle.
    """
    from . import setup_switch_dual

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "cold_tolerance": 2,
                "hot_tolerance": 4,
                "heater": common.ENT_SWITCH,
                "cooler": common.ENT_COOLER,
                "fan": common.ENT_FAN,
                "fan_on_with_ac": True,
                "fan_on_with_heater": True,
                "heat_cool_mode": False,
                "target_sensor": common.ENT_SENSOR,
            }
        },
    )
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 26)
    setup_sensor(hass, 23)  # below target -> should heat

    # Heater running (mocked services never flip state themselves)
    calls = setup_switch_dual(hass, common.ENT_FAN, True, False)

    await common.async_set_hvac_mode(hass, HVACMode.HEAT)
    await hass.async_block_till_done()

    heater_off = [
        c
        for c in calls
        if c.service == SERVICE_TURN_OFF
        and c.data.get("entity_id") == common.ENT_SWITCH
    ]
    fan_on = [
        c
        for c in calls
        if c.service == SERVICE_TURN_ON and c.data.get("entity_id") == common.ENT_FAN
    ]
    fan_off = [
        c
        for c in calls
        if c.service == SERVICE_TURN_OFF and c.data.get("entity_id") == common.ENT_FAN
    ]
    assert len(heater_off) == 0, f"heater should keep heating, got: {calls}"
    assert len(fan_on) >= 1, f"fan should run while heating, got: {calls}"
    assert len(fan_off) == 0, f"fan must not be turned off while heating, got: {calls}"


async def test_heater_cooler_with_fan_does_not_turn_off_running_fan(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """The cooler's wrapper must not switch off the fan the heater is using.

    Second half of issue #637: heater and cooler each wrap the *same* fan
    device, so on every control cycle the cooler wrapper - which does not
    handle HEAT - saw the running fan as its own and turned it off again.
    """
    from . import setup_switch_dual

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "cold_tolerance": 2,
                "hot_tolerance": 4,
                "heater": common.ENT_SWITCH,
                "cooler": common.ENT_COOLER,
                "fan": common.ENT_FAN,
                "fan_on_with_ac": True,
                "fan_on_with_heater": True,
                "heat_cool_mode": False,
                "target_sensor": common.ENT_SENSOR,
            }
        },
    )
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 26)
    setup_sensor(hass, 23)
    await common.async_set_hvac_mode(hass, HVACMode.HEAT)
    await hass.async_block_till_done()

    # Heater and fan are genuinely running, as they would be on real hardware
    calls = setup_switch_dual(hass, common.ENT_FAN, True, True)
    await hass.async_block_till_done()

    # A routine temperature update while still below target
    setup_sensor(hass, 24)
    await hass.async_block_till_done()

    fan_off = [
        c
        for c in calls
        if c.service == SERVICE_TURN_OFF and c.data.get("entity_id") == common.ENT_FAN
    ]
    assert len(fan_off) == 0, f"running fan must not be switched off, got: {calls}"


async def test_heater_cooler_with_fan_off_with_heater_keeps_legacy_behavior(
    hass: HomeAssistant, setup_comp_1  # noqa: F811
) -> None:
    """Without ``fan_on_with_heater`` a heater+cooler+fan config is unchanged.

    Gating guard for #637: the heater only takes the fan over when the user
    opted in, otherwise the fan stays with the cooler as before.
    """
    from . import setup_switch_dual

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "cold_tolerance": 2,
                "hot_tolerance": 4,
                "heater": common.ENT_SWITCH,
                "cooler": common.ENT_COOLER,
                "fan": common.ENT_FAN,
                "heat_cool_mode": False,
                "target_sensor": common.ENT_SENSOR,
            }
        },
    )
    await hass.async_block_till_done()

    await common.async_set_temperature(hass, 26)
    setup_sensor(hass, 23)

    calls = setup_switch_dual(hass, common.ENT_FAN, False, False)

    await common.async_set_hvac_mode(hass, HVACMode.HEAT)
    await hass.async_block_till_done()

    fan_on = [
        c
        for c in calls
        if c.service == SERVICE_TURN_ON and c.data.get("entity_id") == common.ENT_FAN
    ]
    assert len(fan_on) == 0, f"fan must stay off without opt-in, got: {calls}"


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_heater_valve_min_cycle_no_keep_alive(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Valve heater with min_cycle_duration (no keep_alive) opens, then closes (#663)."""
    hass.config.units = METRIC_SYSTEM
    calls = setup_valve(hass, False)
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": common.ENT_VALVE,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "min_cycle_duration": timedelta(seconds=15),
            }
        },
    )
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=20))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    setup_sensor(hass, 18)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()
    assert [c.service for c in calls] == [SERVICE_OPEN_VALVE]

    # valve reports open; wait out min_cycle, then reach the opposite side
    calls.clear()
    hass.states.async_set(
        common.ENT_VALVE, STATE_OPEN, dict(hass.states.get(common.ENT_VALVE).attributes)
    )
    freezer.tick(timedelta(seconds=20))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    setup_sensor(hass, 24)
    await hass.async_block_till_done()
    assert SERVICE_CLOSE_VALVE in [c.service for c in calls]


@pytest.mark.parametrize("ac_mode", [False, True])
@pytest.mark.parametrize("is_valve", [False, True])
@pytest.mark.parametrize("starts_on", [True, False])
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_keep_alive_respects_min_cycle(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    setup_comp_1,  # noqa: F811
    starts_on,
    is_valve,
    ac_mode,
) -> None:
    """keep_alive + min_cycle_duration: ticks re-send state, never switch early (#668).

    Covers heater and cooler (ac_mode), switch and valve.
    """
    hass.config.units = METRIC_SYSTEM
    entity = common.ENT_VALVE if is_valve else common.ENT_SWITCH
    config = {
        "platform": DOMAIN,
        "name": "test",
        "heater": entity,
        "target_sensor": common.ENT_SENSOR,
        "initial_hvac_mode": HVACMode.COOL if ac_mode else HVACMode.HEAT,
        "keep_alive": timedelta(seconds=20),
        "min_cycle_duration": timedelta(seconds=60),
    }
    if ac_mode:
        config["ac_mode"] = True
    assert await async_setup_component(hass, CLIMATE, {"climate": config})
    await hass.async_block_till_done()

    calls = setup_valve(hass, starts_on) if is_valve else setup_switch(hass, starts_on)
    on_service = SERVICE_OPEN_VALVE if is_valve else SERVICE_TURN_ON
    off_service = SERVICE_CLOSE_VALVE if is_valve else SERVICE_TURN_OFF

    # starts_on: goal reached, wants to turn off; else goal not reached, wants on
    hot = starts_on != ac_mode
    await common.async_set_temperature(hass, 22)
    setup_sensor(hass, 25 if hot else 18)
    await hass.async_block_till_done()
    calls.clear()

    # keep-alive tick inside min cycle: re-send current state, never switch
    freezer.tick(timedelta(seconds=20))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [c.service for c in calls] == ([on_service] if starts_on else [])

    # first tick after min cycle may switch
    calls.clear()
    freezer.tick(timedelta(seconds=45))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [c.service for c in calls] == [off_service if starts_on else on_service]


@pytest.mark.parametrize("is_valve", [False, True])
@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_keep_alive_off_mode_turns_off_inside_min_cycle(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    setup_comp_1,  # noqa: F811
    is_valve,
) -> None:
    """Off is not a cycle: keep-alive turns off an unexpectedly-on device (#668)."""
    hass.config.units = METRIC_SYSTEM
    entity = common.ENT_VALVE if is_valve else common.ENT_SWITCH
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": entity,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.OFF,
                "keep_alive": timedelta(seconds=20),
                "min_cycle_duration": timedelta(seconds=60),
            }
        },
    )
    await hass.async_block_till_done()

    calls = setup_valve(hass, True) if is_valve else setup_switch(hass, True)
    await hass.async_block_till_done()
    calls.clear()

    freezer.tick(timedelta(seconds=20))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()
    off_service = SERVICE_CLOSE_VALVE if is_valve else SERVICE_TURN_OFF
    assert [c.service for c in calls] == [off_service]


async def test_aux_heater_non_dual_mode_primary_stays_off_on_target_change(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """Primary heater must not restart while the secondary heater has taken over.

    In non-dual mode the primary heater is turned off when the secondary heater
    takes over after the timeout. A later target/preset change re-runs control
    while the secondary is still on; that must not turn the primary back on
    alongside it (both heaters running in non-dual mode).
    """
    secondary_heater_timeout = 10
    heater_switch = "input_boolean.heater_switch"
    secondary_heater_switch = "input_boolean.secondary_heater_switch"

    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"heater_switch": None, "secondary_heater_switch": None}},
    )

    assert await async_setup_component(
        hass,
        input_number.DOMAIN,
        {
            "input_number": {
                "temp": {"name": "test", "initial": 10, "min": 0, "max": 40, "step": 1}
            }
        },
    )

    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "secondary_heater": secondary_heater_switch,
                "secondary_heater_timeout": {"seconds": secondary_heater_timeout},
                "secondary_heater_dual_mode": False,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "cold_tolerance": 0.5,
                "hot_tolerance": 0.5,
            }
        },
    )
    await hass.async_block_till_done()

    setup_sensor(hass, 18)
    await hass.async_block_till_done()
    await common.async_set_temperature(hass, 21)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF

    # Primary times out -> secondary takes over, primary turned off
    freezer.tick(timedelta(seconds=secondary_heater_timeout + 5))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # Target raised (as a preset change would do) while still below target
    await common.async_set_temperature(hass, 23)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # Sensor update while still cold must not restart the primary either
    setup_sensor(hass, 19)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_ON

    # Target reached -> secondary turns off, primary stays off
    setup_sensor(hass, 23.5)
    await hass.async_block_till_done()

    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(secondary_heater_switch).state == STATE_OFF


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_aux_heater_respects_min_cycle(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, setup_comp_1  # noqa: F811
) -> None:
    """min_cycle_duration holds both stages of a heater + aux setup (#669)."""
    heater_switch = "input_boolean.heater_switch"
    aux_switch = "input_boolean.secondary_heater_switch"
    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"heater_switch": None, "secondary_heater_switch": None}},
    )
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "secondary_heater": aux_switch,
                "secondary_heater_timeout": {"seconds": 10},
                "secondary_heater_dual_mode": False,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "min_cycle_duration": timedelta(seconds=120),
            }
        },
    )
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=130))  # both switches past their first cycle
    common.async_fire_time_changed(hass)

    setup_sensor(hass, 18)
    await common.async_set_temperature(hass, 21)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON

    # Timeout hands over to aux, but the primary has not run a full cycle yet
    freezer.tick(timedelta(seconds=15))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(aux_switch).state == STATE_OFF

    # Cycle elapsed: hand-over happens
    freezer.tick(timedelta(seconds=120))
    setup_sensor(hass, 18.5)  # next control pass, like any held change
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(aux_switch).state == STATE_ON

    # Target reached inside the aux's min cycle: aux keeps running
    setup_sensor(hass, 25)
    await hass.async_block_till_done()
    assert hass.states.get(aux_switch).state == STATE_ON

    freezer.tick(timedelta(seconds=130))
    setup_sensor(hass, 25.5)
    await hass.async_block_till_done()
    assert hass.states.get(aux_switch).state == STATE_OFF


@pytest.mark.parametrize("expected_lingering_timers", [True])
@pytest.mark.parametrize("dual_mode", [False, True])
@pytest.mark.parametrize(("reset", "primary_first"), [("day", False), ("cycle", True)])
async def test_aux_heater_reset_next_cycle(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    setup_comp_1,  # noqa: F811
    reset: str,
    primary_first: bool,
    dual_mode: bool,
) -> None:
    """secondary_heater_reset: `cycle` gives the primary the first try again (#699)."""
    heater_switch = "input_boolean.heater_switch"
    aux_switch = "input_boolean.secondary_heater_switch"
    assert await async_setup_component(
        hass,
        input_boolean.DOMAIN,
        {"input_boolean": {"heater_switch": None, "secondary_heater_switch": None}},
    )
    assert await async_setup_component(
        hass,
        CLIMATE,
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test",
                "heater": heater_switch,
                "secondary_heater": aux_switch,
                "secondary_heater_timeout": {"seconds": 10},
                "secondary_heater_dual_mode": dual_mode,
                "secondary_heater_reset": reset,
                "target_sensor": common.ENT_SENSOR,
                "initial_hvac_mode": HVACMode.HEAT,
                "cold_tolerance": 0.5,
                "hot_tolerance": 0.5,
            }
        },
    )
    await hass.async_block_till_done()

    setup_sensor(hass, 18)
    await common.async_set_temperature(hass, 21)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_ON
    assert hass.states.get(aux_switch).state == STATE_OFF

    # Primary falls behind: secondary joins
    freezer.tick(timedelta(seconds=15))
    common.async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(aux_switch).state == STATE_ON

    # Target reached: everything off
    setup_sensor(hass, 22)
    await hass.async_block_till_done()
    assert hass.states.get(heater_switch).state == STATE_OFF
    assert hass.states.get(aux_switch).state == STATE_OFF

    # Next cycle, same day
    setup_sensor(hass, 18)
    await hass.async_block_till_done()
    assert (hass.states.get(aux_switch).state == STATE_OFF) is primary_first
    assert (hass.states.get(heater_switch).state == STATE_ON) is (
        primary_first or dual_mode
    )

    if primary_first:
        # Secondary still joins after the timeout
        freezer.tick(timedelta(seconds=15))
        common.async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert hass.states.get(aux_switch).state == STATE_ON
