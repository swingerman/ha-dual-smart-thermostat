"""Tests for auto-preset selection feature.

This module tests the automatic selection of presets when temperature/humidity
values are manually changed to match existing preset configurations.

Issue: #364 - Auto select thermostat preset when selecting temperature
"""

from homeassistant.components.climate import (
    ATTR_PRESET_MODE,
    ATTR_TARGET_TEMP_HIGH,
    ATTR_TARGET_TEMP_LOW,
    PRESET_AWAY,
    PRESET_COMFORT,
    PRESET_ECO,
    PRESET_HOME,
    PRESET_NONE,
    SERVICE_SET_HUMIDITY,
    SERVICE_SET_TEMPERATURE,
    HVACMode,
)
from homeassistant.components.humidifier import ATTR_HUMIDITY
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.core import CoreState, HomeAssistant, State
from homeassistant.setup import async_setup_component
import pytest

from custom_components.dual_smart_thermostat.const import DOMAIN

from . import common


@pytest.fixture
async def setup_thermostat_with_presets(hass: HomeAssistant) -> None:
    """Set up a thermostat with configured presets."""
    assert await async_setup_component(
        hass,
        "climate",
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test_thermostat",
                "heater": "switch.test_heater",
                "target_sensor": "sensor.test_temperature",
                PRESET_AWAY: {"temperature": 16.0},
                PRESET_HOME: {"temperature": 21.0},
                PRESET_ECO: {"temperature": 18.0},
                PRESET_COMFORT: {"temperature": 23.0},
            }
        },
    )
    await hass.async_block_till_done()


@pytest.fixture
async def setup_thermostat_with_range_presets(hass: HomeAssistant) -> None:
    """Set up a thermostat with range mode presets."""
    assert await async_setup_component(
        hass,
        "climate",
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test_thermostat_range",
                "heater": "switch.test_heater",
                "cooler": "switch.test_cooler",
                "target_sensor": "sensor.test_temperature",
                "heat_cool_mode": True,
                PRESET_AWAY: {"target_temp_low": 16.0, "target_temp_high": 20.0},
                PRESET_HOME: {"target_temp_low": 18.0, "target_temp_high": 22.0},
                PRESET_ECO: {"target_temp_low": 17.0, "target_temp_high": 21.0},
            }
        },
    )
    await hass.async_block_till_done()


@pytest.fixture
async def setup_thermostat_with_floor_heating_presets(hass: HomeAssistant) -> None:
    """Set up a thermostat with floor heating presets."""
    assert await async_setup_component(
        hass,
        "climate",
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test_thermostat_floor",
                "heater": "switch.test_heater",
                "target_sensor": "sensor.test_temperature",
                "floor_sensor": "sensor.test_floor_temperature",
                "min_floor_temp": 5.0,
                "max_floor_temp": 30.0,
                PRESET_AWAY: {
                    "temperature": 16.0,
                    "min_floor_temp": 5.0,
                    "max_floor_temp": 25.0,
                },
                PRESET_HOME: {
                    "temperature": 21.0,
                    "min_floor_temp": 5.0,
                    "max_floor_temp": 30.0,
                },
                PRESET_ECO: {
                    "temperature": 18.0,
                    "min_floor_temp": 8.0,
                    "max_floor_temp": 26.0,
                },
            }
        },
    )
    await hass.async_block_till_done()


@pytest.fixture
async def setup_thermostat_with_humidity_presets(hass: HomeAssistant) -> None:
    """Set up a thermostat with humidity presets."""
    assert await async_setup_component(
        hass,
        "climate",
        {
            "climate": {
                "platform": DOMAIN,
                "name": "test_thermostat_humidity",
                "heater": "switch.test_heater",
                "target_sensor": "sensor.test_temperature",
                "humidity_sensor": "sensor.test_humidity",
                "dryer": "switch.test_dryer",
                PRESET_AWAY: {"temperature": 16.0, "humidity": 40.0},
                PRESET_HOME: {"temperature": 21.0, "humidity": 45.0},
                PRESET_ECO: {"temperature": 18.0, "humidity": 50.0},
            }
        },
    )
    await hass.async_block_till_done()


