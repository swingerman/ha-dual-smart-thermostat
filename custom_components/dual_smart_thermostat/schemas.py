"""Schema definitions for dual smart thermostat configuration."""

from __future__ import annotations

from datetime import timedelta
import json
import logging
from pathlib import Path
from typing import Any

from homeassistant.components.binary_sensor import DOMAIN as BINARY_SENSOR_DOMAIN
from homeassistant.components.input_boolean import DOMAIN as INPUT_BOOLEAN_DOMAIN
from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import CONF_NAME
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector
import voluptuous as vol

from .climate_roles import (
    allowed_control_styles,
    allowed_domains,
    climate_control_keys,
    fan_shares_cooler,
    fan_shares_heater,
)
from .const import (
    AUX_RESET_DAY,
    AUX_RESET_MODES,
    CONF_AC_MODE,
    CONF_AUX_HEATER,
    CONF_AUX_HEATING_DUAL_MODE,
    CONF_AUX_HEATING_RESET,
    CONF_AUX_HEATING_TIMEOUT,
    CONF_COLD_TOLERANCE,
    CONF_COMFORT_FLOOR_MAX_AIR_OVERSHOOT,
    CONF_COMFORT_FLOOR_TEMP,
    CONF_CONTROL_STYLE,
    CONF_COOL_TOLERANCE,
    CONF_COOLER,
    CONF_DRY_TOLERANCE,
    CONF_DRYER,
    CONF_FAN,
    CONF_FAN_AIR_OUTSIDE,
    CONF_FAN_HOT_TOLERANCE,
    CONF_FAN_HOT_TOLERANCE_TOGGLE,
    CONF_FAN_MODE,
    CONF_FAN_ON_WITH_AC,
    CONF_FAN_ON_WITH_HEATER,
    CONF_FLOOR_SENSOR,
    CONF_FLOOR_TOLERANCE,
    CONF_FOLLOW_DEVICE_CHANGES,
    CONF_HEAT_COOL_MODE,
    CONF_HEAT_PUMP_COOLING,
    CONF_HEAT_TOLERANCE,
    CONF_HEATER,
    CONF_HOT_TOLERANCE,
    CONF_HUMIDITY_SENSOR,
    CONF_KEEP_ALIVE,
    CONF_MAX_FLOOR_TEMP,
    CONF_MAX_HUMIDITY,
    CONF_MAX_TEMP,
    CONF_MIN_DUR,
    CONF_MIN_FLOOR_TEMP,
    CONF_MIN_HUMIDITY,
    CONF_MIN_TEMP,
    CONF_MOIST_TOLERANCE,
    CONF_OUTSIDE_SENSOR,
    CONF_PRECISION,
    CONF_PRESETS,
    CONF_SENSOR,
    CONF_SYSTEM_TYPE,
    CONF_TARGET_HUMIDITY,
    CONF_TARGET_TEMP,
    CONF_TARGET_TEMP_HIGH,
    CONF_TARGET_TEMP_LOW,
    CONF_TEMP_STEP,
    DEFAULT_COMFORT_FLOOR_MAX_AIR_OVERSHOOT,
    DEFAULT_CONTROL_STYLE,
    DEFAULT_FOLLOW_DEVICE_CHANGES,
    DEFAULT_SETPOINT_OFFSET,
    DEFAULT_TOLERANCE,
    SYSTEM_TYPES,
    SystemType,
)
from .schema_utils import (
    get_boolean_selector,
    get_entity_selector,
    get_multi_select_selector,
    get_percentage_selector,
    get_select_selector,
    get_temperature_selector,
    get_text_selector,
    get_time_selector,
    get_tolerance_selector,
    seconds_to_duration,
)

_LOGGER = logging.getLogger(__name__)


# Load translations at module import time to avoid blocking I/O in async context
def _load_translations_sync() -> dict:
    """Load translations from file synchronously at module import time.

    This function is called during module initialization (not in async context)
    to avoid blocking I/O warnings in Home Assistant's event loop.
    """
    try:
        trans_path = Path(__file__).parent / "translations" / "en.json"
        if trans_path.exists():
            with trans_path.open("r", encoding="utf-8") as fh:
                return json.load(fh)
    except Exception as e:
        _LOGGER.debug(f"Could not load translations: {e}")

    return {}


# Load translations immediately at module import (outside async context)
_CACHED_TRANSLATIONS = _load_translations_sync()


def _load_translations() -> dict:
    """Return cached translations loaded at module import time."""
    return _CACHED_TRANSLATIONS


def validate_template_or_number(value: Any) -> Any:
    """Validate that value is either a valid number or a valid template string.

    This validator allows preset temperature fields to accept both:
    - Static numeric values (e.g., 20, 20.5) for backward compatibility
    - Template strings (e.g., "{{ states('input_number.away_temp') }}")

    Args:
        value: The input value to validate

    Returns:
        The validated value (unchanged)

    Raises:
        vol.Invalid: If value is neither a valid number nor a valid template
    """
    from homeassistant.helpers import config_validation as cv

    # Allow None or empty string (optional fields)
    if value is None or value == "":
        return None

    # Check if it's a valid number (int or float), but not bool
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value

    # Try to parse as float string (e.g., "20", "20.5")
    if isinstance(value, str):
        # Skip whitespace-only strings
        value = value.strip()
        if not value:
            return None

        # First check if it's a valid number (but keep as string for config storage)
        try:
            float(value)  # Validate it's a number
            return value  # Return as string for config flow compatibility
        except ValueError:
            pass  # Not a number, might be a template

        # Not a number, validate as template via HA's cv.template. It fetches
        # hass from the running event loop and passes it to Template(), avoiding
        # the "creates a template object without passing hass" deprecation.
        try:
            cv.template(value)
            return value  # Return original string for config storage
        except vol.Invalid as e:
            raise vol.Invalid(
                f"Value must be a number or valid template. "
                f"Template syntax error: {str(e)}"
            ) from e

    raise vol.Invalid(
        f"Value must be a number or template string, got {type(value).__name__}"
    )


