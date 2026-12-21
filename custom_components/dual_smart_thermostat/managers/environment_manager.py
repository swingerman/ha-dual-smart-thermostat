from datetime import timedelta
import enum
import logging
import math

from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_TARGET_TEMP_HIGH,
    ATTR_TARGET_TEMP_LOW,
    DEFAULT_MAX_TEMP,
    DEFAULT_MIN_TEMP,
    DOMAIN as CLIMATE_DOMAIN,
)
from homeassistant.components.climate.const import PRESET_NONE, HVACMode
from homeassistant.components.humidifier import ATTR_HUMIDITY
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_WHOLE, UnitOfTemperature
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers.typing import ConfigType
from homeassistant.util.unit_conversion import TemperatureConverter

from ..const import (
    ATTR_PREV_HUMIDITY,
    ATTR_PREV_TARGET,
    ATTR_PREV_TARGET_HIGH,
    ATTR_PREV_TARGET_LOW,
    CONF_COLD_TOLERANCE,
    CONF_COMFORT_FLOOR_MAX_AIR_OVERSHOOT,
    CONF_COMFORT_FLOOR_TEMP,
    CONF_COOL_TOLERANCE,
    CONF_DRY_TOLERANCE,
    CONF_FAN_HOT_TOLERANCE,
    CONF_FLOOR_SENSOR,
    CONF_FLOOR_TOLERANCE,
    CONF_HEAT_COOL_MODE,
    CONF_HEAT_TOLERANCE,
    CONF_HOT_TOLERANCE,
    CONF_MAX_FLOOR_TEMP,
    CONF_MAX_HUMIDITY,
    CONF_MAX_TEMP,
    CONF_MIN_FLOOR_TEMP,
    CONF_MIN_HUMIDITY,
    CONF_MIN_TEMP,
    CONF_MOIST_TOLERANCE,
    CONF_OUTSIDE_SENSOR,
    CONF_PRECISION,
    CONF_SENSOR,
    CONF_STALE_DURATION,
    CONF_TARGET_HUMIDITY,
    CONF_TARGET_TEMP,
    CONF_TARGET_TEMP_HIGH,
    CONF_TARGET_TEMP_LOW,
    CONF_TEMP_STEP,
    CONF_USE_APPARENT_TEMP,
    DEFAULT_COMFORT_FLOOR_MAX_AIR_OVERSHOOT,
    DEFAULT_MAX_FLOOR_TEMP,
    DEFAULT_TOLERANCE,
)
from ..managers.state_manager import StateManager
from ..preset_env.preset_env import PresetEnv

_LOGGER = logging.getLogger(__name__)


class TargetTemperatures:
    temperature: float
    temp_high: float
    temp_low: float

    def __init__(self, temperature: float, temp_high: float, temp_low: float) -> None:
        self.temperature = temperature
        self.temp_high = temp_high
        self.temp_low = temp_low


class EnvironmentAttributeType(enum.StrEnum):
    """Enum for environment attributes."""

    TEMPERATURE = "temperature"
    HUMIDITY = "humidity"


def _rothfusz_heat_index_f(t_f: float, rh: float) -> float:
    """NWS Rothfusz heat-index polynomial.

    ``t_f`` is dry-bulb temperature in degrees Fahrenheit. ``rh`` is relative
    humidity as a percentage (0-100). Returns heat index in degrees Fahrenheit.

    Standard 8-term polynomial. Caller is responsible for the validity gate
    (formula is meaningful only above ~80 °F / 27 °C).
    """
    return (
        -42.379
        + 2.04901523 * t_f
        + 10.14333127 * rh
        - 0.22475541 * t_f * rh
        - 0.00683783 * t_f * t_f
        - 0.05481717 * rh * rh
        + 0.00122874 * t_f * t_f * rh
        + 0.00085282 * t_f * rh * rh
        - 0.00000199 * t_f * t_f * rh * rh
    )


def temperature_reading(state: State) -> float | None:
    """The one rule for "is this state a temperature reading".

    A sensor's reading is its state; a climate's is its `current_temperature`
    attribute, and a climate without one has no reading (None). Used both to
    update the temperature and to feed the stale-sensor watchdog, so a state
    that is not a reading can never count as the sensor reporting.
    Raises ValueError for a value that is not a finite number.
    """
    raw = (
        state.attributes.get(ATTR_CURRENT_TEMPERATURE)
        if state.domain == CLIMATE_DOMAIN
        else state.state
    )
    if raw is None:
        return None
    reading = float(raw)
    if not math.isfinite(reading):
        raise ValueError(f"Sensor has illegal state {raw}")
    return reading


