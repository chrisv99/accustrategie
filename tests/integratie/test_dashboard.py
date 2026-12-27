"""Het dashboard: elke verwijzing bestaat en het toont hetzelfde als v0.5."""

from __future__ import annotations

from datetime import timedelta
import json
import os
from pathlib import Path
import re

from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.template import Template
from homeassistant.util.yaml import load_yaml
import pytest

HIER = Path(__file__).parent
NIEUW = HIER.parents[1] / "custom_components" / "accustrategie" / "dashboard.yaml"
OUD = HIER.parent / "v05" / "bron" / "batterijstrategie_dashboard.yaml"
MODI = {
    "Alleen slim opladen": "Alleen laden",
    "Alleen slim ontladen": "Alleen ontladen",
    "Snel opladen": "Snel laden",
}
# Entiteiten van Accupilot 0.2 die het dashboard gebruikt en de test niet heeft
ACCUPILOT_EXTRA = {
    "sensor.accupilot_rendement_laden",
    "sensor.accupilot_rendement_ontladen",
    "sensor.accupilot_rte",
}


def _kaarten(d):
    if isinstance(d, dict):
        yield d
        for v in d.values():
            yield from _kaarten(v)
    elif isinstance(d, list):
        for v in d:
            yield from _kaarten(v)


def _tekst(pad, zoek: str) -> str:
    uit = [
        k["content"]
        for k in _kaarten(load_yaml(pad))
        if k.get("type") == "markdown" and zoek in k["content"]
    ]
    assert len(uit) == 1, zoek
    return uit[0]


@pytest.fixture
async def beide(hass, huis):
    """Accustrategie met een gevuld plan, en dezelfde waarden onder v0.5-namen."""
    huis.voor = "accupilot"
    # De fixture zette al entiteiten met andere namen klaar: hernoem ze.
    reg = er.async_get(hass)
    for e in [x for x in reg.entities.values() if x.platform == "accupilot"]:
        hass.states.async_remove(e.entity_id)
        reg.async_update_entity(
            e.entity_id, new_entity_id=e.entity_id.replace(".thuis_", ".accupilot_")
        )
    huis.prijzen([0.02, 0.1, 0.35, 0.2, 0.3, 0.05] * 16, [0.1, 0.4, 0.02, 0.3] * 24)
    huis.zon(0.8)
    huis.accupilot(soc=45)
    huis.ap("sensor", "opdracht", "Geen")
    await huis.start()
    await huis.naar(huis.nu() + timedelta(minutes=14, seconds=55))
    huis.meters(afname=11001.2, terug=9000.3)
    await huis.loop(16)
    s = hass.states

    def kopie(oud, nieuw, **attr):
        st = s.get(nieuw)
        s.async_set(oud, st.state, {**st.attributes, **attr})

    for n in ("prijzen", "invoer", "plan", "simulatie"):
        kopie(f"sensor.strategie_{n}", f"sensor.accustrategie_{n}")
    for n in (
        "rendement_laden",
        "rendement_ontladen",
        "slijtagekosten",
        "btw",
        "energiebelasting",
        "opslag_leverancier",
        "exportvergoeding",
        "zonbonus_percentage",
    ):
        kopie(f"input_number.strategie_{n}", f"number.accustrategie_{n}")
    for oud, nieuw in (
        ("eigen_verbruik_batterij", "eigen_verbruik_in_rust"),
        ("laadvermogen_planning", "laadvermogen_los_kwartier"),
        ("ontlaadvermogen_planning", "ontlaadvermogen_los_kwartier"),
        ("vermogen_bij_reeks", "laadvermogen_bij_reeks"),
    ):
        kopie(f"input_number.strategie_{oud}", f"number.accustrategie_{nieuw}")
    kopie("sensor.zendure_2400_ac_laadpercentage", "sensor.accupilot_laadpercentage")
    kopie(
        "input_number.zendure_2400_ac_minimaal_toegestaan_laadpercentage",
        "number.accupilot_minimaal_laadpercentage",
    )
    s.async_set(
        "sensor.zendure_2400_ac_indicatie_benodigde_energie",
        "1",
        {"totale_capaciteit_kwh": 8.0},
    )
    s.async_set("automation.zendure_strategie_werkelijke_kosten_bijhouden", "on")
    w = huis.co.gegevens.werkelijk
    w.dagen[0] = type(w.vandaag)("2026-12-20", [x / 10 for x in range(14)])
    huis.co.async_update_listeners()
    v = w.vandaag
    s.async_set(
        "input_text.strategie_werkelijk_vandaag",
        f"{v.datum};;{','.join(map(str, v.tellers))}",
    )
    d = w.dagen[0]
    s.async_set(
        "input_text.strategie_werkelijk_dag_1",
        f"{d.datum};{','.join(map(str, d.tellers))}",
    )
    return huis


