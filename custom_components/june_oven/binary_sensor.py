"""Binary sensors for June Oven."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import JuneState
from .coordinator import JuneDataUpdateCoordinator
from .entity import JuneEntity


@dataclass(frozen=True, kw_only=True)
class JuneBinarySensorDescription(BinarySensorEntityDescription):
    """Describe a June binary sensor."""

    value_fn: Callable[[JuneState], bool]


BINARY_SENSORS = (
    JuneBinarySensorDescription(
        key="connected",
        translation_key="connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda state: state.online,
    ),
    JuneBinarySensorDescription(
        key="ready",
        translation_key="ready",
        value_fn=lambda state: state.ready,
    ),
    JuneBinarySensorDescription(
        key="done",
        translation_key="done",
        value_fn=lambda state: state.done,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up June binary sensors."""
    coordinator: JuneDataUpdateCoordinator = entry.runtime_data
    async_add_entities(
        JuneOvenBinarySensor(coordinator, description) for description in BINARY_SENSORS
    )


class JuneOvenBinarySensor(JuneEntity, BinarySensorEntity):
    """A binary sensor backed by retained June state."""

    entity_description: JuneBinarySensorDescription

    def __init__(
        self,
        coordinator: JuneDataUpdateCoordinator,
        description: JuneBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        """Return the current binary state."""
        if self.entity_description.key == "connected":
            return self._online
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def available(self) -> bool:
        """Keep connectivity visible while the oven is offline."""
        if self.entity_description.key == "connected":
            return self.coordinator.data is not None
        return super().available

    @property
    def _online(self) -> bool:
        return bool(
            self.coordinator.last_update_success and self.coordinator.data.online
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """While the oven is offline, return what it was last doing.

        The oven's other entities are unavailable then, so this is the only
        place a card can read it. Temperatures are in °C.
        """
        if self.entity_description.key != "connected" or self._online:
            return None
        state = self.coordinator.data
        seen = state.telemetry_at
        due = None
        if state.active and seen and state.cook_time_remaining_s is not None:
            due = seen + timedelta(seconds=state.cook_time_remaining_s)
        return {
            "last_known": {
                "seen": seen.isoformat() if seen else None,
                "phase": state.cook_phase,
                "mode": state.cook_mode,
                "current_temp_c": state.current_temp_c,
                "target_temp_c": state.target_temp_c,
                "due": due.isoformat() if due else None,
            }
        }