class EnvironmentManager(StateManager):
    """Class to manage the temperatures of the thermostat."""

    def __init__(self, hass: HomeAssistant, config: ConfigType):
        self.hass = hass
        self._sensor_floor = config.get(CONF_FLOOR_SENSOR)
        self._sensor = config.get(CONF_SENSOR)
        self._outside_sensor = config.get(CONF_OUTSIDE_SENSOR)
        self._sensor_stale_duration: timedelta | None = config.get(CONF_STALE_DURATION)

        self._min_temp = config.get(CONF_MIN_TEMP)
        self._max_temp = config.get(CONF_MAX_TEMP)

        self._min_humidity = config.get(CONF_MIN_HUMIDITY)
        self._max_himidity = config.get(CONF_MAX_HUMIDITY)
        self._target_humidity = config.get(CONF_TARGET_HUMIDITY)
        self._moist_tolerance = config.get(CONF_MOIST_TOLERANCE) or 0
        self._dry_tolerance = config.get(CONF_DRY_TOLERANCE) or 0

        self._max_floor_temp = config.get(CONF_MAX_FLOOR_TEMP)
        self._min_floor_temp = config.get(CONF_MIN_FLOOR_TEMP)
        self._comfort_floor_temp = config.get(CONF_COMFORT_FLOOR_TEMP)
        overshoot = config.get(CONF_COMFORT_FLOOR_MAX_AIR_OVERSHOOT)
        self._comfort_floor_max_air_overshoot = (
            DEFAULT_COMFORT_FLOOR_MAX_AIR_OVERSHOOT if overshoot is None else overshoot
        )
        # One tolerance for every floor threshold; 0 = legacy hard comparisons.
        self._floor_tolerance = config.get(CONF_FLOOR_TOLERANCE) or 0
        # Engaged threshold key -> the threshold it engaged at; see
        # _threshold_engaged.
        self._engaged_thresholds: dict[str, float] = {}

        self._target_temp = config.get(CONF_TARGET_TEMP)
        self._target_temp_high = config.get(CONF_TARGET_TEMP_HIGH)
        self._target_temp_low = config.get(CONF_TARGET_TEMP_LOW)
        self._temp_target_temperature_step = config.get(CONF_TEMP_STEP)

        self._cold_tolerance = config.get(CONF_COLD_TOLERANCE)
        self._hot_tolerance = config.get(CONF_HOT_TOLERANCE)
        self._heat_tolerance = config.get(CONF_HEAT_TOLERANCE)
        self._cool_tolerance = config.get(CONF_COOL_TOLERANCE)
        self._fan_hot_tolerance = config.get(CONF_FAN_HOT_TOLERANCE)

        self._hvac_mode = None
        self._saved_target_temp = self.target_temp or None
        self._saved_target_temp_low = None
        self._saved_target_temp_high = None
        self._temp_precision = config.get(CONF_PRECISION)

        self._temperature_unit = hass.config.units.temperature_unit

        self._cur_temp = None
        self._cur_floor_temp = None
        self._cur_outside_temp = None
        self._cur_humidity = None
        self._saved_target_humidity = None
        self._config_heat_cool_mode = config.get(CONF_HEAT_COOL_MODE) or False
        self._config = config

        self._use_apparent_temp = config.get(CONF_USE_APPARENT_TEMP, False)
        self._humidity_sensor_stalled = False

    @property
    def sensor_entity_id(self) -> str | None:
        """Return the temperature sensor entity id (CONF_SENSOR)."""
        return self._sensor

    @property
    def cur_temp(self) -> float:
        return self._cur_temp

    @cur_temp.setter
    def cur_temp(self, temp: float) -> None:
        _LOGGER.debug("Setting current temperature: %s", temp)
        self._cur_temp = temp

    @property
    def cur_floor_temp(self) -> float:
        return self._cur_floor_temp

    @cur_floor_temp.setter
    def cur_floor_temp(self, temperature) -> None:
        self._cur_floor_temp = temperature

    @property
    def cur_outside_temp(self) -> float:
        return self._cur_outside_temp

    @property
    def apparent_temp(self) -> float | None:
        """Heat-index ("feels-like") temperature in the user's configured unit.

        Returns ``cur_temp`` (i.e. acts as a no-op) when:
        - ``CONF_USE_APPARENT_TEMP`` is False,
        - ``cur_temp`` or ``cur_humidity`` is missing,
        - the humidity sensor is stalled,
        - or the dry-bulb temperature is below 27 °C (Rothfusz validity).

        Otherwise returns the NWS Rothfusz heat index, computed in °F and
        converted back to the user's unit.
        """
        if not self._use_apparent_temp:
            return self._cur_temp
        if self._cur_temp is None or self._cur_humidity is None:
            return self._cur_temp
        if self._humidity_sensor_stalled:
            return self._cur_temp
        cur_c = TemperatureConverter.convert(
            self._cur_temp, self._temperature_unit, UnitOfTemperature.CELSIUS
        )
        if cur_c < 27.0:
            return self._cur_temp
        cur_f = TemperatureConverter.convert(
            self._cur_temp, self._temperature_unit, UnitOfTemperature.FAHRENHEIT
        )
        hi_f = _rothfusz_heat_index_f(cur_f, self._cur_humidity)
        return TemperatureConverter.convert(
            hi_f, UnitOfTemperature.FAHRENHEIT, self._temperature_unit
        )

    def effective_temp_for_mode(self, mode: HVACMode) -> float | None:
        """Return the temperature to use for control decisions in ``mode``.

        Substitutes ``apparent_temp`` for ``cur_temp`` only when the mode is
        COOL and the apparent-temp prerequisites are met (see ``apparent_temp``).
        All other modes get raw ``cur_temp`` regardless of the flag.
        """
        if mode == HVACMode.COOL:
            return self.apparent_temp
        return self._cur_temp

    @property
    def target_temp(self) -> float:
        return self._target_temp

    @target_temp.setter
    def target_temp(self, temp: float) -> None:
        _LOGGER.debug("Setting target temperature property: %s", temp)
        self._target_temp = temp

    @property
    def target_temp_high(self) -> float:
        return self._target_temp_high

    @target_temp_high.setter
    def target_temp_high(self, temp: float) -> None:
        self._target_temp_high = temp

    @property
    def target_temp_low(self) -> float:
        return self._target_temp_low

    @target_temp_low.setter
    def target_temp_low(self, temp: float) -> None:
        _LOGGER.debug("Setting target temperature low: %s", temp)
        self._target_temp_low = temp

    @property
    def target_temperature_step(self) -> float:
        return self._temp_target_temperature_step

    @property
    def max_temp(self) -> float:
        if self._max_temp is not None:
            return self._max_temp
        return TemperatureConverter.convert(
            DEFAULT_MAX_TEMP, UnitOfTemperature.CELSIUS, self._temperature_unit
        )

    @property
    def min_temp(self) -> float:
        if self._min_temp is not None:
            return self._min_temp
        return TemperatureConverter.convert(
            DEFAULT_MIN_TEMP, UnitOfTemperature.CELSIUS, self._temperature_unit
        )

    @property
    def max_floor_temp(self) -> float:
        return self._max_floor_temp

    @max_floor_temp.setter
    def max_floor_temp(self, temp: float) -> None:
        self._max_floor_temp = temp

    @property
    def min_floor_temp(self) -> float:
        return self._min_floor_temp

    @min_floor_temp.setter
    def min_floor_temp(self, temp: float) -> None:
        self._min_floor_temp = temp

    @property
    def saved_target_temp(self) -> float:
        return self._saved_target_temp

    @saved_target_temp.setter
    def saved_target_temp(self, temp: float) -> None:
        _LOGGER.debug("Setting saved target temp: %s", temp)
        self._saved_target_temp = temp

    @property
    def saved_target_temp_low(self) -> float:
        return self._saved_target_temp_low

    @saved_target_temp_low.setter
    def saved_target_temp_low(self, temp: float) -> None:
        _LOGGER.debug("Setting saved target temp low: %s", temp)
        self._saved_target_temp_low = temp

    @property
    def saved_target_temp_high(self) -> float:
        return self._saved_target_temp_high

    @saved_target_temp_high.setter
    def saved_target_temp_high(self, temp: float) -> None:
        self._saved_target_temp_high = temp

    @property
    def saved_target_humidity(self) -> float:
        return self._saved_target_humidity

    @saved_target_humidity.setter
    def saved_target_humidity(self, humidity: float) -> None:
        self._saved_target_humidity = humidity

    @property
    def fan_hot_tolerance(self) -> float:
        return self._fan_hot_tolerance

    @property
    def max_humidity(self) -> float:
        return self._max_himidity

    @property
    def min_humidity(self) -> float:
        return self._min_humidity

    @property
    def target_humidity(self) -> float:
        return self._target_humidity

    @target_humidity.setter
    def target_humidity(self, humidity: float) -> None:
        self._target_humidity = humidity

    @property
    def cur_humidity(self) -> float:
        return self._cur_humidity

    @property
    def humidity_sensor_stalled(self) -> bool:
        return self._humidity_sensor_stalled

    @humidity_sensor_stalled.setter
    def humidity_sensor_stalled(self, value: bool) -> None:
        self._humidity_sensor_stalled = bool(value)

    def get_env_attr_type(self, attr: str) -> EnvironmentAttributeType:
        return (
            EnvironmentAttributeType.HUMIDITY
            if attr == "_target_humidity"
            else EnvironmentAttributeType.TEMPERATURE
        )

    def set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set the current HVAC mode for tolerance selection.

        This method should be called by the climate entity whenever the HVAC mode
        changes. The stored mode is used to select appropriate tolerances for
        temperature comparisons.

        Args:
            hvac_mode (HVACMode): Current HVAC mode from Home Assistant climate platform.
        """
        _LOGGER.debug("Setting HVAC mode for tolerance selection: %s", hvac_mode)
        self._hvac_mode = hvac_mode

    def _get_active_tolerance_for_mode(
        self, target_attr: str = "_target_temp"
    ) -> tuple[float, float]:
        """Get active (cold, hot) tolerance values for the current check.

        ``cold`` is used by ``is_too_cold`` (current temp below target) and
        ``hot`` by ``is_too_hot`` (current temp above target). The cold/hot
        legacy tolerances are *directional* (they always describe the
        below/above-target side); the mode tolerances are the per-mode
        hysteresis.

        Selection (issue #612):
            - HEAT_COOL has two independent loops keyed by ``target_attr``:
                * ``_target_temp_low`` (heater): start below low uses
                  ``cold_tolerance``; stop above low uses ``heat_tolerance``
                  (falls back to legacy hot tolerance when unset).
                * ``_target_temp_high`` (cooler): start above high uses
                  ``hot_tolerance``; stop below high uses ``cool_tolerance``
                  (falls back to legacy cold tolerance when unset).
            - HEAT: symmetric ``heat_tolerance`` if configured.
            - COOL / FAN_ONLY: symmetric ``cool_tolerance`` if configured.
            - Otherwise: legacy directional tolerances.
        Both returned values are always valid floats (never None).
        """
        legacy_cold = (
            self._cold_tolerance
            if self._cold_tolerance is not None
            else DEFAULT_TOLERANCE
        )
        legacy_hot = (
            self._hot_tolerance
            if self._hot_tolerance is not None
            else DEFAULT_TOLERANCE
        )

        if self._hvac_mode == HVACMode.HEAT_COOL:
            if target_attr == "_target_temp_low":
                hot = (
                    self._heat_tolerance
                    if self._heat_tolerance is not None
                    else legacy_hot
                )
                return (legacy_cold, hot)
            if target_attr == "_target_temp_high":
                cold = (
                    self._cool_tolerance
                    if self._cool_tolerance is not None
                    else legacy_cold
                )
                return (cold, legacy_hot)
            return (legacy_cold, legacy_hot)

        if self._hvac_mode == HVACMode.HEAT and self._heat_tolerance is not None:
            return (self._heat_tolerance, self._heat_tolerance)

        if (
            self._hvac_mode in (HVACMode.COOL, HVACMode.FAN_ONLY)
            and self._cool_tolerance is not None
        ):
            return (self._cool_tolerance, self._cool_tolerance)

        return (legacy_cold, legacy_hot)

    def set_temperature_range_from_saved(self) -> None:
        self.target_temp_low = self.saved_target_temp_low
        self.target_temp_high = self.saved_target_temp_high

    def set_temperature_range_from_hvac_mode(
        self, temperature: float, hvac_mode: HVACMode
    ) -> None:

        self.set_temperature_target(temperature)

        if hvac_mode == HVACMode.HEAT:
            self.set_temperature_range(temperature, temperature, self.target_temp_high)

        else:
            self.set_temperature_range(temperature, self.target_temp_low, temperature)

    def set_temperature_target(self, temperature: float) -> None:
        _LOGGER.info("Setting target temperature: %s", temperature)
        if temperature is None:
            return

        self._target_temp = temperature
        # self._saved_target_temp = temperature

    def set_temperature_range(
        self, temperature: float, temp_low: float, temp_high: float
    ) -> None:

        _LOGGER.debug(
            "Setting target temperature range: %s, %s, %s",
            temperature,
            temp_low,
            temp_high,
        )

        if temp_low is None:
            temp_low = temperature - PRECISION_WHOLE

        if temp_high is None:
            temp_high = temperature + PRECISION_WHOLE

        if temp_low > temp_high:
            temp_low = temp_high - PRECISION_WHOLE

        if temp_high < temp_low:
            temp_high = temp_low + PRECISION_WHOLE

        self._target_temp = temperature
        self._target_temp_low = temp_low
        self._target_temp_high = temp_high

    def is_within_fan_tolerance(self, target_attr="_target_temp") -> bool:
        """Checks if the current temperature is below target."""
        if self._cur_temp is None or self._fan_hot_tolerance is None:
            return False
        if self._fan_hot_tolerance <= 0:
            return False
        target_temp = getattr(self, target_attr)

        too_hot_for_ac_temp = target_temp + self._hot_tolerance
        too_hot_for_fan_temp = (
            target_temp + self._hot_tolerance + self._fan_hot_tolerance
        )

        _LOGGER.info(
            "is_within_fan_tolerance, cur_temp: %s,  %s, %s",
            self._cur_temp,
            too_hot_for_ac_temp,
            too_hot_for_fan_temp,
        )

        return (
            self._cur_temp >= too_hot_for_ac_temp
            and self._cur_temp <= too_hot_for_fan_temp
        )

    @property
    def is_warmer_outside(self) -> bool:
        """Checks if the outside temperature is warmer or equal than the inside temperature."""
        if self._cur_temp is None or self._outside_sensor is None:
            return False

        outside_state = self.hass.states.get(self._outside_sensor)
        if outside_state is None:
            return False

        outside_temp = float(outside_state.state)
        return outside_temp >= self._cur_temp

    def is_too_cold(self, target_attr="_target_temp") -> bool:
        """Checks if the current temperature is below target."""
        target_temp = getattr(self, target_attr)
        if self._cur_temp is None or target_temp is None:
            return False

        cold_tolerance, _ = self._get_active_tolerance_for_mode(target_attr)

        _LOGGER.debug(
            "is_too_cold - target temp attr: %s, Target temp: %s, current temp: %s, tolerance: %s",
            target_attr,
            target_temp,
            self._cur_temp,
            cold_tolerance,
        )
        return self._cur_temp <= target_temp - cold_tolerance

    def is_too_hot(self, target_attr="_target_temp") -> bool:
        """Checks if the current temperature is above target.

        Uses ``effective_temp_for_mode(self._hvac_mode)`` so that COOL mode
        with ``CONF_USE_APPARENT_TEMP`` enabled compares against the heat
        index. All other modes compare against raw ``cur_temp`` (the
        selector returns ``cur_temp`` for them).
        """
        target_temp = getattr(self, target_attr)
        active_temp = self.effective_temp_for_mode(self._hvac_mode)
        if active_temp is None or target_temp is None:
            return False

        _, hot_tolerance = self._get_active_tolerance_for_mode(target_attr)

        _LOGGER.debug(
            "is_too_hot - target temp attr: %s, Target temp: %s, "
            "active temp: %s (cur_temp: %s, mode: %s), tolerance: %s",
            target_attr,
            target_temp,
            active_temp,
            self._cur_temp,
            self._hvac_mode,
            hot_tolerance,
        )
        return active_temp >= target_temp + hot_tolerance

    def is_equal_to_target(self, target_attr="_target_temp") -> bool:
        """Checks if the current temperature is equal to target."""
        target_temp = getattr(self, target_attr)
        if self._cur_temp is None or target_temp is None:
            return False

        return self._cur_temp == target_temp

    @property
    def is_too_moist(self) -> bool:
        """Checks if the current humidity is above target."""
        if self._cur_humidity is None or self._target_humidity is None:
            return False
        return self._cur_humidity >= self._target_humidity + self._moist_tolerance

    @property
    def is_too_dry(self) -> bool:
        """Checks if the current humidity is below target."""
        if self._cur_humidity is None or self._target_humidity is None:
            return False
        _LOGGER.debug(
            "is_too_dry - Target humidity: %s, current humidity: %s, tolerance: %s",
            self._target_humidity,
            self._cur_humidity,
            self._dry_tolerance,
        )
        return self._cur_humidity <= self._target_humidity - self._dry_tolerance

    def _threshold_engaged(
        self,
        key: str,
        value: float | None,
        threshold: float | None,
        tolerance: float,
        upper: bool,
    ) -> bool:
        """Latched check: engage at ``threshold``, release ``tolerance`` past it.

        The single place floor limits are compared. Tolerance 0 is a plain
        comparison; a changed threshold (preset, new target) starts unlatched.
        """
        if value is None or threshold is None:
            self._engaged_thresholds.pop(key, None)
            return False
        edge = threshold
        if self._engaged_thresholds.get(key) == threshold:
            edge = threshold - tolerance if upper else threshold + tolerance
        engaged = value >= edge if upper else value <= edge
        if engaged:
            self._engaged_thresholds[key] = threshold
        else:
            self._engaged_thresholds.pop(key, None)
        return engaged

    def _floor_threshold_engaged(
        self, key: str, threshold: float | None, upper: bool
    ) -> bool:
        floor = self._cur_floor_temp if self._sensor_floor is not None else None
        return self._threshold_engaged(
            key, floor, threshold, self._floor_tolerance, upper
        )

    @property
    def is_floor_hot(self) -> bool:
        """If the floor temp is above limit."""
        return self._floor_threshold_engaged("max", self._max_floor_temp, upper=True)

    @property
    def is_floor_cold(self) -> bool:
        """If the floor temp is below limit."""
        return self._floor_threshold_engaged("min", self._min_floor_temp, upper=False)

    def is_comfort_floor_demand(self, target_attr="_target_temp") -> bool:
        """Floor below comfort_floor_temp and air still under its overshoot cap.

        Safety limits are left to callers (is_floor_hot / openings win).
        """
        target_temp = getattr(self, target_attr)
        if target_temp is None or not self._floor_threshold_engaged(
            "comfort", self._comfort_floor_temp, upper=False
        ):
            # Not comfort heating: the air cap starts fresh next time.
            self._engaged_thresholds.pop("comfort_air_cap", None)
            return False
        cold_tolerance, _ = self._get_active_tolerance_for_mode(target_attr)
        # Air cap latched with the air cold tolerance, like normal heating.
        return not self._threshold_engaged(
            "comfort_air_cap",
            self._cur_temp,
            target_temp + self._comfort_floor_max_air_overshoot,
            cold_tolerance,
            upper=True,
        )

    def is_new_reading(self, state: State | None) -> bool:
        """Whether a sensor state is a new temperature reading.

        A climate used as the temperature source also reports every command we
        send it (and attribute changes). Only a new reading counts as the sensor
        reporting; otherwise our own commands would keep the stale watchdog fed
        and an echo would end a stall. A plain sensor only fires on a change.
        """
        if state is None or state.domain != CLIMATE_DOMAIN:
            return True
        try:
            reading = temperature_reading(state)
        except ValueError:
            return False
        return reading is not None and reading != self._cur_temp

    @callback
    def update_temp_from_state(self, state: State) -> None:
        """Update thermostat with latest state from sensor (or climate entity)."""
        try:
            cur_temp = temperature_reading(state)
        except ValueError as ex:
            _LOGGER.error("Unable to update from sensor: %s", ex)
            return
        if cur_temp is not None:
            self._cur_temp = cur_temp

    @callback
    def update_floor_temp_from_state(self, state: State):
        """Update ermostat with latest floor temp state from floor temp sensor."""
        try:
            cur_floor_temp = float(state.state)
            if not math.isfinite(cur_floor_temp):
                raise ValueError(f"Sensor has illegal state {state.state}")
            self._cur_floor_temp = cur_floor_temp
        except ValueError as ex:
            _LOGGER.error("Unable to update from floor temp sensor: %s", ex)

    @callback
    def update_outside_temp_from_state(self, state: State):
        """Update thermostat with latest outside temp state from outside temp sensor."""
        try:
            cur_outside_temp = float(state.state)
            if not math.isfinite(cur_outside_temp):
                raise ValueError(f"Sensor has illegal state {state.state}")
            self._cur_outside_temp = cur_outside_temp
        except ValueError as ex:
            _LOGGER.error("Unable to update from outside temp sensor: %s", ex)

    @callback
    def update_humidity_from_state(self, state: State):
        """Update thermostat with latest humidity state from humidity sensor."""
        try:
            cur_humidity = float(state.state)
            if not math.isfinite(cur_humidity):
                raise ValueError(f"Sensor has illegal state {state.state}")
            self._cur_humidity = cur_humidity
        except ValueError as ex:
            _LOGGER.error("Unable to update from humidity sensor: %s", ex)

    def set_default_target_humidity(self) -> None:
        """Set default values for target humidity."""
        if self._target_humidity is not None:
            return

        _LOGGER.info("Setting default target humidity")
        self._target_humidity = 50

    def set_default_target_temps(
        self, is_target_mode: bool, is_range_mode: bool, hvac_mode: HVACMode
    ) -> None:
        """Set default values for target temperatures."""
        _LOGGER.debug(
            "Setting default target temperatures, target mode: %s, range mode: %s, hvac_mode: %s",
            is_target_mode,
            is_range_mode,
            hvac_mode,
        )
        if is_target_mode:
            self._set_default_temps_target_mode(hvac_mode)

        elif is_range_mode:
            self._set_default_temps_range_mode()

    def _set_default_temps_target_mode(self, hvac_mode: HVACMode) -> None:

        _LOGGER.info(
            "Setting default target temperature target mode: %s, target_temp: %s",
            hvac_mode,
            self._target_temp,
        )
        _LOGGER.debug(
            "saved target temp low: %s, saved target temp high: %s",
            self._saved_target_temp_low,
            self._saved_target_temp_high,
        )

        if hvac_mode == HVACMode.COOL or hvac_mode == HVACMode.FAN_ONLY:
            if self._saved_target_temp_high is None:
                if self._target_temp is not None:
                    return
                self._target_temp = self.max_temp
                _LOGGER.warning(
                    "Undefined target high temperature, falling back to %s",
                    self._target_temp,
                )
            else:
                _LOGGER.debug(
                    "Setting target temp to saved target temp high: %s",
                    self._saved_target_temp_high,
                )
                self._target_temp = self._saved_target_temp_high
            # return

        if hvac_mode == HVACMode.HEAT:
            if self._saved_target_temp_low is None:
                if self._target_temp is not None:
                    return
                self._target_temp = self.min_temp
                _LOGGER.warning(
                    "Undefined target low temperature, falling back to %s",
                    self._target_temp,
                )
            else:
                _LOGGER.debug(
                    "Setting target temp to saved target temp low: %s",
                    self._saved_target_temp_low,
                )
                self._target_temp = self._saved_target_temp_low

    def _set_default_temps_range_mode(self) -> None:
        if self._target_temp_low is not None and self._target_temp_high is not None:
            return
        _LOGGER.info("Setting default target temperature range mode")

        if self._target_temp is None:
            self._target_temp = self.min_temp
            self._target_temp_low = self.min_temp
            self._target_temp_high = self.max_temp
            _LOGGER.warning(
                "Undefined target temperature range, fell back to %s-%s-%s",
                self._target_temp,
                self._target_temp_low,
                self._target_temp_high,
            )
            return

        self._target_temp_low = self._target_temp
        self._target_temp_high = self._target_temp
        if self._target_temp + PRECISION_WHOLE >= self.max_temp:
            self._target_temp_low -= PRECISION_WHOLE
        else:
            self._target_temp_high += PRECISION_WHOLE

    def set_humidity_from_preset(
        self,
        preset_mode: str,
        preset_env: PresetEnv,
        old_preset_mode: str | None = None,
    ) -> None:

        if preset_mode is None:
            return

        _LOGGER.debug(
            "Setting humidity from preset: %s, %s", preset_mode, preset_env.to_dict
        )

        if preset_mode == PRESET_NONE:
            if self.saved_target_humidity:
                self.target_humidity = self.saved_target_humidity

        else:
            if preset_env.to_dict[ATTR_HUMIDITY] is not None:
                if old_preset_mode != preset_mode:
                    self.saved_target_humidity = self.target_humidity
                self.target_humidity = preset_env.to_dict[ATTR_HUMIDITY]

    def set_temepratures_from_hvac_mode_and_presets(
        self,
        hvac_mode: HVACMode,
        supports_temp_range: bool,
        preset_mode: str,
        preset_env: PresetEnv,
        is_range_mode: bool,
        old_preset_mode: str | None = None,
    ) -> None:

        _LOGGER.debug(
            "Setting temperatures from hvac mode and presets: %s, %s, %s, %s",
            hvac_mode,
            supports_temp_range,
            preset_mode,
            preset_env,
        )

        if preset_mode == PRESET_NONE:
            self._set_temps_when_no_preset_mode(
                hvac_mode, is_range_mode, supports_temp_range, old_preset_mode
            )
            self.set_floor_temp_limits_from_config()
        else:
            self._set_temps_when_have_preset_mode(
                preset_env,
                hvac_mode,
                is_range_mode,
            )
            self._set_floor_temp_limits_from_preset(preset_env)

    def _set_temps_when_no_preset_mode(
        self,
        hvac_mode,
        is_range_mode: bool,
        supports_temp_range: bool,
        old_preset_mode: str | None,
    ) -> None:
        _LOGGER.debug("Setting temperatures from no preset mode")

        if is_range_mode:
            _LOGGER.debug(
                "Setting temperatures from no preset range mode. Old preset: %s",
                old_preset_mode,
            )
            self._set_temps_when_range_mode(old_preset_mode)
        else:
            _LOGGER.debug(
                "Setting temperatures from no preset target mode. Old preset: %s",
                old_preset_mode,
            )
            self._set_temps_when_target_mode(
                hvac_mode, supports_temp_range, old_preset_mode
            )

    @staticmethod
    def _bound_for_mode(
        hvac_mode: HVACMode, low: float | None, high: float | None
    ) -> float | None:
        """Which of a low/high pair a single-setpoint thermostat targets in this mode."""
        if hvac_mode == HVACMode.HEAT:
            return low
        if hvac_mode in (HVACMode.COOL, HVACMode.FAN_ONLY):
            return high
        return None

    def _set_temps_when_have_preset_mode(
        self,
        preset_env: PresetEnv | None,
        hvac_mode: HVACMode,
        is_range_mode: bool,
    ) -> None:
        _LOGGER.debug(
            "Setting temperatures from hvac mode and presets when have preset mode. is_range_mode: %s",
            is_range_mode,
        )

        if is_range_mode:
            _LOGGER.debug(
                "Setting temperatures from preset range mode, preset_env: %s",
                preset_env.to_dict,
            )

            # Getters evaluate templates and filter placeholder values (<= 0).
            preset_temp_low = preset_env.get_target_temp_low(self.hass)
            preset_temp_high = preset_env.get_target_temp_high(self.hass)

            if preset_temp_low is not None or preset_temp_high is not None:
                if preset_temp_low is not None:
                    self.target_temp_low = preset_temp_low
                if preset_temp_high is not None:
                    self.target_temp_high = preset_temp_high
            else:
                # Single-temp preset applied while in range (heat/cool) mode.
                # Without this fallback the preset is silently ignored and
                # switching presets appears to do nothing (issue #592). Apply
                # the single value to both setpoints so the change is honored.
                preset_temp = preset_env.get_temperature(self.hass)
                if preset_temp is not None:
                    _LOGGER.debug(
                        "Applying single-temp preset %s to both setpoints in range mode",
                        preset_temp,
                    )
                    self.target_temp_low = preset_temp
                    self.target_temp_high = preset_temp

        else:
            _LOGGER.debug(
                "Setting temperatures from preset_env target mode. preset_env: %s",
                preset_env.to_dict,
            )

            preset_temp = preset_env.get_temperature(self.hass)

            if preset_temp is not None:
                _LOGGER.debug(
                    "Setting temperatures from preset target mode if target_temp set"
                )
                self.target_temp = preset_temp
                return

            # Only needed past the single-temp early return; the getters may
            # evaluate templates, so don't pay for them on the common path.
            preset_temp_low = preset_env.get_target_temp_low(self.hass)
            preset_temp_high = preset_env.get_target_temp_high(self.hass)

            if preset_temp_low is None and preset_temp_high is None:
                _LOGGER.debug(
                    "Setting temperatures from preset target mode when preset not in presets_range. Saved temp: %s",
                    self._saved_target_temp,
                )
                self.target_temp = self._saved_target_temp

            # handles when temperature is not set in preset but temp range is set
            else:
                _LOGGER.debug(
                    "Setting target temp from range as target temp not found in prese_env: %s",
                    preset_env,
                )

                # The preset's own bound for this mode, never _saved_target_temp:
                # that value is not mode-scoped, so preferring it made a
                # re-applied preset cool toward the heat setpoint (#641).
                bound = self._bound_for_mode(
                    hvac_mode, preset_temp_low, preset_temp_high
                )
                if bound is not None:
                    _LOGGER.debug(
                        "Setting target temp from preset range for %s: %s",
                        hvac_mode,
                        bound,
                    )
                    self._target_temp = bound
                else:
                    _LOGGER.debug("Setting target temp from preset, unhandled case")

    def _set_temps_when_range_mode(self, old_preset_mode: str | None) -> None:
        # switching from preset other than NONE to NONE
        if old_preset_mode is not PRESET_NONE and old_preset_mode is not None:
            _LOGGER.debug(
                "Setting temperatures from no preset range mode. Old preset: %s, target temp low: %s, target temp high: %s, saved target temp low: %s, saved target temp high: %s",
                old_preset_mode,
                self.target_temp_low,
                self.target_temp_high,
                self.saved_target_temp_low,
                self.saved_target_temp_high,
            )
            self.target_temp_low = (
                self.saved_target_temp_low
                if self.saved_target_temp_low
                else self.target_temp_low
            )
            self.target_temp_high = (
                self.saved_target_temp_high
                if self.saved_target_temp_high
                else self.target_temp_high
            )
        else:
            _LOGGER.debug(
                "Setting temperatures from no preset range mode. Old preset: %s, target temp low: %s, target temp high: %s",
                old_preset_mode,
                self.target_temp_low,
                self.target_temp_high,
            )
            self.saved_target_temp_low = self.target_temp_low
            self.saved_target_temp_high = self.target_temp_high

    def _set_temps_when_target_mode(
        self,
        hvac_mode: HVACMode,
        supports_temp_range: bool,
        old_preset_mode: str | None,
    ) -> None:
        leaving_preset = (
            old_preset_mode is not PRESET_NONE and old_preset_mode is not None
        )
        mode_bound = (
            self._bound_for_mode(hvac_mode, self.target_temp_low, self.target_temp_high)
            if supports_temp_range
            else None
        )

        # This mode's own bound outranks saved_target_temp, which is not
        # mode-scoped: after heat -> cool it still holds the heat setpoint, so
        # leaving a preset used to resume cooling toward it (#641).
        if leaving_preset and mode_bound is not None:
            _LOGGER.debug(
                "Leaving preset %s, using %s bound: %s",
                old_preset_mode,
                hvac_mode,
                mode_bound,
            )
            self.target_temp = mode_bound
        elif leaving_preset and self.saved_target_temp is not None:
            _LOGGER.debug(
                "Leaving preset %s, no mode bound, using saved target temp: %s",
                old_preset_mode,
                self.saved_target_temp,
            )
            self.target_temp = self.saved_target_temp
        # switching from preset NONE to NONE
        elif supports_temp_range:
            if mode_bound is not None:
                _LOGGER.debug(
                    "Setting temperatures from no preset target mode for %s: %s",
                    hvac_mode,
                    mode_bound,
                )
                self.target_temp = mode_bound
        else:
            _LOGGER.debug(
                "Setting temperatures from no preset target mode. Fallback to target_temp"
            )
            self.saved_target_temp = self.target_temp

    def _config_floor_temp_limits(self) -> tuple[float | None, float | None]:
        """Return (min, max) floor limits from config.

        Unset max falls back to DEFAULT_MAX_FLOOR_TEMP; unset min stays None
        (cold check disabled), consistent with __init__. 0 is a valid value.
        """
        config_max = self._config.get(CONF_MAX_FLOOR_TEMP)
        if config_max is None:
            config_max = DEFAULT_MAX_FLOOR_TEMP
        return self._config.get(CONF_MIN_FLOOR_TEMP), config_max

    def _set_floor_temp_limits_from_preset(self, preset_env: PresetEnv) -> None:
        _LOGGER.debug("Setting floor temp limits from preset: %s", preset_env.to_dict)

        # Always reset: a preset without limits must not inherit the previous
        # preset's limits. Unspecified sides fall back to config.
        config_min, config_max = self._config_floor_temp_limits()
        preset_min = preset_env.min_floor_temp
        preset_max = preset_env.max_floor_temp
        self.max_floor_temp = preset_max if preset_max is not None else config_max
        self.min_floor_temp = preset_min if preset_min is not None else config_min

    def keep_current_targets_as_saved(self) -> None:
        """Make the current targets the ones a later switch to none restores."""
        self.saved_target_temp = self.target_temp
        self.saved_target_temp_low = self.target_temp_low
        self.saved_target_temp_high = self.target_temp_high
        self.saved_target_humidity = self.target_humidity

    def set_floor_temp_limits_from_config(self) -> None:
        _LOGGER.debug("Setting floor temp limits from config")
        self._min_floor_temp, self._max_floor_temp = self._config_floor_temp_limits()

    def apply_old_state(self, old_state: State) -> None:
        _LOGGER.debug("Applying old state: %s", old_state)
        if old_state is None:
            return

        _LOGGER.debug("Old state attributes: %s", old_state.attributes)

        # If we have no initial temperature, restore
        if self._target_temp_low is None and self._config_heat_cool_mode:
            old_target_min = old_state.attributes.get(
                ATTR_PREV_TARGET_LOW
            ) or old_state.attributes.get(ATTR_TARGET_TEMP_LOW)
            if old_target_min is not None:
                self._target_temp_low = float(old_target_min)
        if self._target_temp_high is None and self._config_heat_cool_mode:
            old_target_max = old_state.attributes.get(
                ATTR_PREV_TARGET_HIGH
            ) or old_state.attributes.get(ATTR_TARGET_TEMP_HIGH)
            if old_target_max is not None:
                self._target_temp_high = float(old_target_max)
        if self._target_temp is None:
            _LOGGER.info("Restoring previous target temperature")
            old_target = old_state.attributes.get(ATTR_PREV_TARGET)
            if old_target is None:
                _LOGGER.info("No previous target temperature")
                old_target = old_state.attributes.get(ATTR_TEMPERATURE)
            # fix issues caused by old version saving target as dict
            if isinstance(old_target, dict):
                old_target = old_target.get(ATTR_TEMPERATURE)
            if old_target is not None:
                _LOGGER.info("Restoring previous target temperature: %s", old_target)

                self._target_temp = float(old_target)

        if self._target_humidity is None:
            old_humidity = old_state.attributes.get(ATTR_PREV_HUMIDITY)
            if old_humidity is None:
                old_humidity = old_state.attributes.get(ATTR_HUMIDITY)
            if old_humidity is not None:
                self._target_humidity = float(old_humidity)

        # do we actually need this?
        self._max_floor_temp = (
            (
                old_state.attributes.get("max_floor_temp")
                if old_state.attributes.get("max_floor_temp") is not None
                else DEFAULT_MAX_FLOOR_TEMP
            )
            if self._max_floor_temp is None
            else self._max_floor_temp
        )
