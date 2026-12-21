from datetime import timedelta
import logging
from typing import Callable

from ..hvac_action_reason.hvac_action_reason import HVACActionReason
from ..hvac_controller.generic_controller import GenericHvacController
from ..hvac_controller.hvac_controller import HvacEnvStrategy
from ..hvac_device.entity_port import EntityPort
from ..managers.environment_manager import EnvironmentManager
from ..managers.opening_manager import OpeningManager

_LOGGER = logging.getLogger(__name__)


class HeaterHvacConroller(GenericHvacController):

    def __init__(
        self,
        port: EntityPort,
        min_cycle_duration: timedelta,
        environment: EnvironmentManager,
        openings: OpeningManager,
        turn_on_callback: Callable,
        turn_off_callback: Callable,
    ) -> None:
        super().__init__(
            port,
            min_cycle_duration,
            environment,
            openings,
            turn_on_callback,
            turn_off_callback,
        )

    # override
    async def async_control_device_when_on(
        self,
        strategy: HvacEnvStrategy,
        any_opening_open: bool,
        time=None,
    ) -> None:
        """Check if we need to turn heating on or off when theheater is on."""

        _LOGGER.info("%s Controlling hvac while on", self.__class__.__name__)

        too_hot = strategy.hvac_goal_reached
        is_floor_hot = self._environment.is_floor_hot
        safety = any_opening_open or is_floor_hot
        is_floor_cold = self._environment.is_floor_cold

        _LOGGER.debug("_async_control_device_when_on, floor cold: %s", is_floor_cold)
        _LOGGER.debug("_async_control_device_when_on, floor hot: %s", is_floor_hot)
        _LOGGER.debug("_async_control_device_when_on, too_hot: %s", too_hot)

        if self.stop_held_by_min_cycle(safety):
            _LOGGER.debug("Not stopping %s: minimum cycle", self.entity_id)
        elif ((too_hot or is_floor_hot) or any_opening_open) and not is_floor_cold:
            _LOGGER.debug("Turning off heater %s", self.entity_id)

            await self.async_turn_off_callback(bypass_min_cycle=safety)

            if too_hot:
                self._hvac_action_reason = HVACActionReason.TARGET_TEMP_REACHED
            if is_floor_hot:
                self._hvac_action_reason = HVACActionReason.OVERHEAT
            if any_opening_open:
                self._hvac_action_reason = HVACActionReason.OPENING

        elif time is not None and not any_opening_open and not is_floor_hot:
            # The time argument is passed only in keep-alive case
            _LOGGER.info(
                "Keep-alive - Turning on heater (from active) %s",
                self.entity_id,
            )
            self._hvac_action_reason = strategy.goal_not_reached_reason()
            await self.async_turn_on_callback()

        elif not is_floor_cold and strategy.hvac_goal_not_reached:
            # Still heating: refresh why (air target vs comfort floor).
            self._hvac_action_reason = strategy.goal_not_reached_reason()

    # override
    async def async_control_device_when_off(
        self,
        strategy: HvacEnvStrategy,
        any_opening_open: bool,
        time=None,
    ) -> None:
        """Check if we need to turn heating on or off when the heater is off."""
        _LOGGER.info("%s Controlling hvac while off", self.__class__.__name__)

        too_cold = strategy.hvac_goal_not_reached
        _LOGGER.debug("too_cold: %s", strategy.hvac_goal_reached)

        is_floor_hot = self._environment.is_floor_hot
        safety = any_opening_open or is_floor_hot
        is_floor_cold = self._environment.is_floor_cold

        if (
            too_cold
            and not any_opening_open
            and not is_floor_hot
            and not self.start_held_by_min_cycle()
        ) or is_floor_cold:
            _LOGGER.info("Turning on heater (from inactive) %s", self.entity_id)

            # The floor minimum is a safety start: it never waits.
            await self.async_turn_on_callback(bypass_min_cycle=is_floor_cold)

            if is_floor_cold:
                self._hvac_action_reason = HVACActionReason.LIMIT
            else:
                self._hvac_action_reason = strategy.goal_not_reached_reason()

        elif time is not None or any_opening_open or is_floor_hot:
            # The time argument is passed only in keep-alive case
            # Keep-alive should only send turn_off if device is unexpectedly ON
            if self.is_active:
                _LOGGER.debug("Keep-alive - Turning off heater %s", self.entity_id)
                await self.async_turn_off_callback(bypass_min_cycle=safety)
            else:
                _LOGGER.debug("Keep-alive - Heater already off %s", self.entity_id)

            if is_floor_hot:
                self._hvac_action_reason = HVACActionReason.OVERHEAT
            if any_opening_open:
                self._hvac_action_reason = HVACActionReason.OPENING

        else:
            _LOGGER.debug(
                "No case matched - keeping device off - too_cold: %s, any_opening_open: %s, is_floor_hot: %s, is_floor_cold: %s, time: %s. Taking default action to turn off heater.",
                too_cold,
                any_opening_open,
                is_floor_hot,
                is_floor_cold,
                time,
            )
            # await self.async_turn_off_callback()
            _LOGGER.debug(
                "Setting hvac_action_reason. Target temp recached: %s",
                strategy.hvac_goal_reached,
            )
            if strategy.hvac_goal_reached:
                self._hvac_action_reason = strategy.goal_reached_reason()
            else:
                self._hvac_action_reason = strategy.goal_not_reached_reason()
