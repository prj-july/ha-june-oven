"""Stop at the food target, and what a card can still read while offline."""

from __future__ import annotations

import asyncio
import unittest
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

import test_history
from test_config_flow_compatibility import HAS_HOME_ASSISTANT

FOOD = "sensor.food"


@unittest.skipUnless(HAS_HOME_ASSISTANT, "Home Assistant is not installed")
class _OvenTest(unittest.IsolatedAsyncioTestCase):
    """A loaded oven, set up as the cook history tests do."""

    _hass = test_history.CookHistoryTest._hass
    _climate = test_history.CookHistoryTest._climate

    def _food(self, hass: Any, value: Any, unit: str = "°F") -> None:
        hass.states.async_set(
            FOOD,
            str(value),
            {"unit_of_measurement": unit, "device_class": "temperature"},
        )

    def _cooking(self, entry: Any, plan_id: int = 7) -> None:
        client = entry.runtime_data.client
        client._handle_message(test_history._frame(10018, {"state": "active"}))
        client.state.plan_id = plan_id
        client._presentation = "cook_bound"
        client.state.target_temp_c = 176.0
        client.state.current_temp_c = 175.0
        client._notify()

    async def _arm(self, hass: Any, **data: Any) -> None:
        await hass.services.async_call(
            "june_oven",
            "set_food_stop",
            {
                "entity_id": self._climate(hass),
                "enabled": True,
                "sensor": FOOD,
                "target": 145,
                **data,
            },
            blocking=True,
        )

    async def _settle(self) -> None:
        for _ in range(20):
            await asyncio.sleep(0)


class FoodStopTest(_OvenTest):
    """Home Assistant turns the oven off at the food target."""

    async def test_it_stops_once_the_food_is_done(self) -> None:
        async with self._hass() as (hass, entry, june):
            from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

            hass.config.units = US_CUSTOMARY_SYSTEM
            client = entry.runtime_data.client

            async def stop() -> None:
                client._handle_message(test_history._frame(10018, {"state": "idle"}))

            with patch.object(
                type(client), "async_cancel", AsyncMock(side_effect=stop)
            ) as cancel:
                await self._arm(hass)
                self._food(hass, 150)
                await self._settle()
                cancel.assert_not_awaited()  # the oven is off
                self._food(hass, 120)
                self._cooking(entry)
                self._food(hass, 144.9)
                self._food(hass, "unavailable")
                self._food(hass, "nan")
                await self._settle()
                cancel.assert_not_awaited()
                self._food(hass, 62.78, "°C")
                await self._settle()
                cancel.assert_awaited_once()
                self._food(hass, 151)
                await self._settle()
                cancel.assert_awaited_once()

    async def test_a_failed_stop_is_tried_again_and_reported(self) -> None:
        async with self._hass() as (hass, entry, june):
            client = entry.runtime_data.client
            notes: list[str] = []
            calls = 0

            async def stop() -> None:
                nonlocal calls
                calls += 1
                if calls < 4:
                    raise RuntimeError("no answer")
                client._handle_message(test_history._frame(10018, {"state": "idle"}))

            with (
                patch.object(type(client), "async_cancel", AsyncMock(side_effect=stop)),
                patch.object(june.food_stop, "RETRY_SECONDS", (0.01,)),
                patch.object(
                    june.food_stop.persistent_notification,
                    "async_create",
                    side_effect=lambda _h, message, **_k: notes.append(message),
                ),
                self.assertLogs("custom_components.june_oven.food_stop", "WARNING"),
            ):
                await self._arm(hass, target=60)
                self._food(hass, 61, "°C")
                self._cooking(entry)
                await asyncio.sleep(0.2)
            self.assertEqual(calls, 4)
            self.assertEqual(len(notes), 2)
            self.assertIn("60 °C, but the oven hasn't stopped", notes[0])
            self.assertIn("The oven is off", notes[1])

    async def test_a_new_cook_or_turning_it_off_ends_the_retries(self) -> None:
        async with self._hass() as (hass, entry, june):
            client = entry.runtime_data.client
            with (
                patch.object(type(client), "async_cancel", AsyncMock()) as cancel,
                patch.object(june.food_stop, "RETRY_SECONDS", (0.02,)),
            ):
                await self._arm(hass, target=60)
                self._food(hass, 61, "°C")
                self._cooking(entry)
                await asyncio.sleep(0.01)
                self.assertEqual(cancel.await_count, 1)
                self._food(hass, 20, "°C")
                self._cooking(entry, plan_id=8)
                await asyncio.sleep(0.1)
                self.assertEqual(cancel.await_count, 1)
                self._food(hass, 61, "°C")
                await asyncio.sleep(0.01)
                self.assertEqual(cancel.await_count, 2)
                await self._arm(hass, enabled=False)
                await asyncio.sleep(0.1)
                self.assertEqual(cancel.await_count, 2)

    async def test_the_choice_is_shown_and_survives_a_reload(self) -> None:
        async with self._hass() as (hass, entry, june):
            climate = self._climate(hass)

            def shown() -> dict[str, Any]:
                return hass.states.get(climate).attributes["food_stop"]

            self.assertFalse(shown()["configured"])
            await self._arm(hass, target=60)
            self.assertEqual(
                shown(),
                {"configured": True, "enabled": True, "sensor": FOOD, "target_c": 60},
            )
            await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()
            self.assertTrue(shown()["enabled"])
            from homeassistant.exceptions import HomeAssistantError

            with self.assertRaises(HomeAssistantError):
                await hass.services.async_call(
                    "june_oven",
                    "set_food_stop",
                    {"entity_id": climate, "enabled": True},
                    blocking=True,
                )