def get_system_type_schema(default: str | None = None):
    """Get system type selection schema.

    Args:
        default: Optional default system type to preselect (used in reconfigure flow)

    Returns:
        vol.Schema with system type selection
    """
    return vol.Schema(
        {
            vol.Required(
                CONF_SYSTEM_TYPE,
                default=default if default is not None else vol.UNDEFINED,
            ): get_select_selector(
                options=[{"value": k, "label": v} for k, v in SYSTEM_TYPES.items()],
                mode=selector.SelectSelectorMode.LIST,
            ),
        }
    )


def _sensor_field(defaults: dict[str, Any] | None) -> vol.Optional:
    """The optional temperature sensor field, shared by every schema.

    The current value is only a suggestion: a default would put None into an
    empty form (rejected by the entity selector) and would refill a field the
    user emptied, so a climate device's own temperature could never be chosen
    over an old sensor.
    """
    sensor = (defaults or {}).get(CONF_SENSOR)
    return vol.Optional(
        CONF_SENSOR, description={"suggested_value": sensor} if sensor else None
    )


def get_base_schema():
    """Get base configuration schema with logically grouped fields."""
    return vol.Schema(
        {
            # Basic Information
            vol.Required(CONF_NAME): get_text_selector(),
            # Sensors
            vol.Optional(CONF_SENSOR): get_entity_selector(SENSOR_DOMAIN),
        }
    )


def get_tolerance_fields(
    hass=None,
    defaults: dict[str, Any] | None = None,
    include_heat_cool_tolerance: bool = False,
) -> dict[Any, Any]:
    """Get tolerance fields to be placed OUTSIDE sections (for UI pre-fill to work).

    Due to a Home Assistant frontend limitation, fields inside collapsible sections
    don't get pre-filled with default values. Tolerance fields are moved outside
    sections so users can see the default values.

    Args:
        hass: HomeAssistant instance for temperature unit detection
        defaults: Optional dict with default values to pre-fill the form
        include_heat_cool_tolerance: Whether to include heat/cool tolerance fields
            (True for heater_cooler and heat_pump, False for ac_only and simple_heater)

    Returns:
        Dictionary of tolerance schema fields
    """
    defaults = defaults or {}
    schema_dict = {}

    # Common tolerance fields (present in all system types)
    cold_tol_value = defaults.get(CONF_COLD_TOLERANCE, DEFAULT_TOLERANCE)
    hot_tol_value = defaults.get(CONF_HOT_TOLERANCE, DEFAULT_TOLERANCE)

    schema_dict[vol.Optional(CONF_COLD_TOLERANCE, default=cold_tol_value)] = (
        get_tolerance_selector(hass=hass, min_value=0, max_value=10, step=0.05)
    )

    schema_dict[vol.Optional(CONF_HOT_TOLERANCE, default=hot_tol_value)] = (
        get_tolerance_selector(hass=hass, min_value=0, max_value=10, step=0.05)
    )

    # Heat/Cool tolerance fields (only for heater_cooler and heat_pump)
    # These are optional overrides - only show default if user has set them
    if include_heat_cool_tolerance:
        heat_tol_value = defaults.get(CONF_HEAT_TOLERANCE)
        cool_tol_value = defaults.get(CONF_COOL_TOLERANCE)

        schema_dict[
            vol.Optional(
                CONF_HEAT_TOLERANCE,
                default=heat_tol_value if heat_tol_value is not None else vol.UNDEFINED,
            )
        ] = get_tolerance_selector(hass=hass, min_value=0, max_value=5.0, step=0.05)

        schema_dict[
            vol.Optional(
                CONF_COOL_TOLERANCE,
                default=cool_tol_value if cool_tol_value is not None else vol.UNDEFINED,
            )
        ] = get_tolerance_selector(hass=hass, min_value=0, max_value=5.0, step=0.05)

    return schema_dict


def get_timing_fields_for_section(
    defaults: dict[str, Any] | None = None,
    include_keep_alive: bool = True,
) -> dict[Any, Any]:
    """Get timing fields to be placed INSIDE the advanced section.

    These fields (min_cycle_duration, keep_alive) are less commonly changed,
    so they stay in the collapsible section. The default values still work
    when submitting, they just won't be visually pre-filled.

    Args:
        defaults: Optional dict with default values
        include_keep_alive: Whether to include keep_alive field

    Returns:
        Dictionary of timing schema fields for use in a section
    """
    defaults = defaults or {}
    schema_dict = {}

    # Convert seconds to duration dict format for DurationSelector
    # Handle both integer (seconds) and dict (already in duration format) values
    min_dur_value = defaults.get(CONF_MIN_DUR, 300)
    if isinstance(min_dur_value, dict):
        # Already in duration format (from storage deserialization)
        min_dur_default = min_dur_value
    else:
        # Convert from seconds or timedelta to duration dict
        if isinstance(min_dur_value, timedelta):
            min_dur_value = int(min_dur_value.total_seconds())
        min_dur_default = seconds_to_duration(min_dur_value)
    schema_dict[vol.Optional(CONF_MIN_DUR, default=min_dur_default)] = (
        get_time_selector(min_value=0, max_value=3600)
    )

    if include_keep_alive:
        keep_alive_value = defaults.get(CONF_KEEP_ALIVE, 300)
        if isinstance(keep_alive_value, dict):
            # Already in duration format (from storage deserialization)
            keep_alive_default = keep_alive_value
        else:
            # Convert from seconds or timedelta to duration dict
            if isinstance(keep_alive_value, timedelta):
                keep_alive_value = int(keep_alive_value.total_seconds())
            keep_alive_default = seconds_to_duration(keep_alive_value)
        schema_dict[vol.Optional(CONF_KEEP_ALIVE, default=keep_alive_default)] = (
            get_time_selector(min_value=0, max_value=3600)
        )

    return schema_dict


