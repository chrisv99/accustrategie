"""Het meegeleverde dashboard: aanmelden bij de frontend en de inhoud leveren."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.loader import async_get_integration
from homeassistant.util.yaml import load_yaml_dict
import voluptuous as vol

from .const import DOMAIN

MAP = Path(__file__).parent
DASHBOARD = MAP / "dashboard.yaml"
SCRIPT = MAP / "frontend" / "strategie.js"
URL = f"/{DOMAIN}/strategie.js"


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/dashboard"})
@websocket_api.async_response
async def ws_dashboard(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Geef de inhoud van het dashboard."""
    inhoud = await hass.async_add_executor_job(load_yaml_dict, str(DASHBOARD))
    connection.send_result(msg["id"], inhoud)


@callback
def async_registreer_opdracht(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_dashboard)


async def async_registreer_script(hass: HomeAssistant) -> None:
    """Laad het script in de frontend, als die er is."""
    if "frontend" not in hass.config.components or hass.http is None:
        return
    versie = (await async_get_integration(hass, DOMAIN)).version
    await hass.http.async_register_static_paths(
        [StaticPathConfig(URL, str(SCRIPT), False)]
    )
    # De versie in het adres voorkomt dat de browser een oud script bewaart.
    add_extra_js_url(hass, f"{URL}?v={versie}")
