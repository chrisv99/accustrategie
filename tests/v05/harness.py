"""Laat het echte pakket van v0.5 rekenen in een nagebootst Home Assistant.

De bestanden in `bron/` zijn een ongewijzigde kopie van v0.5 (basismodule en
de optionele pakketten reeks en apart apparaat). Alleen het bronnen-blok
krijgt de namen van de nagebootste Solcast- en meter-sensoren, en de
instellingen krijgen een beginwaarde uit het scenario.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import load_yaml

from .scenario import TZ, Scenario, intervallen

BRON = Path(__file__).parent / "bron"
NP = "sensor.nordpool_test"
ZON_V, ZON_M = "sensor.solcast_vandaag", "sensor.solcast_morgen"


def _laad(naam: str) -> dict[str, Any]:
    return load_yaml(BRON / naam)


PAKKET = _laad("batterijstrategie.yaml")
REEKS = _laad("batterijstrategie_reeks.yaml")
APPARAAT = _laad("batterijstrategie_apparaat.yaml")


@dataclass
class Uitkomst:
    """Wat v0.5 (of de kern) uitrekent."""

    prijzen: dict[str, Any] | None
    invoer: dict[str, Any] | None
    plan: str | None
    simulatie: dict[str, Any] | None
    simulatie_staat: str | None
    gewenste_modus: str | None
    reeks: str | None
    planblok: str | None
    importprijs_nu: str | None
    exportprijs_nu: str | None


def _getallen(s: Scenario) -> dict[str, float]:
    g = {
        "strategie_opslag_leverancier": s.opslag,
        "strategie_energiebelasting": s.energiebelasting,
        "strategie_btw": s.btw,
        "strategie_exportvergoeding": s.exportvergoeding,
        "strategie_zonbonus_percentage": s.zonbonus_pct,
        "strategie_minimale_winstmarge": s.winstmarge,
        "strategie_slijtagekosten": s.slijtage,
        "strategie_rendement_laden": s.rend_laden,
        "strategie_rendement_ontladen": s.rend_ontladen,
        "strategie_eigen_verbruik_batterij": s.eigen_verbruik,
        "strategie_zon_voorzichtigheid": s.zon_voorzichtigheid,
        "strategie_planblok_minuten": s.planblok,
        "strategie_profiel_leertempo": 5,
    }
    if s.reeks:
        g["strategie_laadvermogen_planning"] = s.reeks[0]
        g["strategie_ontlaadvermogen_planning"] = s.reeks[1]
        g["strategie_vermogen_bij_reeks"] = s.reeks[2]
        g["strategie_max_fasestroom"] = 25
        g["strategie_fase_vrij_vermogen"] = 0
    return g


def _config(s: Scenario) -> dict[str, Any]:
    """Het samengestelde pakket voor dit scenario."""
    delen = [copy.deepcopy(PAKKET)]
    if s.reeks:
        delen.append(copy.deepcopy(REEKS))
    if s.apparaat is not None:
        delen.append(copy.deepcopy(APPARAAT))
    cfg: dict[str, Any] = {"template": [], "input_number": {}, "input_boolean": {}}
    cfg["input_text"] = {}
    for d in delen:
        cfg["template"] += d.get("template", [])
        for k in ("input_number", "input_boolean", "input_text"):
            cfg[k].update(d.get(k, {}))
    for blok in cfg["template"]:
        for sensor in blok.get("sensor", []):
            if sensor.get("unique_id") == "strategie_bronnen":
                a = sensor["attributes"]
                a["zon_vandaag"] = ZON_V if s.zon_vandaag is not None else ""
                a["zon_morgen"] = ZON_M if s.zon_morgen is not None else ""
                a["net_verbruik"] = "sensor.p1_afname"
                a["net_teruglevering"] = "sensor.p1_teruglevering"
            if sensor.get("unique_id") == "strategie_bronnen_apparaat":
                sensor["attributes"]["energie"] = "sensor.apparaat_energie"
    for k, v in _getallen(s).items():
        cfg["input_number"][k]["initial"] = v
    aan = {
        "strategie_actief": False,
        "strategie_zonbonus_terugleveren": s.zonbonus,
        "strategie_uurprijzen": s.uurprijzen,
        "strategie_apparaat_meenemen": s.apparaat_vandaag,
        "strategie_apparaat_meenemen_morgen": s.apparaat_morgen,
    }
    for k, v in aan.items():
        if k in cfg["input_boolean"]:
            cfg["input_boolean"][k]["initial"] = v
    cfg["input_text"]["strategie_verbruiksprofiel_per_uur"]["initial"] = ",".join(
        str(x) for x in s.profiel
    )
    if s.apparaat is not None:
        cfg["input_text"]["strategie_apparaat_profiel_per_uur"]["initial"] = (
            "" if s.apparaat_leeg else ",".join(str(x) for x in s.apparaat)
        )
    return cfg


def nordpool_lijst(s: Scenario, morgen: bool) -> list[dict[str, Any]]:
    dag = s.dagstart() + timedelta(
        days=(1 if morgen else 0) - s.prijzen_achter, hours=12
    )
    waarden = s.prijzen_morgen if morgen else s.prijzen_vandaag
    return [
        {"start": a, "end": b, "value": waarden[i]}
        for i, (a, b) in enumerate(intervallen(dag, s.interval_s))
    ]


def solcast(s: Scenario, morgen: bool) -> list[dict[str, Any]]:
    dag = s.dagstart() + timedelta(days=1 if morgen else 0, hours=12)
    reeks = s.zon_morgen if morgen else s.zon_vandaag
    halfuren = intervallen(dag, 1800)
    uit = []
    for i, (a, _) in enumerate(halfuren):
        p50, p10 = reeks[i % len(reeks)]
        f = {"period_start": a, "pv_estimate": p50, "pv_estimate90": p50 * 1.2}
        if not s.zon_p10_ontbreekt:
            f["pv_estimate10"] = p10
        uit.append(f)
    return uit


def _zet_wereld(hass: HomeAssistant, s: Scenario) -> None:
    st = hass.states.async_set
    actueel = s.prijzen_vandaag[0]
    st(
        NP,
        str(actueel),
        {
            "raw_today": nordpool_lijst(s, False),
            "raw_tomorrow": nordpool_lijst(s, True) if s.prijzen_morgen else [],
            "tomorrow_valid": s.prijzen_morgen is not None,
            "unit_of_measurement": "EUR/kWh",
        },
    )
    st("input_text.dynamisch_nordpool_sensor", NP)
    st("sensor.dynamisch_nordpool", str(actueel))
    if s.zon_vandaag is not None:
        st(ZON_V, "10", {"detailedForecast": solcast(s, False)})
    if s.zon_morgen is not None:
        st(ZON_M, "10", {"detailedForecast": solcast(s, True)})
    st("sensor.zendure_2400_ac_laadpercentage", str(s.soc))
    st(
        "sensor.zendure_2400_ac_indicatie_benodigde_energie",
        "1",
        {"totale_capaciteit_kwh": s.capaciteit},
    )
    st(
        "input_number.zendure_2400_ac_minimaal_toegestaan_laadpercentage",
        str(s.min_soc),
    )
    st(
        "input_number.zendure_2400_ac_maximaal_toegestaan_laadpercentage",
        str(s.max_soc),
    )
    st("input_number.zendure_2400_ac_max_oplaadvermogen", str(s.gielz_laad))
    st("input_number.zendure_2400_ac_max_ontlaadvermogen", str(s.gielz_ontlaad))
    if s.zon_op and s.zon_onder:
        st(
            "sun.sun",
            "below_horizon",
            {
                "next_rising": s.zon_op.isoformat(),
                "next_setting": s.zon_onder.isoformat(),
            },
        )


def _staat(hass: HomeAssistant, e: str) -> str | None:
    t = hass.states.get(e)
    return None if t is None or t.state in ("unavailable", "unknown") else t.state


def _attrs(hass: HomeAssistant, e: str) -> dict[str, Any] | None:
    t = hass.states.get(e)
    return None if t is None or t.state == "unavailable" else dict(t.attributes)


async def bereken_v05(hass: HomeAssistant, freezer, s: Scenario) -> Uitkomst:
    """Zet het scenario in Home Assistant en lees wat v0.5 uitrekent."""
    await hass.config.async_set_time_zone("Europe/Amsterdam")
    freezer.move_to(s.nu.astimezone(TZ))
    cfg = _config(s)
    for domein in ("input_number", "input_boolean", "input_text"):
        assert await async_setup_component(hass, domein, {domein: cfg[domein]})
    _zet_wereld(hass, s)
    assert await async_setup_component(hass, "template", {"template": cfg["template"]})
    await hass.async_block_till_done()
    hass.bus.async_fire("event_template_reloaded")
    await hass.async_block_till_done()
    # De planner leest de vorige gewenste modus en reeks: zet die vast en reken
    # één keer opnieuw, zodat de uitkomst niet afhangt van hoe vaak hij liep.
    hass.states.async_set("sensor.strategie_gewenste_modus", s.vorige_modus)
    hass.states.async_set("sensor.strategie_reeks", s.vorige_reeks)
    hass.bus.async_fire("event_template_reloaded")
    await hass.async_block_till_done()
    return Uitkomst(
        prijzen=_attrs(hass, "sensor.strategie_prijzen"),
        invoer=_attrs(hass, "sensor.strategie_invoer"),
        plan=_staat(hass, "sensor.strategie_plan"),
        simulatie=_attrs(hass, "sensor.strategie_simulatie"),
        simulatie_staat=_staat(hass, "sensor.strategie_simulatie"),
        gewenste_modus=_staat(hass, "sensor.strategie_gewenste_modus"),
        reeks=_staat(hass, "sensor.strategie_reeks"),
        planblok=_staat(hass, "sensor.strategie_planblok"),
        importprijs_nu=_staat(hass, "sensor.strategie_importprijs_nu"),
        exportprijs_nu=_staat(hass, "sensor.strategie_exportprijs_nu"),
    )