def get_basic_ac_schema(hass=None, defaults=None, include_name=True):
    """Get AC-only configuration schema with advanced settings in collapsible section."""
    defaults = defaults or {}
    core_schema = {}

    # Add name field if requested (for config flow, not options flow)
    if include_name:
        core_schema[
            vol.Required(
                CONF_NAME,
                default=defaults.get(CONF_NAME) if defaults else vol.UNDEFINED,
            )
        ] = get_text_selector()

    # Sensors
    core_schema[_sensor_field(defaults)] = get_entity_selector(SENSOR_DOMAIN)

    # Air conditioning switch (using heater field for backward compatibility)
    core_schema[
        vol.Required(
            CONF_HEATER,
            default=defaults.get(CONF_HEATER) if defaults else vol.UNDEFINED,
        )
    ] = get_entity_selector(allowed_domains(CONF_HEATER))

    # Tolerance fields OUTSIDE section (so defaults are pre-filled in UI)
    core_schema.update(
        get_tolerance_fields(
            hass=hass, defaults=defaults, include_heat_cool_tolerance=False
        )
    )

    # Timing fields in collapsible section (less commonly changed)
    timing_fields = get_timing_fields_for_section(
        defaults=defaults, include_keep_alive=True
    )
    if timing_fields:
        core_schema[vol.Optional("advanced_settings")] = section(
            vol.Schema(timing_fields), {"collapsed": True}
        )

    return vol.Schema(core_schema)


def get_simple_heater_schema(hass=None, defaults=None, include_name=True):
    """Get simple heater configuration schema with advanced settings in collapsible section."""
    defaults = defaults or {}
    core_schema = {}

    if include_name:
        # Basic Information
        core_schema[
            vol.Required(
                CONF_NAME,
                default=defaults.get(CONF_NAME) if defaults else vol.UNDEFINED,
            )
        ] = get_text_selector()

    # Sensors
    core_schema[_sensor_field(defaults)] = get_entity_selector(SENSOR_DOMAIN)

    # Heater switch
    core_schema[
        vol.Required(
            CONF_HEATER,
            default=defaults.get(CONF_HEATER) if defaults else vol.UNDEFINED,
        )
    ] = get_entity_selector(allowed_domains(CONF_HEATER))

    # Tolerance fields OUTSIDE section (so defaults are pre-filled in UI)
    core_schema.update(
        get_tolerance_fields(
            hass=hass, defaults=defaults, include_heat_cool_tolerance=False
        )
    )

    # Timing fields in collapsible section (less commonly changed)
    # Simple heater doesn't have keep_alive
    timing_fields = get_timing_fields_for_section(
        defaults=defaults, include_keep_alive=False
    )
    if timing_fields:
        core_schema[vol.Optional("advanced_settings")] = section(
            vol.Schema(timing_fields), {"collapsed": True}
        )

    return vol.Schema(core_schema)


def get_heater_cooler_schema(hass=None, defaults=None, include_name=True):
    """Get heater + cooler configuration schema with advanced settings in collapsible section."""
    defaults = defaults or {}
    core_schema = {}

    if include_name:
        # Basic Information
        core_schema[
            vol.Required(
                CONF_NAME,
                default=defaults.get(CONF_NAME) if defaults else vol.UNDEFINED,
            )
        ] = get_text_selector()

    # Sensors
    core_schema[_sensor_field(defaults)] = get_entity_selector(SENSOR_DOMAIN)

    # Heater switch
    core_schema[
        vol.Required(
            CONF_HEATER,
            default=defaults.get(CONF_HEATER) if defaults else vol.UNDEFINED,
        )
    ] = get_entity_selector(allowed_domains(CONF_HEATER))

    # Cooler switch
    core_schema[
        vol.Required(
            CONF_COOLER,
            default=defaults.get(CONF_COOLER) if defaults else vol.UNDEFINED,
        )
    ] = get_entity_selector(allowed_domains(CONF_COOLER))

    # Heat/Cool mode toggle
    core_schema[
        vol.Optional(
            CONF_HEAT_COOL_MODE,
            default=defaults.get(CONF_HEAT_COOL_MODE, False) if defaults else False,
        )
    ] = get_boolean_selector()

    # Tolerance fields OUTSIDE section (so defaults are pre-filled in UI)
    # Heater+cooler includes heat/cool tolerance overrides
    core_schema.update(
        get_tolerance_fields(
            hass=hass, defaults=defaults, include_heat_cool_tolerance=True
        )
    )

    # Timing fields in collapsible section (less commonly changed)
    # Heater+cooler doesn't have keep_alive
    timing_fields = get_timing_fields_for_section(
        defaults=defaults, include_keep_alive=False
    )
    if timing_fields:
        core_schema[vol.Optional("advanced_settings")] = section(
            vol.Schema(timing_fields), {"collapsed": True}
        )

    return vol.Schema(core_schema)


