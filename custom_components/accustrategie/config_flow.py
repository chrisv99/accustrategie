"""Bronnen kiezen bij de installatie, en later wijzigen."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
import voluptuous as vol

from . import const as c
from .bronnen import controleer_meter, controleer_nordpool, solcast

SENSOR = selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))
OPTIONEEL = (
    c.CONF_ZON_VANDAAG,
    c.CONF_ZON_MORGEN,
    c.CONF_ZON_OPBRENGST,
    c.CONF_APPARAAT_ENERGIE,
)


def _schema(nu: dict[str, Any], *, installatie: bool) -> vol.Schema:
    def verplicht(k: str) -> vol.Required:
        return vol.Required(k, default=nu[k]) if nu.get(k) else vol.Required(k)

    def optioneel(k: str) -> vol.Optional:
        # suggested_value in plaats van default: dan kan het veld ook leeg.
        return vol.Optional(k, description={"suggested_value": nu.get(k)})

    velden: dict[Any, Any] = {
        verplicht(c.CONF_NORDPOOL): SENSOR,
        verplicht(c.CONF_P1_AFNAME): SENSOR,
        verplicht(c.CONF_P1_TERUGLEVERING): SENSOR,
        **{optioneel(k): SENSOR for k in OPTIONEEL},
        optioneel(c.CONF_APPARAAT_NAAM): selector.TextSelector(),
    }
    if installatie:
        velden[vol.Required(c.CONF_OVERNEMEN, default=False)] = (
            selector.BooleanSelector()
        )
    return vol.Schema(velden)


def _controleer(hass: HomeAssistant, invoer: dict[str, Any]) -> tuple[dict, str]:
    """(fouten per veld, uitleg)."""
    fouten: dict[str, str] = {}
    uitleg: list[str] = []
    if f := controleer_nordpool(hass.states.get(invoer[c.CONF_NORDPOOL])):
        fouten[c.CONF_NORDPOOL] = "nordpool"
        uitleg += f
    for k in (
        c.CONF_P1_AFNAME,
        c.CONF_P1_TERUGLEVERING,
        c.CONF_ZON_OPBRENGST,
        c.CONF_APPARAAT_ENERGIE,
    ):
        if invoer.get(k) and (f := controleer_meter(hass, invoer[k])):
            fouten[k] = "meter"
            uitleg.append(f)
    for k in (c.CONF_ZON_VANDAAG, c.CONF_ZON_MORGEN):
        if invoer.get(k) and solcast(hass, invoer[k]) is None:
            fouten[k] = "solcast"
            uitleg.append(f"{invoer[k]} heeft geen voorspelling (detailedForecast)")
    return fouten, ". ".join(uitleg)


class AccustrategieConfigFlow(ConfigFlow, domain=c.DOMAIN):
    """Installatie: kies de bronnen."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        fouten: dict[str, str] = {}
        uitleg = ""
        if user_input is not None:
            fouten, uitleg = _controleer(self.hass, user_input)
            if not fouten:
                return self.async_create_entry(title=c.NAAM, data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=_schema(user_input or {}, installatie=True),
            errors=fouten,
            description_placeholders={"uitleg": uitleg},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return AccustrategieOptionsFlow()


class AccustrategieOptionsFlow(OptionsFlow):
    """Bronnen later wijzigen. Instellingen en profielen blijven staan."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        fouten: dict[str, str] = {}
        uitleg = ""
        nu = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            fouten, uitleg = _controleer(self.hass, user_input)
            if not fouten:
                # Een leeggemaakt veld ontbreekt in de invoer: leg dat vast,
                # anders komt de waarde van de installatie terug.
                leeg = dict.fromkeys((*OPTIONEEL, c.CONF_APPARAAT_NAAM))
                return self.async_create_entry(data={**leeg, **user_input})
            nu = user_input
        return self.async_show_form(
            step_id="init",
            data_schema=_schema(nu, installatie=False),
            errors=fouten,
            description_placeholders={"uitleg": uitleg},
        )