class TestAutoPresetSelection:
    """Test auto-preset selection functionality."""

    async def test_auto_select_preset_single_temperature_match(
        self, hass: HomeAssistant, setup_thermostat_with_presets
    ):
        """Test auto-selection when single temperature matches a preset.

        Scenario: User manually sets temperature to 18°C, should auto-select 'eco' preset.
        """
        # Given: Thermostat is in none preset mode
        state = hass.states.get("climate.test_thermostat")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE

        # When: User sets temperature to 18.0 (matches eco preset)
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 18.0, "entity_id": "climate.test_thermostat"},
            blocking=True,
        )
        await hass.async_block_till_done()

        # Then: Thermostat should auto-select eco preset
        state = hass.states.get("climate.test_thermostat")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_ECO
        assert state.attributes.get(ATTR_TEMPERATURE) == 18.0

    async def test_auto_select_preset_temperature_range_match(
        self, hass: HomeAssistant, setup_thermostat_with_range_presets
    ):
        """Test auto-selection when temperature range matches a preset.

        Scenario: User sets temperature range 18-22°C, should auto-select matching preset.
        """
        # Given: Thermostat is in none preset mode
        state = hass.states.get("climate.test_thermostat_range")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE

        # When: User sets temperature range to 18-22°C (matches home preset)
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {
                ATTR_TARGET_TEMP_LOW: 18.0,
                ATTR_TARGET_TEMP_HIGH: 22.0,
                "entity_id": "climate.test_thermostat_range",
            },
            blocking=True,
        )
        await hass.async_block_till_done()

        # Then: Thermostat should auto-select home preset
        state = hass.states.get("climate.test_thermostat_range")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_HOME
        assert state.attributes.get(ATTR_TARGET_TEMP_LOW) == 18.0
        assert state.attributes.get(ATTR_TARGET_TEMP_HIGH) == 22.0

    async def test_auto_select_preset_with_floor_heating_match(
        self, hass: HomeAssistant, setup_thermostat_with_floor_heating_presets
    ):
        """Test auto-selection when temperature matches a floor heating preset.

        Scenario: User sets temperature to 21°C, should auto-select home preset.
        Note: Floor limits are not set by temperature service, only by preset application.
        This test focuses on temperature matching only.
        """
        # Given: Thermostat is in none preset mode
        state = hass.states.get("climate.test_thermostat_floor")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE

        # When: User sets temperature to 21.0°C (matches home preset)
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 21.0, "entity_id": "climate.test_thermostat_floor"},
            blocking=True,
        )
        await hass.async_block_till_done()

        # Then: Thermostat should auto-select home preset
        # Note: Floor limits are not checked since they're not set by temperature service
        state = hass.states.get("climate.test_thermostat_floor")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_HOME
        assert state.attributes.get(ATTR_TEMPERATURE) == 21.0

    async def test_auto_select_preset_with_humidity_match(
        self, hass: HomeAssistant, setup_thermostat_with_humidity_presets
    ):
        """Test auto-selection when humidity matches a preset.

        Scenario: User sets humidity to 45%, should auto-select matching preset.
        """
        # Given: Thermostat is in none preset mode
        state = hass.states.get("climate.test_thermostat_humidity")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE

        # When: User sets temperature and humidity to match home preset
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 21.0, "entity_id": "climate.test_thermostat_humidity"},
            blocking=True,
        )
        await hass.services.async_call(
            "climate",
            SERVICE_SET_HUMIDITY,
            {ATTR_HUMIDITY: 45.0, "entity_id": "climate.test_thermostat_humidity"},
            blocking=True,
        )
        await hass.async_block_till_done()

        # Then: Thermostat should auto-select home preset
        state = hass.states.get("climate.test_thermostat_humidity")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_HOME
        assert state.attributes.get(ATTR_TEMPERATURE) == 21.0
        assert state.attributes.get(ATTR_HUMIDITY) == 45.0

    async def test_no_auto_select_when_partial_match(
        self, hass: HomeAssistant, setup_thermostat_with_humidity_presets
    ):
        """Test that no preset is auto-selected when only some values match.

        Scenario: User sets temperature to 18°C but humidity doesn't match eco preset.
        """
        # Given: Humidity is set to different value than eco preset
        await hass.services.async_call(
            "climate",
            SERVICE_SET_HUMIDITY,
            {ATTR_HUMIDITY: 60.0, "entity_id": "climate.test_thermostat_humidity"},
            blocking=True,
        )
        await hass.async_block_till_done()

        # When: User sets temperature to match eco but humidity doesn't match
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 18.0, "entity_id": "climate.test_thermostat_humidity"},
            blocking=True,
        )
        await hass.async_block_till_done()

        # Then: Should NOT auto-select eco preset due to humidity mismatch
        state = hass.states.get("climate.test_thermostat_humidity")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE

    async def test_no_auto_select_when_no_presets_configured(self, hass: HomeAssistant):
        """Test that no auto-selection occurs when no presets are configured.

        Scenario: User changes temperature but no presets are available.
        """
        # Arrange: Set up thermostat with no presets
        assert await async_setup_component(
            hass,
            "climate",
            {
                "climate": {
                    "platform": DOMAIN,
                    "name": "test_thermostat_no_presets",
                    "heater": "switch.test_heater",
                    "target_sensor": "sensor.test_temperature",
                }
            },
        )
        await hass.async_block_till_done()

        # Act: Set temperature
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 20.0, "entity_id": "climate.test_thermostat_no_presets"},
            blocking=True,
        )
        await hass.async_block_till_done()

        # Then: Should remain in no preset mode (or no preset_mode attribute if no presets)
        state = hass.states.get("climate.test_thermostat_no_presets")
        preset_mode = state.attributes.get(ATTR_PRESET_MODE)
        # If no presets are configured, preset_mode might be None or not present
        assert preset_mode is None or preset_mode == PRESET_NONE

    async def test_no_auto_select_when_already_in_matching_preset(
        self, hass: HomeAssistant, setup_thermostat_with_presets
    ):
        """Test that no change occurs when already in the matching preset.

        Scenario: User is already in eco preset and sets temperature to eco value.
        """
        # Given: Thermostat is set to eco preset
        await hass.services.async_call(
            "climate",
            "set_preset_mode",
            {ATTR_PRESET_MODE: PRESET_ECO, "entity_id": "climate.test_thermostat"},
            blocking=True,
        )
        await hass.async_block_till_done()

        # When: User sets temperature to same eco value
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 18.0, "entity_id": "climate.test_thermostat"},
            blocking=True,
        )
        await hass.async_block_till_done()

        # Then: Should remain in eco preset
        state = hass.states.get("climate.test_thermostat")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_ECO

    async def test_auto_select_first_matching_preset_when_multiple_match(
        self, hass: HomeAssistant, setup_thermostat_with_presets
    ):
        """Test that first matching preset is selected when multiple presets match.

        Scenario: Multiple presets have same temperature, should select first one.
        """
        # Given: Thermostat is in none preset mode
        # Note: This test uses existing presets with different temperatures
        state = hass.states.get("climate.test_thermostat")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE

        # When: User sets temperature to match away preset (16.0)
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 16.0, "entity_id": "climate.test_thermostat"},
            blocking=True,
        )
        await hass.async_block_till_done()

        # Then: Should select away preset (first in order)
        state = hass.states.get("climate.test_thermostat")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_AWAY

    async def test_auto_select_preset_tolerance_handling(
        self, hass: HomeAssistant, setup_thermostat_with_presets
    ):
        """Test that small floating point differences are handled correctly.

        Scenario: Temperature 18.0001 should match preset with 18.0.
        """
        # Given: Thermostat is in none preset mode
        state = hass.states.get("climate.test_thermostat")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE

        # When: User sets temperature with small floating point difference
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 18.0001, "entity_id": "climate.test_thermostat"},
            blocking=True,
        )
        await hass.async_block_till_done()

        # Then: Should auto-select eco preset despite small difference
        state = hass.states.get("climate.test_thermostat")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_ECO

    async def test_manual_change_off_preset_clears_it_and_keeps_target(
        self, hass: HomeAssistant, setup_thermostat_with_presets
    ):
        """#705: a manual target matching no preset clears the preset, keeps the target."""
        await hass.services.async_call(
            "climate",
            "set_preset_mode",
            {ATTR_PRESET_MODE: PRESET_COMFORT, "entity_id": "climate.test_thermostat"},
            blocking=True,
        )
        await hass.async_block_till_done()

        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 25.0, "entity_id": "climate.test_thermostat"},
            blocking=True,
        )
        await hass.async_block_till_done()

        state = hass.states.get("climate.test_thermostat")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE
        assert state.attributes.get(ATTR_TEMPERATURE) == 25.0

    async def test_same_value_keeps_preset(
        self, hass: HomeAssistant, setup_thermostat_with_presets
    ):
        """Re-sending the preset's own target keeps the preset."""
        await hass.services.async_call(
            "climate",
            "set_preset_mode",
            {ATTR_PRESET_MODE: PRESET_COMFORT, "entity_id": "climate.test_thermostat"},
            blocking=True,
        )
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 23.0, "entity_id": "climate.test_thermostat"},
            blocking=True,
        )
        await hass.async_block_till_done()

        state = hass.states.get("climate.test_thermostat")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_COMFORT

    async def test_explicit_none_still_restores_saved_target(
        self, hass: HomeAssistant, setup_thermostat_with_presets
    ):
        """Picking none by hand restores the setpoint saved before the preset."""
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {ATTR_TEMPERATURE: 20.0, "entity_id": "climate.test_thermostat"},
            blocking=True,
        )
        for mode in (PRESET_COMFORT, PRESET_NONE):
            await hass.services.async_call(
                "climate",
                "set_preset_mode",
                {ATTR_PRESET_MODE: mode, "entity_id": "climate.test_thermostat"},
                blocking=True,
            )
        await hass.async_block_till_done()

        state = hass.states.get("climate.test_thermostat")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE
        assert state.attributes.get(ATTR_TEMPERATURE) == 20.0

    async def test_range_change_off_preset_clears_it(
        self, hass: HomeAssistant, setup_thermostat_with_range_presets
    ):
        """heat_cool range edited off the preset clears it, keeps the range."""
        await hass.services.async_call(
            "climate",
            "set_preset_mode",
            {
                ATTR_PRESET_MODE: PRESET_HOME,
                "entity_id": "climate.test_thermostat_range",
            },
            blocking=True,
        )
        await hass.services.async_call(
            "climate",
            SERVICE_SET_TEMPERATURE,
            {
                ATTR_TARGET_TEMP_LOW: 19.0,
                ATTR_TARGET_TEMP_HIGH: 23.0,
                "entity_id": "climate.test_thermostat_range",
            },
            blocking=True,
        )
        await hass.async_block_till_done()

        state = hass.states.get("climate.test_thermostat_range")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE
        assert state.attributes.get(ATTR_TARGET_TEMP_LOW) == 19.0
        assert state.attributes.get(ATTR_TARGET_TEMP_HIGH) == 23.0

    async def test_humidity_change_off_preset_clears_it(
        self, hass: HomeAssistant, setup_thermostat_with_humidity_presets
    ):
        """A humidity target that no longer matches the preset clears it."""
        entity = "climate.test_thermostat_humidity"
        await hass.services.async_call(
            "climate",
            "set_preset_mode",
            {ATTR_PRESET_MODE: PRESET_ECO, "entity_id": entity},
            blocking=True,
        )
        await hass.services.async_call(
            "climate",
            SERVICE_SET_HUMIDITY,
            {ATTR_HUMIDITY: 60.0, "entity_id": entity},
            blocking=True,
        )
        await hass.async_block_till_done()

        state = hass.states.get(entity)
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE
        assert state.attributes.get(ATTR_TEMPERATURE) == 18.0
        assert state.attributes.get(ATTR_HUMIDITY) == 60.0

    async def test_restore_clears_preset_whose_target_was_changed(
        self, hass: HomeAssistant
    ):
        """State saved with a preset but a hand-changed target restores as none."""
        common.mock_restore_cache(
            hass,
            (
                State(
                    "climate.test_restore",
                    HVACMode.HEAT,
                    {ATTR_PRESET_MODE: PRESET_COMFORT, ATTR_TEMPERATURE: "25"},
                ),
                State(
                    "climate.test_restore_ok",
                    HVACMode.HEAT,
                    {ATTR_PRESET_MODE: PRESET_COMFORT, ATTR_TEMPERATURE: "23"},
                ),
            ),
        )
        hass.set_state(CoreState.starting)
        assert await async_setup_component(
            hass,
            "climate",
            {
                "climate": [
                    {
                        "platform": DOMAIN,
                        "name": name,
                        "heater": "switch.test_heater",
                        "target_sensor": "sensor.test_temperature",
                        PRESET_AWAY: {"temperature": 16.0},
                        PRESET_COMFORT: {"temperature": 23.0},
                    }
                    for name in ("test_restore", "test_restore_ok")
                ]
            },
        )
        await hass.async_block_till_done()

        state = hass.states.get("climate.test_restore")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_NONE
        assert state.attributes.get(ATTR_TEMPERATURE) == 25.0
        state = hass.states.get("climate.test_restore_ok")
        assert state.attributes.get(ATTR_PRESET_MODE) == PRESET_COMFORT