def get_heat_pump_schema(hass=None, defaults=None, include_name=True):
    """Get heat pump configuration schema with advanced settings in collapsible section.

    Heat pump uses a single heater switch for both heating and cooling modes.
    The heat_pump_cooling field is an entity_id of a sensor that indicates the cooling state.
    The sensor's state should be 'on' (cooling mode) or 'off' (heating mode).
    This allows the system to dynamically check if cooling is available.

    Args:
        hass: HomeAssistant instance for temperature unit detection
        defaults: Optional dict with default values to pre-fill the form
        include_name: Whether to include the name field (True for config flow, False for options flow)

    Returns:
        vol.Schema with heat pump configuration fields
    """
    defaults = defaults or {}
    core_schema = {}

    if include_name:
        # Basic Information
        core_schema[
            vol.Required(
                CONF_NAME,
                default=defaults.get(CONF_NAME) if defaults else vol.UNDEFINED,
            )
        ] = get_text_selector()

    # Sensors
    core_schema[_sensor_field(defaults)] = get_entity_selector(SENSOR_DOMAIN)

    # Heat pump switch (used for both heating and cooling)
    core_schema[
        vol.Required(
            CONF_HEATER,
            default=defaults.get(CONF_HEATER) if defaults else vol.UNDEFINED,
        )
    ] = get_entity_selector(allowed_domains(CONF_HEATER))

    # Heat pump cooling mode sensor - entity_id of a sensor that indicates cooling state
    # The sensor's state should be 'on' (cooling) or 'off' (heating)
    # Can be a sensor, binary_sensor, or input_boolean
    # This allows the system to dynamically check if cooling is available
    core_schema[
        vol.Optional(
            CONF_HEAT_PUMP_COOLING,
            default=defaults.get(CONF_HEAT_PUMP_COOLING) if defaults else vol.UNDEFINED,
        )
    ] = get_entity_selector([SENSOR_DOMAIN, BINARY_SENSOR_DOMAIN, INPUT_BOOLEAN_DOMAIN])

    # Tolerance fields OUTSIDE section (so defaults are pre-filled in UI)
    # Heat pump includes heat/cool tolerance overrides
    core_schema.update(
        get_tolerance_fields(
            hass=hass, defaults=defaults, include_heat_cool_tolerance=True
        )
    )

    # Timing fields in collapsible section (less commonly changed)
    # Heat pump doesn't have keep_alive
    timing_fields = get_timing_fields_for_section(
        defaults=defaults, include_keep_alive=False
    )
    if timing_fields:
        core_schema[vol.Optional("advanced_settings")] = section(
            vol.Schema(timing_fields), {"collapsed": True}
        )

    return vol.Schema(core_schema)


def get_grouped_schema(
    system_type: str,
    show_heater: bool = True,
    show_cooler: bool = True,
    show_aux_heater: bool = False,
    show_dryer: bool = False,
    show_dual_stage: bool = False,
    show_heat_pump_cooling: bool = False,
    show_ac_mode: bool = False,
    show_fan_mode: bool = False,
) -> vol.Schema:
    """Get grouped schema based on system type and selected options."""
    schema_dict = {}

    # Core entities based on system type
    if show_heater:
        schema_dict[vol.Required(CONF_HEATER)] = get_entity_selector(
            allowed_domains(CONF_HEATER)
        )

    if show_cooler:
        schema_dict[vol.Required(CONF_COOLER)] = get_entity_selector(
            allowed_domains(CONF_COOLER)
        )

    if show_aux_heater:
        schema_dict[vol.Optional(CONF_AUX_HEATER)] = get_entity_selector(
            allowed_domains(CONF_AUX_HEATER)
        )

    if show_dryer:
        schema_dict[vol.Required(CONF_DRYER)] = get_entity_selector(
            allowed_domains(CONF_DRYER)
        )

    # Special modes
    if show_dual_stage:
        schema_dict[vol.Optional(CONF_AUX_HEATING_DUAL_MODE, default=False)] = (
            get_boolean_selector()
        )

    if show_heat_pump_cooling:
        schema_dict[vol.Optional(CONF_HEAT_PUMP_COOLING, default=False)] = (
            get_boolean_selector()
        )

    if show_ac_mode:
        schema_dict[vol.Optional(CONF_AC_MODE, default=False)] = get_boolean_selector()

    if show_fan_mode:
        schema_dict[vol.Optional(CONF_FAN_MODE, default=False)] = get_boolean_selector()

    return vol.Schema(schema_dict)


def get_heating_schema():
    """Get heating-specific configuration schema."""
    return vol.Schema(
        {vol.Required(CONF_HEATER): get_entity_selector(allowed_domains(CONF_HEATER))}
    )


def get_cooling_schema():
    """Get cooling-specific configuration schema."""
    return vol.Schema(
        {vol.Required(CONF_COOLER): get_entity_selector(allowed_domains(CONF_COOLER))}
    )


def get_dual_stage_schema():
    """Get dual stage heating configuration schema."""
    return vol.Schema(
        {
            vol.Required(CONF_HEATER): get_entity_selector(
                allowed_domains(CONF_HEATER)
            ),
            vol.Optional(CONF_AUX_HEATER): get_entity_selector(
                allowed_domains(CONF_AUX_HEATER)
            ),
            vol.Optional(
                CONF_AUX_HEATING_DUAL_MODE, default=False
            ): get_boolean_selector(),
            vol.Optional(CONF_AUX_HEATING_TIMEOUT, default=15): get_time_selector(
                min_value=0, max_value=3600
            ),
            vol.Optional(
                CONF_AUX_HEATING_RESET, default=AUX_RESET_DAY
            ): get_select_selector(
                AUX_RESET_MODES, translation_key=CONF_AUX_HEATING_RESET
            ),
        }
    )


def get_floor_heating_schema(hass=None, defaults: dict[str, Any] | None = None):
    """Get floor heating configuration schema.

    Accepts an optional `defaults` mapping to pre-populate selectors (used by
    the options flow to show the currently configured floor sensor/limits).
    """
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Optional(
                CONF_FLOOR_SENSOR, default=defaults.get(CONF_FLOOR_SENSOR)
            ): get_entity_selector(SENSOR_DOMAIN),
            vol.Optional(
                CONF_MAX_FLOOR_TEMP, default=defaults.get(CONF_MAX_FLOOR_TEMP, 28)
            ): get_temperature_selector(hass=hass, min_value=5, max_value=35),
            vol.Optional(
                CONF_MIN_FLOOR_TEMP, default=defaults.get(CONF_MIN_FLOOR_TEMP, 5)
            ): get_temperature_selector(hass=hass, min_value=5, max_value=35),
            vol.Optional(
                CONF_FLOOR_TOLERANCE, default=defaults.get(CONF_FLOOR_TOLERANCE, 0)
            ): get_tolerance_selector(hass=hass, min_value=0, max_value=5, step=0.1),
            # No default: leaving it empty keeps comfort floor disabled.
            vol.Optional(
                CONF_COMFORT_FLOOR_TEMP,
                description={"suggested_value": defaults.get(CONF_COMFORT_FLOOR_TEMP)},
            ): get_temperature_selector(hass=hass, min_value=5, max_value=35),
            vol.Optional(
                CONF_COMFORT_FLOOR_MAX_AIR_OVERSHOOT,
                default=defaults.get(
                    CONF_COMFORT_FLOOR_MAX_AIR_OVERSHOOT,
                    DEFAULT_COMFORT_FLOOR_MAX_AIR_OVERSHOOT,
                ),
            ): get_tolerance_selector(hass=hass, min_value=0, max_value=5, step=0.1),
        }
    )


