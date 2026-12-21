from contextlib import asynccontextmanager
from datetime import timedelta
import logging
from typing import Callable

from homeassistant.components.climate import HVACAction, HVACMode
from homeassistant.core import Context, HomeAssistant, State, callback

from ..hvac_action_reason.hvac_action_reason import HVACActionReason
from ..hvac_device.controllable_hvac_device import ControlableHVACDevice
from ..hvac_device.hvac_device import HVACDevice
from ..managers.environment_manager import EnvironmentManager
from ..managers.feature_manager import FeatureManager
from ..managers.opening_manager import OpeningManager

_LOGGER = logging.getLogger(__name__)


class MultiHvacDevice(HVACDevice, ControlableHVACDevice):

    hvac_devices = []

    def __init__(
        self,
        hass: HomeAssistant,
        devices: list[ControlableHVACDevice],
        initial_hvac_mode: HVACMode,
        environment: EnvironmentManager,
        openings: OpeningManager,
        features: FeatureManager,
    ) -> None:
        super().__init__(
            hass,
            environment,
            openings,
        )
        self._device_type = self.__class__.__name__

        self._features = features

        self.hvac_devices = devices

        self.init_hvac_modes(devices)

        self.set_initial_hvac_mode(initial_hvac_mode)

    def set_context(self, context: Context):
        for device in self.hvac_devices:
            device.set_context(context)

    # override
    def reset_hvac_action_reason(self) -> None:
        """Clear the reason on every sub-device as well as our own."""
        super().reset_hvac_action_reason()
        for device in self.hvac_devices:
            device.reset_hvac_action_reason()

    # override
    async def async_turn_off_unless_used(
        self, in_use: set[str], bypass_min_cycle: bool = True
    ) -> bool:
        """Push the check down to the sub-devices so shared ones are spared."""
        stopped = True
        for device in self.hvac_devices:
            if not await device.async_turn_off_unless_used(in_use, bypass_min_cycle):
                stopped = False
        return stopped

    @callback
    def on_entity_state_changed(self, entity_id: str, new_state: State) -> None:
        """Forward state-change notifications to every sub-device.

        Sub-devices (e.g. HeatPumpDevice) may need entity state changes to
        update their own ``hvac_modes``. After delegating, re-merge the
        combined mode list so the climate entity sees the latest set.
        """
        for device in self.hvac_devices:
            device.on_entity_state_changed(entity_id, new_state)
        self.init_hvac_modes(self.hvac_devices)

        # A sub-device may have swapped its mode in response to the state
        # change (e.g. a wrapped HeatPumpDevice swaps HEAT<->COOL when its
        # heat_pump_cooling entity toggles). When that removes the wrapper's
        # current mode from the merged list, follow the sub-device so the
        # climate entity reports the new mode instead of staying stuck on the
        # old one (issue #597).
        if (
            self._hvac_mode is not None
            and self._hvac_mode != HVACMode.OFF
            and self._hvac_mode not in self.hvac_modes
        ):
            for device in self.hvac_devices:
                device_mode = device.hvac_mode
                if (
                    device_mode is not None
                    and device_mode != HVACMode.OFF
                    and device_mode in self.hvac_modes
                ):
                    _LOGGER.debug(
                        "Re-syncing wrapper hvac mode %s -> %s after sub-device swap",
                        self._hvac_mode,
                        device_mode,
                    )
                    self._hvac_mode = device_mode
                    break

    def get_device_ids(self) -> list[str]:
        device_ids = []
        for device in self.hvac_devices:
            device_ids += device.get_device_ids()

        # One entity can back several roles; listen to it once.
        return list(dict.fromkeys(device_ids))

    def set_initial_hvac_mode(self, initial_hvac_mode: HVACMode):
        if initial_hvac_mode in self.hvac_modes:
            self._hvac_mode = initial_hvac_mode
            self.set_sub_devices_hvac_mode(initial_hvac_mode)
        else:
            self._hvac_mode = None

    @property
    def is_active(self) -> bool:
        for device in self.hvac_devices:
            if device.is_active:
                return True
        return False

    @property
    def hvac_mode(self) -> HVACMode:
        return self._hvac_mode

    @hvac_mode.setter
    def hvac_mode(self, hvac_mode: HVACMode):
        self._hvac_mode = hvac_mode
        self.set_sub_devices_hvac_mode(hvac_mode)

    @property
    def hvac_action(self) -> HVACAction:
        if self.hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        for device in self.hvac_devices:
            if device.hvac_action != HVACAction.IDLE and device.is_active:
                return device.hvac_action

        return HVACAction.IDLE

    def set_sub_devices_hvac_mode(self, hvac_mode: HVACMode) -> None:
        _LOGGER.debug("Setting sub devices hvac mode to %s", hvac_mode)
        for device in self.hvac_devices:
            if hvac_mode in device.hvac_modes:
                device.hvac_mode = hvac_mode

    async def async_set_hvac_mode(self, hvac_mode: HVACMode, force: bool = True):
        # The pass belongs to the device: whoever calls, a role stop on a shared
        # climate waits for the end of the run (passes nest).
        async with self.control_pass():
            await self._async_set_hvac_mode(hvac_mode, force)

    async def _async_set_hvac_mode(self, hvac_mode: HVACMode, force: bool):
        _LOGGER.info(
            "Attempting to set hvac mode to %s of %s", hvac_mode, self.hvac_modes
        )

        # sub function to handle off hvac mode
        @callback
        async def _async_handle_off_mode(*_) -> None:
            self.hvac_mode = HVACMode.OFF
            await self.async_turn_off()
            self._hvac_action_reason = HVACActionReason.NONE

        if hvac_mode not in self.hvac_modes:
            _LOGGER.debug("Hvac mode %s is not in %s", hvac_mode, self.hvac_modes)
            await _async_handle_off_mode()
            return

        if hvac_mode == HVACMode.OFF:
            await _async_handle_off_mode()
            return

        _LOGGER.debug("hvac mode found")
        self.hvac_mode = hvac_mode

        self.set_sub_devices_hvac_mode(hvac_mode)

        await self.async_control_hvac(force=force)

        _LOGGER.info("Hvac mode set to %s", self._hvac_mode)

    async def async_control_hvac(self, time=None, force: bool = False):
        async with self.control_pass():
            await self._async_control_hvac(time, force)

    async def _async_control_hvac(self, time=None, force: bool = False):
        _LOGGER.debug(
            "Controlling hvac %s, time: %s, force: %s", self._hvac_mode, time, force
        )
        if self._hvac_mode == HVACMode.OFF:
            await self.async_turn_off_all(time)
            return

        if self._hvac_mode not in self.hvac_modes and self._hvac_mode is not None:
            _LOGGER.warning("Invalid HVAC mode: %s", self._hvac_mode)
            return

        # Stop the devices that do not handle this mode before running the one
        # that does, and spare any entity the handling device also owns: a
        # heater wrapper and a cooler wrapper may hold the same fan, and
        # stopping one would switch that fan off (#637).
        in_use = {
            port.entity_id
            for device in self.hvac_devices
            if self.hvac_mode in device.hvac_modes
            for port in device.ports()
            # A climate's stop is scoped to the role's own mode, so sharing one
            # needs no protection (and would leave it in the old mode).
            if not port.role_scoped
        }

        held = False
        for device in self.hvac_devices:
            if self.hvac_mode not in device.hvac_modes and device.is_active:
                if not await device.async_turn_off_unless_used(
                    in_use, bypass_min_cycle=force
                ):
                    held = True

        # A hand-over waits for the outgoing device's minimum cycle: starting
        # the new one now would run both. Retried on the next control run.
        if held:
            return

        for device in self.hvac_devices:
            if self.hvac_mode in device.hvac_modes:
                await device.async_control_hvac(time, force)
                self._hvac_action_reason = device.HVACActionReason

    async def async_on_startup(self, async_write_ha_state_cb: Callable = None):
        self._async_write_ha_state_cb = async_write_ha_state_cb
        for device in self.hvac_devices:
            await device.async_on_startup(async_write_ha_state_cb)

    async def async_turn_on(self):
        await self.async_control_hvac(force=True)

    def min_cycle_hold(self) -> timedelta | None:
        holds = [h for d in self.hvac_devices if (h := d.min_cycle_hold())]
        return min(holds) if holds else None

    async def async_turn_off(self):
        await self.async_turn_off_all(time=None)

    async def async_keep_alive_off(self) -> None:
        # A wrapper is not stopped by a tick: each sub-device decides for itself
        # (a switch resends turn_off, a climate is left alone).
        for device in self.hvac_devices:
            await device.async_keep_alive_off()

    def release(self) -> None:
        for device in self.hvac_devices:
            device.release()

    def ports(self) -> list:
        return [port for device in self.hvac_devices for port in device.ports()]

    @asynccontextmanager
    async def control_pass(self):
        """Hold back the role stops on shared climates until the run is over.

        A climate holds one mode, so setting a role's mode replaces the previous
        one. Stopping the old role first only adds a turn_off that a real device
        can apply after the new mode. Within a run the stops are collected; at the
        end they are sent only if no mode was set meanwhile and the climate is
        still in the stopped role's mode. Passes nest.
        """
        ports = [port for port in self.ports() if port.role_scoped]
        for port in ports:
            port.begin_pass()
        try:
            yield
        finally:
            for port in ports:
                await port.end_pass()

    async def async_stop(self, *, keep_alive: bool = False):
        for device in self.hvac_devices:
            await device.async_stop(keep_alive=keep_alive)

    async def async_turn_off_all(self, time):
        for device in self.hvac_devices:
            if time is not None:
                # A keep-alive tick: one turn_off, whether or not it looks active.
                await device.async_keep_alive_off()
            else:
                await device.async_stop()

    async def _async_check_device_initial_state(self) -> None:
        """Child devices on_startup handles this."""
        pass
