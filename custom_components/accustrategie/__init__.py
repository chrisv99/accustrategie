"""Accustrategie: laad- en ontlaadstrategie die Accupilot aanstuurt."""

from __future__ import annotations

import logging

from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import const as c
from .coordinator import AccustrategieEntry, Coordinator
from .meegeleverd import async_registreer_opdracht, async_registreer_script
from .opslag import Opslag
from .overnemen import neem_over

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(c.DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def overnemen(call: ServiceCall) -> ServiceResponse:
        for entry in hass.config_entries.async_loaded_entries(c.DOMAIN):
            coordinator: Coordinator = entry.runtime_data
            verslag = neem_over(hass, coordinator.gegevens)
            coordinator.opslag.bewaren()
            await coordinator.async_refresh()
            return {"overgenomen": verslag}
        raise ServiceValidationError("Accustrategie is nog niet ingesteld")

    hass.services.async_register(
        c.DOMAIN,
        "overnemen_uit_v05",
        overnemen,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_registreer_opdracht(hass)
    await async_registreer_script(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: AccustrategieEntry) -> bool:
    opslag = Opslag(hass, entry.entry_id)
    await opslag.laden()
    if entry.data.get(c.CONF_OVERNEMEN):
        verslag = neem_over(hass, opslag.gegevens)
        _LOGGER.info("Overgenomen uit v0.5: %s", ", ".join(verslag) or "niets")
        await opslag.nu_bewaren()
        # Eén keer: bij een volgende start gelden de eigen gegevens.
        hass.config_entries.async_update_entry(
            entry, data={k: v for k, v in entry.data.items() if k != c.CONF_OVERNEMEN}
        )
    # De oude instelling is gesplitst; opslag.py nam de waarde al over.
    reg = er.async_get(hass)
    uid = f"{c.DOMAIN}_{c.OUD_VERMOGEN_REEKS}"
    if oud := reg.async_get_entity_id("number", c.DOMAIN, uid):
        reg.async_remove(oud)
    coordinator = Coordinator(hass, entry, opslag)
    entry.runtime_data = coordinator
    await coordinator.async_config_entry_first_refresh()
    coordinator.async_luisteren()
    await hass.config_entries.async_forward_entry_setups(entry, c.PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_opties_gewijzigd))
    return True


async def _opties_gewijzigd(hass: HomeAssistant, entry: AccustrategieEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: AccustrategieEntry) -> bool:
    # Geen stop_opdracht: na herladen gaat de sturing naadloos verder. Wordt de
    # integratie verwijderd, dan loopt de opdracht binnen 12 minuten af.
    ok = await hass.config_entries.async_unload_platforms(entry, c.PLATFORMS)
    if ok:
        await entry.runtime_data.opslag.nu_bewaren()
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: AccustrategieEntry) -> None:
    await Opslag(hass, entry.entry_id).verwijderen()