def get_climate_control_schema(
    config: dict[str, Any] | None = None, hass=None
) -> vol.Schema:
    """control_style plus the per-role offsets that apply to these roles.

    `config` is the merged current config: it decides which offset fields are
    shown (climate_control_keys) and supplies the defaults. An offset is a
    temperature delta, so its selector scales for Fahrenheit.
    """
    config = config or {}
    offset_selector = get_tolerance_selector(
        hass, min_value=-20, max_value=20, step=0.5
    )
    schema: dict[Any, Any] = {}
    for key in climate_control_keys(config):
        if key == CONF_CONTROL_STYLE:
            styles = [style.value for style in allowed_control_styles(config)]
            current = config.get(key, DEFAULT_CONTROL_STYLE)
            schema[
                vol.Required(
                    key, default=current if current in styles else DEFAULT_CONTROL_STYLE
                )
            ] = get_select_selector(styles, translation_key="control_style")
        elif key == CONF_FOLLOW_DEVICE_CHANGES:
            schema[
                vol.Optional(
                    key,
                    default=config.get(key, DEFAULT_FOLLOW_DEVICE_CHANGES),
                )
            ] = get_boolean_selector()
        else:
            schema[
                vol.Optional(key, default=config.get(key, DEFAULT_SETPOINT_OFFSET))
            ] = offset_selector
    return vol.Schema(schema)


def get_openings_toggle_schema():
    """Get openings toggle schema."""
    return vol.Schema({vol.Optional("openings", default=False): get_boolean_selector()})


def get_fan_toggle_schema():
    """Get fan toggle schema."""
    return vol.Schema({vol.Optional("fan", default=False): get_boolean_selector()})


def get_humidity_toggle_schema():
    """Get humidity toggle schema."""
    return vol.Schema({vol.Optional("humidity", default=False): get_boolean_selector()})


def get_features_schema(
    system_type: str | SystemType, defaults: dict[str, Any] | None = None
):
    """Get unified features selection schema for any system type.

    This replaces the individual get_ac_only_features_schema, get_simple_heater_features_schema,
    and get_system_features_schema functions with a single DRY implementation.

    Args:
        system_type: The type of system (SystemType enum value or string)
        defaults: Optional defaults dict to preselect features (for options flow)

    Returns:
        Schema with appropriate feature toggles based on system type
    """
    defaults = defaults or {}
    schema_dict: dict[Any, Any] = {}

    # Convert string to enum if needed
    if isinstance(system_type, str):
        try:
            system_type = SystemType(system_type)
        except ValueError:
            # Fallback for unknown system types
            system_type = SystemType.SIMPLE_HEATER

    # Define feature availability by system type
    system_features = {
        SystemType.AC_ONLY: ["fan", "humidity", "openings", "presets"],
        SystemType.SIMPLE_HEATER: ["floor_heating", "openings", "presets"],
        SystemType.HEATER_COOLER: [
            "floor_heating",
            "fan",
            "humidity",
            "openings",
            "presets",
        ],
        SystemType.HEAT_PUMP: [
            "floor_heating",
            "fan",
            "humidity",
            "openings",
            "presets",
        ],
        SystemType.DUAL_STAGE: ["floor_heating", "openings", "presets"],
    }

    # Get available features for this system type
    available_features = system_features.get(system_type, ["openings", "presets"])

    # Define feature order for consistent UI
    feature_order = [
        "floor_heating",
        "fan",
        "humidity",
        "openings",
        "presets",
    ]

    # Add features in defined order if they're available for this system
    for feature in feature_order:
        if feature in available_features:
            config_key = f"configure_{feature}"
            schema_dict[
                vol.Optional(config_key, default=bool(defaults.get(config_key, False)))
            ] = get_boolean_selector()

    return vol.Schema(schema_dict)


# Legacy functions for backward compatibility - these now delegate to the unified function
def get_ac_only_features_schema(defaults: dict[str, Any] | None = None):
    """Get AC only features selection schema.

    DEPRECATED: Use get_features_schema(SystemType.AC_ONLY, defaults) instead.
    """
    return get_features_schema(SystemType.AC_ONLY, defaults)


def get_simple_heater_features_schema(defaults: dict[str, Any] | None = None):
    """Get Simple Heater features selection schema.

    DEPRECATED: Use get_features_schema(SystemType.SIMPLE_HEATER, defaults) instead.
    """
    return get_features_schema(SystemType.SIMPLE_HEATER, defaults)


def get_system_features_schema(system_type: str):
    """Return a features-selection schema tailored to the given system type.

    DEPRECATED: Use get_features_schema(system_type) instead.
    """
    return get_features_schema(system_type)


