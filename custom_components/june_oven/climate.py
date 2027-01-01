"""Climate entity for June Oven."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.climate import (
    ATTR_TEMPERATURE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.unit_conversion import TemperatureConverter

from .api import JuneError
from .const import (
    CONF_DEFAULT_MODE,
    CONF_DEFAULT_TEMP_F,
    DEFAULT_MODES,
    DEFAULT_TEMP_F,
    FIXED_MODE_TEMPS_F,
    GRILL_HEAT_F,
    MAX_TEMP_F,
    MIN_TEMP_F,
    MODE_TEMP_RANGES_F,
    NO_RESTART_MODES,
    normalize_mode,
)
from .coordinator import JuneDataUpdateCoordinator
from .entity import JuneEntity
from .protocol import celsius_to_fahrenheit

SERVICE_ADD_COOK_TIME = "add_cook_time"
SERVICE_SET_TIMER = "set_timer"
SERVICE_SET_FOOD_STOP = "set_food_stop"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the June climate entity."""
    coordinator: JuneDataUpdateCoordinator = entry.runtime_data
    async_add_entities([JuneOvenClimate(coordinator, entry)])
    entity_platform.async_get_current_platform().async_register_entity_service(
        SERVICE_ADD_COOK_TIME,
        {vol.Required("minutes"): vol.All(vol.Coerce(float), vol.Range(min=1, max=60))},
        "async_add_cook_time",
    )
    entity_platform.async_get_current_platform().async_register_entity_service(
        SERVICE_SET_TIMER,
        {
            vol.Required("minutes"): vol.All(
                vol.Coerce(float), vol.Range(min=1, max=720)
            )
        },
        "async_set_timer",
    )
    entity_platform.async_get_current_platform().async_register_entity_service(
        SERVICE_SET_FOOD_STOP,
        {
            vol.Required("enabled"): cv.boolean,
            vol.Optional("sensor"): cv.entity_domain("sensor"),
            vol.Optional("target"): vol.All(vol.Coerce(float), vol.Range(min=1)),
        },
        "async_set_food_stop",
    )