@pytest.mark.parametrize(
    ("zoek", "bevat"),
    [
        ("Zon verwacht", "kWh"),
        ("Laden van het net", "blockquote"),
        ("Batterij levert op", "Netto resultaat"),
        ("Gemiddeld per dag", "Samenvatting per dag"),
    ],
)
async def test_zelfde_tekst_als_v05(hass, beide, zoek, bevat) -> None:
    oud = Template(_tekst(OUD, zoek), hass).async_render(parse_result=False)
    nieuw = Template(_tekst(NIEUW, zoek), hass).async_render(parse_result=False)
    for a, b in MODI.items():
        oud = oud.replace(a, b)

    def kaal(t):
        # Alleen de bronvermelding en de naam van de modus wijken af.
        t = re.sub(
            r"Elk kwartier bijgewerkt met de.*?gekozen\)|"
            r"Elk kwartier bijgewerkt met de.*?ingevuld\)",
            "",
            t,
        )
        t = t.replace("accustrategie_", "strategie_")
        t = re.sub(r"modus (Handmatig|Snel laden|Snel ontladen)", "modus", t)
        # Titel en modus heten nu hetzelfde; de modus staat er dan niet nog eens.
        t = re.sub(r" <small>· modus Alleen (laden|ontladen)</small>", "", t)
        return "\n".join(r.strip() for r in t.splitlines() if r.strip())

    assert bevat in nieuw
    assert kaal(nieuw) == kaal(oud)


async def test_alle_entiteiten_bestaan(hass, beide) -> None:
    t = NIEUW.read_text()
    ids = set(re.findall(r"\b(?:sensor|switch|number|select|text)\.accu\w+", t))
    ids -= {"number.accustrategie_", "sensor.accustrategie_werkelijk_dag_"}
    weg = {e for e in ids if hass.states.get(e) is None} - ACCUPILOT_EXTRA
    assert weg == set()
    assert not re.search(r"gielz|zendure|input_|fase", t, re.IGNORECASE)
    if pad := os.environ.get("DUMP_STATES"):
        alle = {
            s.entity_id: {"state": s.state, "attributes": dict(s.attributes)}
            for s in hass.states.async_all()
        }
        Path(pad).write_text(json.dumps(alle, default=str))


async def test_meldingen(hass, beide) -> None:
    tekst = _tekst(NIEUW, "Het plan wordt genegeerd")

    def toon():
        return Template(tekst, hass).async_render(parse_result=False)

    assert toon().strip() == ""
    beide.zet_extern(False)
    await hass.async_block_till_done()
    assert "wordt genegeerd" in toon()
    beide.zet_extern(True)
    beide.ap("switch", "sturing", "off")
    beide.ap("select", "modus", "Standby")
    await hass.async_block_till_done()
    assert "Leest alleen mee" in toon()
    assert "Eigen modus van Accupilot: Standby" in toon()
    controle = Template(_tekst(NIEUW, "Nog niet klaar"), hass)
    assert "Alles beschikbaar" in controle.async_render(parse_result=False)
    beide.co.gegevens.instellingen["btw"] = None
    await beide.co.async_refresh()
    uit = controle.async_render(parse_result=False)
    assert "Nog niet ingesteld: Btw" in uit and "Alles beschikbaar" not in uit


async def test_alle_teksten(hass, beide) -> None:
    """Elke tekstkaart laat zich uitrekenen, ook die de andere tests overslaan."""
    teksten = [
        k["content"] for k in _kaarten(load_yaml(NIEUW)) if k.get("type") == "markdown"
    ]
    assert teksten
    for tekst in teksten:
        Template(tekst, hass).async_render(parse_result=False)