def get_core_schema(
    system_type: str,
    defaults: dict[str, Any] | None = None,
    include_name: bool = True,
    hass=None,
):
    """Build the core configuration schema used by both config and options flows.

    This centralizes the field choices and selector types so config and options
    flows render the same UI. Pass `defaults` to populate selector defaults
    (used by options flow where current values exist). If `include_name` is
    False the name field is omitted (used by options flow).
    """
    defaults = defaults or {}
    schema_dict: dict[Any, Any] = {}

    # Base fields (name and sensor) — include name only for config flow
    if include_name:
        schema_dict[vol.Required(CONF_NAME, default=defaults.get(CONF_NAME))] = (
            get_text_selector()
        )

    schema_dict[_sensor_field(defaults)] = get_entity_selector(SENSOR_DOMAIN)

    # Core entities based on system type
    if system_type == "ac_only":
        # AC-only uses heater field for compatibility
        schema_dict[
            vol.Required(
                CONF_HEATER,
                default=defaults.get(CONF_HEATER) or defaults.get(CONF_COOLER),
            )
        ] = get_entity_selector(allowed_domains(CONF_HEATER))
    else:
        # Heater is required unless system explicitly hides it
        schema_dict[vol.Required(CONF_HEATER, default=defaults.get(CONF_HEATER))] = (
            get_entity_selector(allowed_domains(CONF_HEATER))
        )

        # Show cooler for systems that have separate cooler
        if system_type == "heater_cooler":
            schema_dict[
                vol.Optional(CONF_COOLER, default=defaults.get(CONF_COOLER))
            ] = get_entity_selector(allowed_domains(CONF_COOLER))

            # Expose heat/cool mode toggle when using the core schema for
            # heater+cooler combinations so the options flow (which often
            # renders the `basic` step) shows the translated label from
            # `translations/en.json` under the basic step.
            schema_dict[
                vol.Optional(
                    CONF_HEAT_COOL_MODE,
                    default=(
                        defaults.get(CONF_HEAT_COOL_MODE, False) if defaults else False
                    ),
                )
            ] = get_boolean_selector()

        # AC mode toggle (not for simple heater)
        if system_type != "simple_heater":
            schema_dict[
                vol.Optional(CONF_AC_MODE, default=defaults.get(CONF_AC_MODE, False))
            ] = get_boolean_selector()

        # Heat pump cooling toggle
        if system_type == "heat_pump":
            schema_dict[
                vol.Optional(
                    CONF_HEAT_PUMP_COOLING,
                    default=defaults.get(CONF_HEAT_PUMP_COOLING, False),
                )
            ] = get_boolean_selector()

    # Common tolerance/time options that were present in options flow core
    schema_dict[
        vol.Optional(
            CONF_COLD_TOLERANCE,
            default=defaults.get(CONF_COLD_TOLERANCE, DEFAULT_TOLERANCE),
        )
    ] = get_tolerance_selector(hass=hass, min_value=0, max_value=10, step=0.05)
    schema_dict[
        vol.Optional(
            CONF_HOT_TOLERANCE,
            default=defaults.get(CONF_HOT_TOLERANCE, DEFAULT_TOLERANCE),
        )
    ] = get_tolerance_selector(hass=hass, min_value=0, max_value=10, step=0.05)
    # Convert seconds to duration dict format for DurationSelector
    min_dur_default = (
        seconds_to_duration(defaults.get(CONF_MIN_DUR))
        if defaults.get(CONF_MIN_DUR)
        else None
    )
    if min_dur_default:
        schema_dict[vol.Optional(CONF_MIN_DUR, default=min_dur_default)] = (
            get_time_selector()
        )
    else:
        schema_dict[vol.Optional(CONF_MIN_DUR)] = get_time_selector()

    return vol.Schema(schema_dict)


def get_openings_selection_schema(
    collected_config: dict[str, Any] = None, defaults: list[str] = None
):
    """Get schema for selecting opening entities."""
    # log the defaults
    _LOGGER.debug("Openings selection defaults: %s", defaults)
    return vol.Schema(
        {
            vol.Optional(
                "selected_openings", default=defaults or []
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain=[INPUT_BOOLEAN_DOMAIN, BINARY_SENSOR_DOMAIN, SWITCH_DOMAIN],
                    multiple=True,
                )
            ),
        }
    )


def get_openings_schema(selected_entities: list[str]):
    """Get schema for configuring opening timeouts."""
    schema_dict = {}
    # Group each opening's timeout fields into a collapsible section so the UI
    # shows a separate, optional group per selected entity. Section keys are
    # generated from the entity id (e.g. "binary_sensor.front_door_timeouts").
    # Static translations may be provided in the integration `translations/en.json`
    # under the `config.step.openings_config.sections` mapping if desired.
    for entity_id in selected_entities:
        inner_schema = vol.Schema(
            {
                vol.Optional("timeout_open", default=30): get_time_selector(
                    min_value=0, max_value=3600
                ),
                vol.Optional("timeout_close", default=30): get_time_selector(
                    min_value=0, max_value=3600
                ),
            }
        )

        # Use a section keyed by the entity id + suffix so each entity has its
        # own collapsible group in the frontend. Start open by default.
        section_key = vol.Optional(entity_id)
        schema_dict[section_key] = section(inner_schema, {"collapsed": False})

    return vol.Schema(schema_dict)


def get_fan_schema(hass=None, defaults: dict[str, Any] | None = None):
    """Get fan configuration schema.

    Args:
        hass: HomeAssistant instance for temperature unit detection
        defaults: Optional defaults dict to pre-populate selectors (used by options flow)

    Returns:
        Schema with fan configuration fields
    """
    defaults = defaults or {}
    # A fan on the same climate as the cooler/heater cannot run alongside it; the
    # runtime forces these off, so the form does not offer them on.

    _LOGGER.debug(
        "get_fan_schema called with defaults: fan=%s, fan_mode=%s, fan_on_with_ac=%s, fan_air_outside=%s",
        defaults.get(CONF_FAN),
        defaults.get(CONF_FAN_MODE),
        defaults.get(CONF_FAN_ON_WITH_AC),
        defaults.get(CONF_FAN_AIR_OUTSIDE),
    )

    return vol.Schema(
        {
            vol.Required(CONF_FAN, default=defaults.get(CONF_FAN)): get_entity_selector(
                allowed_domains(CONF_FAN)
            ),
            vol.Optional(
                CONF_FAN_MODE, default=defaults.get(CONF_FAN_MODE, False)
            ): get_boolean_selector(),
            vol.Optional(
                CONF_FAN_ON_WITH_AC,
                default=defaults.get(CONF_FAN_ON_WITH_AC, True)
                and not fan_shares_cooler(defaults),
            ): get_boolean_selector(),
            vol.Optional(
                CONF_FAN_ON_WITH_HEATER,
                default=defaults.get(CONF_FAN_ON_WITH_HEATER, False)
                and not fan_shares_heater(defaults),
            ): get_boolean_selector(),
            vol.Optional(
                CONF_FAN_AIR_OUTSIDE, default=defaults.get(CONF_FAN_AIR_OUTSIDE, False)
            ): get_boolean_selector(),
            vol.Optional(
                CONF_FAN_HOT_TOLERANCE,
                default=defaults.get(CONF_FAN_HOT_TOLERANCE, 0.5),
            ): get_tolerance_selector(
                hass=hass, min_value=0.1, max_value=10.0, step=0.05
            ),
            vol.Optional(
                CONF_FAN_HOT_TOLERANCE_TOGGLE,
                default=defaults.get(CONF_FAN_HOT_TOLERANCE_TOGGLE, vol.UNDEFINED),
            ): get_entity_selector([INPUT_BOOLEAN_DOMAIN, BINARY_SENSOR_DOMAIN]),
        }
    )


