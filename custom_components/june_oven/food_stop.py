"""Stop the oven when another thermometer says the food is done.

The oven can't read a thermometer of Home Assistant's, such as a Combustion
probe, so Home Assistant watches it: once the food reaches the target while the
oven cooks, the oven is turned off. A stop that fails, or that the oven doesn't
act on, is tried again until the cook ends, and a notification says so. The
card's Settings (Stop at target) and the ``set_food_stop`` action change it.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, UnitOfTemperature
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import DOMAIN
from .protocol import PHASE_COOKING

if TYPE_CHECKING:
    from .coordinator import JuneDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# Seconds to let the oven report that it stopped, after each try; the last
# repeats until the cook ends.
RETRY_SECONDS = (10, 10, 20, 30, 60)
# Say so once this many tries have not stopped the oven.
ALERT_AFTER = 2


class FoodStop:
    """The food stop of one oven (one config entry)."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        coordinator: JuneDataUpdateCoordinator,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        # Whether anyone has chosen yet; until then a card may hand over the
        # choice it kept in its browser.
        self.configured = False
        self.enabled = False
        self.sensor: str | None = None
        self.target_c: float | None = None
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.food_stop.{entry.entry_id}"
        )
        self._unsub_sensor: Callable[[], None] | None = None
        self._unsub_oven: Callable[[], None] | None = None
        self._task: asyncio.Task[None] | None = None
        self._changed = asyncio.Event()

    async def async_load(self) -> None:
        """Load the saved choice and start watching."""
        data = await self._store.async_load()
        if isinstance(data, dict):
            self.configured = True
            self.enabled = bool(data.get("enabled"))
            self.sensor = data.get("sensor")
            self.target_c = data.get("target_c")
        self._unsub_oven = self.coordinator.async_add_listener(self._oven_changed)
        self._watch_sensor()

    async def async_set(
        self, enabled: bool, sensor: str | None, target_c: float | None
    ) -> None:
        """Change the food stop, and keep it."""
        self._cancel_stop()
        self.configured = True
        self.enabled = enabled and sensor is not None and target_c is not None
        self.sensor = sensor
        self.target_c = target_c
        self._watch_sensor()
        await self._store.async_save(
            {
                "enabled": self.enabled,
                "sensor": self.sensor,
                "target_c": self.target_c,
            }
        )
        # Shows the choice to every card, and looks at the food right away.
        self.coordinator.async_update_listeners()

    @callback
    def async_stop(self) -> None:
        """Stop watching."""
        self._cancel_stop()
        for unsub in (self._unsub_sensor, self._unsub_oven):
            if unsub is not None:
                unsub()
        self._unsub_sensor = self._unsub_oven = None

    def as_dict(self) -> dict[str, Any]:
        """Return what the card shows; the target is in °C."""
        return {
            "configured": self.configured,
            "enabled": self.enabled,
            "sensor": self.sensor,
            "target_c": self.target_c,
        }

    def _cancel_stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def _watch_sensor(self) -> None:
        if self._unsub_sensor is not None:
            self._unsub_sensor()
            self._unsub_sensor = None
        if self.enabled and self.sensor:
            self._unsub_sensor = async_track_state_change_event(
                self.hass, [self.sensor], self._sensor_changed
            )

    @callback
    def _sensor_changed(self, _event: Event[Any]) -> None:
        self._check()

    @callback
    def _oven_changed(self) -> None:
        self._changed.set()
        self._check()

    def food_c(self) -> float | None:
        """Return the thermometer's reading in °C."""
        state = self.hass.states.get(self.sensor) if self.sensor else None
        if state is None:
            return None
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        try:
            food = TemperatureConverter.convert(
                float(state.state),
                unit or self.hass.config.units.temperature_unit,
                UnitOfTemperature.CELSIUS,
            )
        except (ValueError, HomeAssistantError):  # unavailable, or not a temperature
            return None
        return food if math.isfinite(food) else None

    @callback
    def _check(self) -> None:
        state = self.coordinator.data
        if (
            not self.enabled
            or self.target_c is None
            or self._task is not None
            or state is None
            or not state.active
            or state.cook_phase != PHASE_COOKING
        ):
            return
        food = self.food_c()
        # Half a hundredth forgives the rounding between °F and °C.
        if food is None or food < self.target_c - 0.005:
            return
        self._task = self.entry.async_create_background_task(
            self.hass,
            self._async_stop_oven(),
            "june_oven food stop",
            # The client reports its changes back here, so this must be set first.
            eager_start=False,
        )

    async def _async_stop_oven(self) -> None:
        plan_id = self.coordinator.data.plan_id
        try:
            attempt = 0
            while self._same_cook(plan_id):
                try:
                    await self.coordinator.client.async_cancel()
                except Exception as err:  # keep trying, whatever went wrong
                    _LOGGER.warning("Could not stop the oven at the target: %s", err)
                wait = RETRY_SECONDS[min(attempt, len(RETRY_SECONDS) - 1)]
                attempt += 1
                if await self._async_ended(plan_id, wait):
                    break
                if attempt == ALERT_AFTER:
                    self._notify(
                        f"The food reached {self._target()}, but the oven hasn't"
                        " stopped. Home Assistant keeps trying. Turn the oven off"
                        " yourself if you can."
                    )
            if not self.coordinator.data.active:
                self._notify(f"The food reached {self._target()}. The oven is off.")
        finally:
            if self._task is asyncio.current_task():
                self._task = None

    def _same_cook(self, plan_id: int) -> bool:
        state = self.coordinator.data
        return state.active and state.plan_id == plan_id

    async def _async_ended(self, plan_id: int, seconds: float) -> bool:
        """Wait for the cook to end; False if it is still on after ``seconds``."""
        try:
            async with asyncio.timeout(seconds):
                while self._same_cook(plan_id):
                    self._changed.clear()
                    await self._changed.wait()
        except TimeoutError:
            return not self._same_cook(plan_id)
        return True

    def _target(self) -> str:
        unit = self.hass.config.units.temperature_unit
        value = TemperatureConverter.convert(
            self.target_c or 0, UnitOfTemperature.CELSIUS, unit
        )
        return f"{round(value)} {unit}"

    def _notify(self, message: str) -> None:
        persistent_notification.async_create(
            self.hass,
            message,
            title=self.entry.title,
            notification_id=f"{DOMAIN}_food_stop_{self.entry.entry_id}",
        )
