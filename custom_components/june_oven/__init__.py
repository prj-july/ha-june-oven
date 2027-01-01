"""June Oven integration."""

from __future__ import annotations

import logging
import ssl
from functools import partial
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import JuneClient, JuneError, JuneIdentity, create_ssl_option
from .const import (
    CARD_URL,
    CARD_VERSION,
    CONF_CA_CERT,
    CONF_ENDPOINT,
    CONF_VERIFY_SSL,
    DOMAIN,
    PLATFORMS,
)
from .coordinator import JuneDataUpdateCoordinator
from .food_stop import FoodStop
from .history import CookHistory, async_setup_history
from .protocol import build_endpoints

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the July Oven card and load it on every dashboard."""
    async_setup_history(hass)
    if hass.http is None:
        # No web server (scripts, some tests): there is no dashboard to serve.
        return True
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    card = Path(__file__).parent / "www" / "july-oven-card.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(card), True)]
    )
    if "frontend" in hass.config.components:
        add_extra_js_url(hass, f"{CARD_URL}?v={CARD_VERSION}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up June Oven from a config entry."""
    identity = JuneIdentity.from_mapping(entry.data)
    # Connection settings chosen during setup may be changed later in options.
    config = {**entry.data, **entry.options}
    try:
        endpoints = build_endpoints(str(config.get(CONF_ENDPOINT, "")))
        ssl_option = await hass.async_add_executor_job(
            partial(
                create_ssl_option,
                bool(config.get(CONF_VERIFY_SSL, True)),
                str(config.get(CONF_CA_CERT, "")),
                local=endpoints.local,
            )
        )
    except (ssl.SSLError, ValueError) as err:
        raise ConfigEntryError(f"Invalid server settings: {err}") from err

    def save_tokens(updated: JuneIdentity) -> None:
        data: dict[str, Any] = {**entry.data, **updated.as_dict()}
        hass.config_entries.async_update_entry(entry, data=data)

    client = JuneClient(
        async_get_clientsession(hass),
        identity,
        endpoints=endpoints,
        ssl_option=ssl_option,
        token_callback=save_tokens,
    )
    coordinator = JuneDataUpdateCoordinator(hass, entry, client)

    try:
        await client.async_refresh_token()
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryNotReady:
        await client.async_stop()
        raise
    except JuneError as err:
        await client.async_stop()
        raise ConfigEntryNotReady(str(err)) from err

    coordinator.history = CookHistory(hass, entry, client)
    await coordinator.history.async_load()
    coordinator.food_stop = FoodStop(hass, entry, coordinator)
    await coordinator.food_stop.async_load()
    entry.runtime_data = coordinator
    client.async_start_websocket()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a June Oven config entry."""
    coordinator: JuneDataUpdateCoordinator = entry.runtime_data
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await coordinator.async_shutdown()
    return unloaded


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload after options change."""
    await hass.config_entries.async_reload(entry.entry_id)