def get_humidity_schema(defaults: dict[str, Any] | None = None):
    """Get humidity configuration schema.

    Args:
        defaults: Optional defaults dict to pre-populate selectors (used by options flow)

    Returns:
        Schema with humidity configuration fields
    """
    defaults = defaults or {}

    return vol.Schema(
        {
            vol.Required(
                CONF_HUMIDITY_SENSOR, default=defaults.get(CONF_HUMIDITY_SENSOR)
            ): get_entity_selector(SENSOR_DOMAIN),
            vol.Optional(
                CONF_DRYER, default=defaults.get(CONF_DRYER)
            ): get_entity_selector(allowed_domains(CONF_DRYER)),
            vol.Optional(
                CONF_TARGET_HUMIDITY, default=defaults.get(CONF_TARGET_HUMIDITY, 50)
            ): get_percentage_selector(),
            vol.Optional(
                CONF_DRY_TOLERANCE, default=defaults.get(CONF_DRY_TOLERANCE, 3)
            ): get_percentage_selector(max_value=20),
            vol.Optional(
                CONF_MOIST_TOLERANCE, default=defaults.get(CONF_MOIST_TOLERANCE, 3)
            ): get_percentage_selector(max_value=20),
            vol.Optional(
                CONF_MIN_HUMIDITY, default=defaults.get(CONF_MIN_HUMIDITY, 30)
            ): get_percentage_selector(),
            vol.Optional(
                CONF_MAX_HUMIDITY, default=defaults.get(CONF_MAX_HUMIDITY, 99)
            ): get_percentage_selector(),
        }
    )


def get_additional_sensors_schema():
    """Get additional sensors configuration schema."""
    return vol.Schema(
        {vol.Optional(CONF_OUTSIDE_SENSOR): get_entity_selector(SENSOR_DOMAIN)}
    )


def get_heat_cool_mode_schema():
    """Get heat/cool mode configuration schema."""
    return vol.Schema(
        {vol.Optional(CONF_HEAT_COOL_MODE, default=False): get_boolean_selector()}
    )


def get_advanced_settings_schema(hass=None):
    """Get advanced settings configuration schema."""
    return vol.Schema(
        {
            vol.Optional(CONF_MIN_TEMP, default=7): get_temperature_selector(
                hass=hass, min_value=5, max_value=35
            ),
            vol.Optional(CONF_MAX_TEMP, default=35): get_temperature_selector(
                hass=hass, min_value=5, max_value=50
            ),
            vol.Optional(CONF_TARGET_TEMP, default=20): get_temperature_selector(
                hass=hass, min_value=5, max_value=35
            ),
            vol.Optional(CONF_TARGET_TEMP_HIGH, default=26): get_temperature_selector(
                hass=hass, min_value=5, max_value=35
            ),
            vol.Optional(CONF_TARGET_TEMP_LOW, default=21): get_temperature_selector(
                hass=hass, min_value=5, max_value=35
            ),
            vol.Optional(
                CONF_COLD_TOLERANCE, default=DEFAULT_TOLERANCE
            ): get_tolerance_selector(hass=hass, min_value=0, max_value=10, step=0.05),
            vol.Optional(
                CONF_HOT_TOLERANCE, default=DEFAULT_TOLERANCE
            ): get_tolerance_selector(hass=hass, min_value=0, max_value=10, step=0.05),
            vol.Optional(
                CONF_HEAT_TOLERANCE, default=DEFAULT_TOLERANCE
            ): get_tolerance_selector(hass=hass, min_value=0, max_value=5.0, step=0.05),
            vol.Optional(
                CONF_COOL_TOLERANCE, default=DEFAULT_TOLERANCE
            ): get_tolerance_selector(hass=hass, min_value=0, max_value=5.0, step=0.05),
            # Convert seconds to duration dict format for DurationSelector
            vol.Optional(
                CONF_MIN_DUR, default=seconds_to_duration(300)
            ): get_time_selector(min_value=0, max_value=3600),
            vol.Optional(
                CONF_KEEP_ALIVE, default=seconds_to_duration(300)
            ): get_time_selector(min_value=0, max_value=3600),
            vol.Optional(CONF_PRECISION, default=0.1): get_select_selector(
                options=[
                    {"value": "0.1", "label": "0.1"},
                    {"value": "0.5", "label": "0.5"},
                    {"value": "1.0", "label": "1.0"},
                ]
            ),
            vol.Optional(CONF_TEMP_STEP, default=1): get_select_selector(
                options=[
                    {"value": "1", "label": "1"},
                    {"value": "0.5", "label": "0.5"},
                ]
            ),
        }
    )