class OfflineTest(_OvenTest):
    """The connectivity sensor keeps the last known cook."""

    async def test_last_known_cook(self) -> None:
        async with self._hass() as (hass, entry, _):
            client = entry.runtime_data.client
            self._cooking(entry)
            client._apply_telemetry({"sensor_data": {"cavity": 175000}})
            client.state.cook_mode = "bake"
            client.state.cook_time_remaining_s = 600
            client._notify()
            sensor = self._climate(hass).replace("climate.", "binary_sensor.")
            sensor = next(
                s.entity_id
                for s in hass.states.async_all("binary_sensor")
                if s.entity_id.startswith(sensor) and "connect" in s.entity_id
            )
            self.assertEqual(hass.states.get(sensor).state, "on")
            self.assertNotIn("last_known", hass.states.get(sensor).attributes)

            for failure in ("offline", "no answer"):
                with self.subTest(failure):
                    if failure == "offline":
                        client.state.connection_state = "offline"
                        client._notify()
                    else:
                        client.state.connection_state = "online"
                        client._notify()
                        entry.runtime_data.async_set_update_error(OSError("gone"))
                    self.assertEqual(
                        hass.states.get(self._climate(hass)).state, "unavailable"
                    )
                    state = hass.states.get(sensor)
                    self.assertEqual(state.state, "off")
                    last = state.attributes["last_known"]
                    self.assertEqual(last["phase"], "cooking")
                    self.assertEqual(last["mode"], "bake")
                    self.assertEqual(last["current_temp_c"], 175)
                    self.assertEqual(
                        datetime.fromisoformat(last["due"])
                        - datetime.fromisoformat(last["seen"]),
                        timedelta(seconds=600),
                    )


class ModeTemperatureTest(_OvenTest):
    """A mode picked after another does not inherit its temperature."""

    async def test_bake_after_pizza_and_proof(self) -> None:
        async with self._hass() as (hass, entry, _):
            from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

            hass.config.units = US_CUSTOMARY_SYSTEM
            climate = self._climate(hass)
            state = entry.runtime_data.client.state
            for mode, left in (("pizzaiolo", 260.0), ("proof", 29.4), ("warm", 76.7)):
                with self.subTest(mode):
                    state.cook_mode, state.target_temp_c = mode, left
                    entry.runtime_data.client._notify()
                    await hass.services.async_call(
                        "climate",
                        "set_preset_mode",
                        {"entity_id": climate, "preset_mode": "bake"},
                        blocking=True,
                    )
                    shown = hass.states.get(climate).attributes
                    self.assertEqual(shown["temperature"], 350)
                    self.assertEqual(shown["max_temp"], 500)
            # Between modes that share the oven's range it still carries over.
            state.cook_mode, state.target_temp_c = "roast", 204.44
            entry.runtime_data.client._notify()
            await hass.services.async_call(
                "climate",
                "set_preset_mode",
                {"entity_id": climate, "preset_mode": "bake"},
                blocking=True,
            )
            self.assertEqual(hass.states.get(climate).attributes["temperature"], 400)

    async def test_the_cards_celsius_temperatures_are_accepted(self) -> None:
        """The ends of every mode's range, as the card rounds them to °C."""
        ends = {
            "bake": (40, 260),
            "roast": (40, 260),
            "airfry": (40, 260),
            "broil": (260,),
            "toast": (260,),
            "pizzaiolo": (260,),
            "reheat": (177,),
            "warm": (77,),
            "grill": (232, 204, 135),
            "proof": (27, 43),
            "dehydrate": (40, 70),
        }
        async with self._hass() as (hass, entry, _):
            climate = self._climate(hass)
            client = entry.runtime_data.client
            with patch.object(type(client), "async_preheat", AsyncMock()) as start:
                for mode, temperatures in ends.items():
                    for temperature in temperatures:
                        with self.subTest(mode=mode, temperature=temperature):
                            start.reset_mock()
                            for service, data in (
                                ("set_preset_mode", {"preset_mode": mode}),
                                ("set_temperature", {"temperature": temperature}),
                                ("turn_on", {}),
                            ):
                                await hass.services.async_call(
                                    "climate",
                                    service,
                                    {"entity_id": climate, **data},
                                    blocking=True,
                                )
                            start.assert_awaited_once()
                            self.assertEqual(start.await_args.args[0], mode)


if __name__ == "__main__":
    unittest.main()
