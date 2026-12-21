from abc import ABC, abstractmethod
from contextlib import asynccontextmanager
from datetime import timedelta
import logging

from homeassistant.components.climate import HVACAction, HVACMode
from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, State, callback

from ..hvac_action_reason.hvac_action_reason import HVACActionReason
from ..managers.environment_manager import TargetTemperatures

_LOGGER = logging.getLogger(__name__)


class ControlableHVACDevice(ABC):

    hsss: HomeAssistant
    entity_id: str
    hvac_modes: list[HVACMode]

    # Hold list for functions to call on remove.
    _on_remove: list[CALLBACK_TYPE] | None = None

    _context = Context | None
    _hvac_mode: HVACMode
    _HVACActionReason: HVACActionReason

    @abstractmethod
    async def async_control_hvac(self, time=None, force=False):
        pass

    @abstractmethod
    def get_device_ids(self) -> list[str]:
        pass

    @property
    def hvac_mode(self) -> HVACMode:
        return self._hvac_mode

    @property
    def hvac_action(self) -> HVACAction:
        """concrete implementations should return the current hvac action of the device."""
        pass

    @hvac_mode.setter
    def hvac_mode(self, hvac_mode: HVACMode):
        _LOGGER.debug("%s: Setting hvac mode to %s", self.__class__.__name__, hvac_mode)
        self._hvac_mode = hvac_mode

    async def async_keep_alive_off(self) -> None:
        """A keep-alive tick while Off: resend turn_off whether or not it looks active."""
        await self.async_turn_off()

    def ports(self) -> list:
        """The entity ports of this device and its sub-devices."""
        return []

    @asynccontextmanager
    async def control_pass(self):
        """Bracket one control run (set mode / control). Nothing to do by default."""
        yield

    async def async_set_hvac_mode(self, hvac_mode: HVACMode, force: bool = True):
        _LOGGER.info("Setting hvac mode to %s of %s", hvac_mode, self.hvac_modes)
        if hvac_mode in self.hvac_modes:
            self.hvac_mode = hvac_mode
        else:
            self.hvac_mode = HVACMode.OFF

        if self.hvac_mode == HVACMode.OFF:
            await self.async_stop()
            self._hvac_action_reason = HVACActionReason.NONE
        else:
            await self.async_control_hvac(force=force)

        _LOGGER.info("Hvac mode set to %s", self._hvac_mode)

    def async_on_remove(self, func: CALLBACK_TYPE) -> None:
        """Add a function to call when entity is removed or not added."""
        if self._on_remove is None:
            self._on_remove = []
        self._on_remove.append(func)

    @callback
    def on_entity_state_change(self, entity_id: str, new_state: State) -> None:
        """Handle entity state changes. Currently only for specific cases when the devices needs
        to be updated based on the state of another entity."""
        pass

    @callback
    def call_on_remove_callbacks(self) -> None:
        """Call callbacks registered by async_on_remove."""
        if self._on_remove is None:
            return
        while self._on_remove:
            self._on_remove.pop()()

    @abstractmethod
    def set_context(self, context: Context):
        pass

    @abstractmethod
    async def async_on_startup(self):
        pass

    @abstractmethod
    async def _async_check_device_initial_state(self) -> None:
        pass

    @abstractmethod
    async def async_turn_on(self):
        """Concrete implementations should turn the device on."""
        pass

    @abstractmethod
    async def async_turn_off(self):
        pass

    @abstractmethod
    def release(self) -> None:
        """The thermostat is being removed: release shared resources."""

    @abstractmethod
    async def async_stop(self, *, keep_alive: bool = False):
        """DST is Off: concrete implementations must leave the device off."""

    @abstractmethod
    def is_active(self) -> bool:
        pass

    @property
    def HVACActionReason(self) -> HVACActionReason:
        return self._hvac_action_reason

    @HVACActionReason.setter
    def HVACActionReason(self, hvac_action_reason: HVACActionReason):
        self._hvac_action_reason = hvac_action_reason

    def min_cycle_hold(self) -> timedelta | None:
        """How long to wait before an emergency stop is allowed; None = stop now."""
        return None

    async def async_turn_off_unless_used(
        self, in_use: set[str], bypass_min_cycle: bool = True
    ) -> bool:
        """Turn off, unless an entity we own is in use by the active device.

        Wrappers can share an actuator - a heater wrapper and a cooler wrapper
        may hold the same fan - so stopping a wrapper wholesale would switch
        off an entity the running mode still needs (#637).
        """
        if set(self.get_device_ids()) & in_use:
            return True
        # False only when the minimum cycle held the stop.
        return (
            await self.async_turn_off(bypass_min_cycle=bypass_min_cycle)
        ) is not False

    def reset_hvac_action_reason(self) -> None:
        """Forget why the device last acted.

        The reason is sticky - it is only rewritten when a controller
        actually acts - so after something external stops the device (an
        emergency stop, say) the stored reason no longer describes reality
        and would be republished by the next control run that decides to do
        nothing. Implementations must clear every copy they hold.
        """
        self._hvac_action_reason = HVACActionReason.NONE

    def on_entity_state_changed(self, entity_id: str, new_state: State) -> None:
        """Handle entity state changes. Currently only for specific cases when the devices needs"""
        pass

    def on_target_temperature_change(self, temperatures: TargetTemperatures) -> None:
        """Handle target temperature changes."""
        pass