def get_preset_selection_schema(defaults: list[str] | None = None):
    """Get preset selection schema.

    Accepts an optional list of preset keys to preselect in the multi-select
    selector (used by the options flow to pre-check presets that have
    configuration data stored in the entry).
    """
    # Load translation labels from cached translations
    labels: dict[str, str] = {}
    try:
        trans = _load_translations()

        # Support a shared/common section so translations can be reused
        # between config and options flows to avoid duplication.
        shared = (
            trans.get("shared", {})
            .get("step", {})
            .get("preset_selection", {})
            .get("data", {})
        ) or {}
        common = (
            trans.get("common", {})
            .get("step", {})
            .get("preset_selection", {})
            .get("data", {})
        ) or {}

        config_labels = (
            trans.get("config", {})
            .get("step", {})
            .get("preset_selection", {})
            .get("data", {})
        ) or {}
        options_labels = (
            trans.get("options", {})
            .get("step", {})
            .get("preset_selection", {})
            .get("data", {})
        ) or {}

        # Merge with priority: shared/common < config < options
        merged: dict[str, str] = {}
        merged.update(shared)
        merged.update(common)
        merged.update(config_labels)
        merged.update(options_labels)
        labels = merged
    except Exception:
        labels = {}

    options = []
    for display_name, config_key in CONF_PRESETS.items():
        # Use translation label if available, fall back to a title-cased display name
        label = labels.get(display_name, display_name.replace("_", " ").title())
        # Use config_key as value (e.g., "anti_freeze") so defaults matching works correctly
        options.append({"value": config_key, "label": label})

    return vol.Schema(
        {
            vol.Optional("presets", default=defaults or []): get_multi_select_selector(
                options=options
            ),
        }
    )


def get_presets_schema(user_input: dict[str, Any]) -> vol.Schema:
    """Get presets configuration schema based on selected presets.

    This function accepts multiple input shapes to remain backward compatible:
    - New multi-select format: user_input["presets"] -> list[str] or list[dict(value,label)]
    - Old boolean format: user_input contains keys per-preset (either preset key or internal name) set to True
    """
    schema_dict = {}

    # Defensive: user_input may be None or empty
    if not user_input:
        selected_presets: list[str] = []
    else:
        # Prefer explicit 'presets' key produced by the multi-select selector
        if "presets" in user_input:
            raw = user_input.get("presets") or []
            # Normalize entries: allow list of strings or list of option dicts
            selected_presets = [
                (item["value"] if isinstance(item, dict) and "value" in item else item)
                for item in raw
            ]
        else:
            # Fallback: detect old boolean format. CONF_PRESETS maps display->internal names.
            selected_presets = []
            for preset_key, internal_name in CONF_PRESETS.items():
                if user_input.get(preset_key) or user_input.get(internal_name):
                    selected_presets.append(preset_key)

    # Determine if heat_cool (range / dual-setpoint) mode is enabled in the
    # provided context/user_input. Support both the explicit boolean flag and
    # the inferred case where target ranges are configured. The latter matters
    # for system types (e.g. AC-only) that drive range mode purely via
    # target_temp_low/high without the heat_cool_mode flag — otherwise the
    # preset form shows a single temp field and switching presets does nothing
    # (issue #592). This mirrors FeatureManager.is_configured_for_heat_cool_mode.
    heat_cool_enabled = False
    try:
        # user_input may include the raw flag or the internal config mapping
        if user_input:
            # Direct key
            if user_input.get(CONF_HEAT_COOL_MODE) is True:
                heat_cool_enabled = True
            # Older/alternate keys may exist in user_input or context
            # Check for truthy values on any known heat_cool related keys
            if any(user_input.get(k) for k in ("heat_cool_mode",)):
                heat_cool_enabled = True
            # Inferred range mode: both target setpoints configured.
            if (
                user_input.get(CONF_TARGET_TEMP_LOW) is not None
                and user_input.get(CONF_TARGET_TEMP_HIGH) is not None
            ):
                heat_cool_enabled = True
    except Exception:
        heat_cool_enabled = False

    for preset in selected_presets:
        # Handle both display names (keys) and config keys (values) from CONF_PRESETS
        # The multi-select now returns config keys, but old code may still use display names
        if preset in CONF_PRESETS:
            # preset is a display name (e.g., "Anti Freeze")
            # Get the normalized config key (e.g., "anti_freeze")
            preset_key = CONF_PRESETS[preset]
        elif preset in CONF_PRESETS.values():
            # preset is already a config key (e.g., "anti_freeze")
            preset_key = preset
        else:
            # Unknown preset, skip it
            continue

        # When heat_cool_mode is enabled, render dual fields (low/high)
        if heat_cool_enabled:
            # Use TextSelector to accept both numbers and template strings
            # Note: Validation happens in the flow handler, not in schema
            # Defaults must be strings to match TextSelector type
            # Extract existing values from user_input, or use fallback defaults
            existing_temp_low = user_input.get(f"{preset_key}_temp_low", "20")
            existing_temp_high = user_input.get(f"{preset_key}_temp_high", "24")
            # Ensure defaults are strings
            if not isinstance(existing_temp_low, str):
                existing_temp_low = str(existing_temp_low)
            if not isinstance(existing_temp_high, str):
                existing_temp_high = str(existing_temp_high)

            schema_dict[
                vol.Optional(f"{preset_key}_temp_low", default=existing_temp_low)
            ] = selector.TextSelector(
                selector.TextSelectorConfig(
                    multiline=False,
                    type=selector.TextSelectorType.TEXT,
                )
            )
            schema_dict[
                vol.Optional(f"{preset_key}_temp_high", default=existing_temp_high)
            ] = selector.TextSelector(
                selector.TextSelectorConfig(
                    multiline=False,
                    type=selector.TextSelectorType.TEXT,
                )
            )
        else:
            # Backwards compatible single-temp field
            # Use TextSelector to accept both numbers and template strings
            # Note: Validation happens in the flow handler, not in schema
            # Defaults must be strings to match TextSelector type
            # Extract existing value from user_input, or use fallback default
            existing_temp = user_input.get(f"{preset_key}_temp", "20")
            # Ensure default is a string
            if not isinstance(existing_temp, str):
                existing_temp = str(existing_temp)

            schema_dict[vol.Optional(f"{preset_key}_temp", default=existing_temp)] = (
                selector.TextSelector(
                    selector.TextSelectorConfig(
                        multiline=False,
                        type=selector.TextSelectorType.TEXT,
                    )
                )
            )

    return vol.Schema(schema_dict)
