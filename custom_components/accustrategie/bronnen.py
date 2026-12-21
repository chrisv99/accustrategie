"""Bronnen lezen uit Home Assistant: Nordpool, Solcast, meters en Accupilot.

Alles wat hier ontbreekt of niet klopt, komt terug als None plus een melding.
Er wordt nooit met een aangenomen waarde verder gerekend.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import ACCUPILOT, METER_EENHEDEN, SOC_LIMIET
from .kern.hulp import is_getal
from .kern.invoer import Zonperiode
from .kern.prijzen import Interval

ONBRUIKBAAR = ("unknown", "unavailable", "")


def _ts(waarde: Any) -> float | None:
    if isinstance(waarde, datetime):
        return waarde.timestamp()
    if isinstance(waarde, str):
        d = dt_util.parse_datetime(waarde)
        return None if d is None else d.timestamp()
    return None


def controleer_nordpool(st: State | None) -> list[str]:
    """Is dit een bruikbare Nordpool-sensor met de kale prijs per kWh?"""
    if st is None:
        return ["De Nordpool-sensor bestaat niet"]
    a = st.attributes
    fouten = []
    if not isinstance(a.get("raw_today"), list) or "raw_tomorrow" not in a:
        fouten.append("De Nordpool-sensor heeft geen raw_today en raw_tomorrow")
    if "tomorrow_valid" not in a:
        fouten.append("De Nordpool-sensor heeft geen tomorrow_valid")
    eenheid = str(a.get("unit_of_measurement") or a.get("unit") or "")
    if not eenheid.endswith("/kWh") or a.get("price_in_cents") is True:
        fouten.append(
            f"De Nordpool-sensor heeft eenheid '{eenheid}': gebruik de prijs per kWh"
        )
    extra = a.get("additional_costs_current_hour")
    if not is_getal(extra) or float(extra) != 0:
        fouten.append(
            "De Nordpool-sensor rekent extra kosten mee "
            f"(additional_costs_current_hour = {extra}): gebruik de kale prijs, "
            "opslag, belasting en btw stel je hier in"
        )
    return fouten


def _intervallen(lijst: Any) -> list[Interval] | None:
    if not isinstance(lijst, list):
        return None
    uit = []
    for x in lijst:
        if not isinstance(x, dict):
            return None
        s, e, w = _ts(x.get("start")), _ts(x.get("end")), x.get("value")
        if s is None or e is None or not is_getal(w):
            return None
        uit.append(Interval(s, e, float(w)))
    return uit


def nordpool(
    hass: HomeAssistant, eid: str
) -> tuple[list[Interval], list[Interval], bool, float | None] | None:
    """(vandaag, morgen, morgen geldig, actuele prijs), of None."""
    st = hass.states.get(eid)
    if controleer_nordpool(st):
        return None
    a = st.attributes
    vandaag = _intervallen(a.get("raw_today"))
    geldig = a.get("tomorrow_valid") is True
    morgen = _intervallen(a.get("raw_tomorrow") or []) if geldig else []
    if vandaag is None or morgen is None:
        return None
    actueel = float(st.state) if is_getal(st.state) else None
    return vandaag, morgen, geldig, actueel


def solcast(hass: HomeAssistant, eid: str) -> list[Zonperiode] | None:
    """De voorspelling (detailedForecast), of None als die er niet is.

    Een veld dat geen getal is, telt niet stil als 0: dan is er geen
    voorspelling (verschil met v0.5).
    """
    st = hass.states.get(eid)
    if st is None or st.state in ("unavailable",):
        return None
    lijst = st.attributes.get("detailedForecast")
    if not isinstance(lijst, list):
        return None
    uit = []
    for f in lijst:
        if not isinstance(f, dict):
            return None
        t = _ts(f.get("period_start"))
        p50, p10 = f.get("pv_estimate"), f.get("pv_estimate10")
        if t is None or not is_getal(p50) or not is_getal(p10):
            return None
        uit.append(Zonperiode(t, float(p50), float(p10)))
    return uit


def meterstand(hass: HomeAssistant, eid: str | None) -> float | None:
    """Een meterstand in kWh, of None (ontbreekt of geen Wh/kWh/MWh)."""
    if not eid:
        return None
    st = hass.states.get(eid)
    if st is None or not is_getal(st.state):
        return None
    k = METER_EENHEDEN.get(st.attributes.get("unit_of_measurement"))
    return None if k is None else float(st.state) * k


def controleer_meter(hass: HomeAssistant, eid: str) -> str | None:
    """Melding als dit geen meterstand in Wh, kWh of MWh is."""
    st = hass.states.get(eid)
    if st is None:
        return f"{eid} bestaat niet"
    eenheid = st.attributes.get("unit_of_measurement")
    if eenheid not in METER_EENHEDEN:
        return (
            f"{eid} heeft eenheid '{eenheid}': gebruik een meterstand in Wh, kWh of MWh"
        )
    return None


def zon_op_onder(hass: HomeAssistant) -> tuple[float | None, float | None]:
    st = hass.states.get("sun.sun")
    if st is None:
        return None, None
    return _ts(st.attributes.get("next_rising")), _ts(st.attributes.get("next_setting"))


class Accupilot:
    """Zoekt de entiteiten van Accupilot op hun vaste unique_id."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    def entiteit(self, sleutel: tuple[str, str]) -> str | None:
        domein, key = sleutel
        return er.async_get(self.hass).async_get_entity_id(
            domein, ACCUPILOT, f"{ACCUPILOT}_{key}"
        )

    def staat(self, sleutel: tuple[str, str]) -> State | None:
        eid = self.entiteit(sleutel)
        return None if eid is None else self.hass.states.get(eid)

    def getal(self, sleutel: tuple[str, str]) -> float | None:
        st = self.staat(sleutel)
        return float(st.state) if st is not None and is_getal(st.state) else None

    def tekst(self, sleutel: tuple[str, str]) -> str | None:
        st = self.staat(sleutel)
        return None if st is None or st.state in ONBRUIKBAAR else st.state

    def aan(self, sleutel: tuple[str, str]) -> bool | None:
        st = self.staat(sleutel)
        if st is None or st.state not in ("on", "off"):
            return None
        return st.state == "on"

    def soc_limiet(self, sleutel: tuple[str, str]) -> int | None:
        t = self.tekst(sleutel)
        return None if t is None else SOC_LIMIET.get(t)

    def meterstand(self, sleutel: tuple[str, str]) -> float | None:
        return meterstand(self.hass, self.entiteit(sleutel))