class JuneOvenClimate(JuneEntity, ClimateEntity):
    """Control a June oven as a heating-only climate entity."""

    _attr_name = None
    _attr_translation_key = "oven"
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_temperature_unit = UnitOfTemperature.FAHRENHEIT
    _attr_target_temperature_step = 5

    def __init__(
        self,
        coordinator: JuneDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator, "climate")
        values = {**entry.data, **entry.options}
        self._default_mode = normalize_mode(values.get(CONF_DEFAULT_MODE))
        self._default_temp_f = float(values.get(CONF_DEFAULT_TEMP_F, DEFAULT_TEMP_F))

    @property
    def min_temp(self) -> float:
        """Lowest valid target for the selected mode."""
        rng = MODE_TEMP_RANGES_F.get(self.preset_mode)
        return float(rng[0]) if rng else MIN_TEMP_F

    @property
    def max_temp(self) -> float:
        """Highest valid target for the selected mode."""
        rng = MODE_TEMP_RANGES_F.get(self.preset_mode)
        return float(rng[1]) if rng else MAX_TEMP_F

    @property
    def current_temperature(self) -> float | None:
        """Return the cavity temperature."""
        value = self.coordinator.data.current_temp_c
        return celsius_to_fahrenheit(value) if value is not None else None

    @property
    def target_temperature(self) -> float:
        """Return the target temperature."""
        value = self.coordinator.data.target_temp_c
        return (
            celsius_to_fahrenheit(value) if value is not None else self._default_temp_f
        )

    @property
    def hvac_mode(self) -> HVACMode:
        """Return the current mode."""
        return HVACMode.HEAT if self.coordinator.data.active else HVACMode.OFF

    @property
    def hvac_action(self) -> HVACAction:
        """Return the current action."""
        return HVACAction.HEATING if self.coordinator.data.active else HVACAction.OFF

    @property
    def preset_modes(self) -> list[str]:
        """Return startable modes plus any program running on the oven."""
        modes = list(DEFAULT_MODES)
        if self.preset_mode not in modes:
            modes.append(self.preset_mode)
        return modes

    @property
    def preset_mode(self) -> str:
        """Return the running program, such as "proof", or the selected mode."""
        return self.coordinator.data.cook_mode or self._default_mode

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Turn cooking on or off."""
        if hvac_mode == HVACMode.OFF:
            await self.async_turn_off()
            return
        if hvac_mode == HVACMode.HEAT:
            await self.async_turn_on()
            return
        raise HomeAssistantError(f"Unsupported HVAC mode: {hvac_mode}")

    async def async_turn_on(self) -> None:
        """Start the selected cook mode."""
        mode = self.preset_mode
        if mode not in DEFAULT_MODES:
            mode = self._default_mode
        temperature, plan_index = self._start_args(mode, self.target_temperature)
        await self._run(
            self.coordinator.client.async_preheat(mode, temperature, plan_index)
        )

    def _start_args(self, mode: str, temperature: float) -> tuple[float, int | None]:
        """The temperature and plan_index a start of ``mode`` sends.

        Toast and grill pick a plan (level - 1, heat) that runs at its own
        temperature; the fixed modes run at theirs; the others take
        ``temperature``, or the mode's usual one when it is out of range.
        """
        if mode == "toast":
            return FIXED_MODE_TEMPS_F[mode], self.coordinator.toast_level - 1
        if mode == "grill":
            heat = self.coordinator.grill_heat
            return GRILL_HEAT_F.get(heat, GRILL_HEAT_F[0]), heat
        if mode in FIXED_MODE_TEMPS_F:
            return FIXED_MODE_TEMPS_F[mode], None
        rng = MODE_TEMP_RANGES_F.get(mode)
        if rng and not (rng[0] <= temperature <= rng[1]):
            return rng[2], None
        return temperature, None

    async def async_turn_off(self) -> None:
        """Cancel cooking."""
        await self._run(self.coordinator.client.async_cancel())

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set target temperature, restarting an active cook if needed."""
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        mode = self.preset_mode
        rng = MODE_TEMP_RANGES_F.get(mode)
        if mode in FIXED_MODE_TEMPS_F or mode == "grill":
            # The plan sets these temperatures (grill's by its heat); keep the
            # entity on the plan value instead of a user override.
            value, _ = self._start_args(mode, float(temperature))
        else:
            value = float(temperature)
            lo = rng[0] if rng else MIN_TEMP_F
            hi = rng[1] if rng else MAX_TEMP_F
            if value < lo or value > hi:
                raise HomeAssistantError(
                    f"Temperature must be between {lo} and {hi} °F"
                )
        await self._run(self.coordinator.client.async_set_target_f(value, mode))

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Select a June cook primitive."""
        if preset_mode == self.preset_mode:
            return
        if preset_mode not in DEFAULT_MODES:
            raise HomeAssistantError(f"Unsupported June cook mode: {preset_mode}")
        # A temperature that belonged to the last mode (a fixed one, or one from
        # a narrow range) says nothing about this one.
        last = self.preset_mode
        owned = last in NO_RESTART_MODES or last in MODE_TEMP_RANGES_F
        temperature, plan_index = self._start_args(
            preset_mode, self._default_temp_f if owned else self.target_temperature
        )
        await self._run(
            self.coordinator.client.async_set_mode(preset_mode, temperature, plan_index)
        )

    async def async_add_cook_time(self, minutes: float) -> None:
        """Extend the running timer (the card's +1 / +5 / +10)."""
        await self._run(self.coordinator.client.async_add_cook_time(minutes))

    async def async_set_timer(self, minutes: float) -> None:
        """Set the oven's native timer to a duration (timed cooks)."""
        await self._run(self.coordinator.client.async_set_timer(minutes))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the food stop, which the card's Settings show and change."""
        food_stop = self.coordinator.food_stop
        return {"food_stop": food_stop.as_dict()} if food_stop is not None else {}

    async def async_set_food_stop(
        self, enabled: bool, sensor: str | None = None, target: float | None = None
    ) -> None:
        """Turn the oven off when ``sensor`` reaches ``target`` (or don't)."""
        if enabled and (sensor is None or target is None):
            raise HomeAssistantError("Choose a thermometer and a target temperature")
        food_stop = self.coordinator.food_stop
        if food_stop is None:
            raise HomeAssistantError("The oven is still starting")
        target_c = None
        if target is not None:
            target_c = TemperatureConverter.convert(
                target,
                self.hass.config.units.temperature_unit,
                UnitOfTemperature.CELSIUS,
            )
        await food_stop.async_set(enabled, sensor, target_c)

    @staticmethod
    async def _run(operation: Any) -> None:
        try:
            await operation
        except JuneError as err:
            raise HomeAssistantError(str(err)) from err
