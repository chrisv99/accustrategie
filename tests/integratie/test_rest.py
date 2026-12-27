"""Installeren, instellingen, meten, dagwissel en overnemen uit v0.5."""

from datetime import datetime, timedelta

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
import pytest

from custom_components.accustrategie.const import INSTELLINGEN
from custom_components.accustrategie.opslag import naar_dict, uit_dict
from tests.v05.harness import PAKKET, REEKS
from tests.v05.scenario import TZ

from .conftest import CONF


async def _flow(hass, invoer):
    r = await hass.config_entries.flow.async_init(
        "accustrategie", context={"source": "user"}
    )
    return await hass.config_entries.flow.async_configure(r["flow_id"], invoer)


async def test_installeren(hass, huis) -> None:
    r = await _flow(hass, {**CONF, "overnemen_v05": False})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert huis.staat("switch.accustrategie_strategie_actief") == "off"
    # Niets ingevuld: geen aangenomen waarden, dus geen prijzen en geen plan.
    assert huis.staat("number.accustrategie_btw") == "unknown"
    assert huis.staat("number.accustrategie_laadvermogen_bij_reeks") == "3500"
    assert huis.staat("number.accustrategie_ontlaadvermogen_bij_reeks") == "3500"
    for s in ("prijzen", "invoer", "plan", "simulatie"):
        assert huis.staat(f"sensor.accustrategie_{s}") == "unavailable"
    m = hass.states.get("sensor.accustrategie_controle").attributes["fouten"]
    assert any("Nog niet ingesteld" in x and "Btw" in x for x in m)


@pytest.mark.parametrize(
    "attr",
    [
        {"additional_costs_current_hour": 0.12},
        {"additional_costs_current_hour": None},
        {"unit_of_measurement": "EUR/MWh"},
        {"price_in_cents": True},
        {"raw_today": None},
    ],
)
async def test_verkeerde_nordpool(hass, huis, attr) -> None:
    huis.prijzen([0.1], **attr)
    r = await _flow(hass, {**CONF, "overnemen_v05": False})
    assert r["errors"] == {"nordpool": "nordpool"}
    assert r["description_placeholders"]["uitleg"]


async def test_vermogen_is_geen_meterstand(hass, huis) -> None:
    hass.states.async_set("sensor.w", "500", {"unit_of_measurement": "W"})
    r = await _flow(hass, {**CONF, "p1_afname": "sensor.w", "overnemen_v05": False})
    assert r["errors"] == {"p1_afname": "meter"}


async def test_bronnen_wijzigen(hass, huis) -> None:
    await huis.start()
    r = await hass.config_entries.options.async_init(huis.entry.entry_id)
    zonder = {k: CONF[k] for k in ("nordpool", "p1_afname", "p1_teruglevering")}
    r = await hass.config_entries.options.async_configure(r["flow_id"], zonder)
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert huis.co.bron("zon_vandaag") is None  # leeggemaakt blijft leeg
    assert huis.staat("number.accustrategie_btw") == "21.0"


def test_zelfde_grenzen_als_v05() -> None:
    oud = {**PAKKET["input_number"], **REEKS["input_number"]}
    assert len(INSTELLINGEN) == 17
    for i in INSTELLINGEN:
        o = oud[i.v05 or "strategie_vermogen_bij_reeks"]
        assert (i.laag, i.hoog, i.stap) == (o["min"], o["max"], o["step"]), i.key


async def test_solcast_weg_is_geen_plan_zonder_zon(hass, huis) -> None:
    await huis.start()
    hass.states.async_set("sensor.zon_v", "unavailable")
    await huis.loop(1)
    assert huis.staat("sensor.accustrategie_invoer") == "unavailable"
    assert huis.staat("sensor.accustrategie_plan") == "unavailable"


async def test_profiel_met_de_hand(hass, huis) -> None:
    await huis.start(actief=False)
    e = "text.accustrategie_verbruiksprofiel_per_uur"

    async def zet(w):
        await hass.services.async_call(
            "text", "set_value", {"entity_id": e, "value": w}, blocking=True
        )

    await zet(",".join(["250"] * 24))
    assert huis.staat(e) == ",".join(["250.0"] * 24)
    v = hass.states.get("sensor.accustrategie_invoer").attributes["verbruik"]
    assert v[0] == pytest.approx(0.0625)
    for fout in ("1,2,3", ",".join(["x"] * 24), ",".join(["-5"] * 24)):
        with pytest.raises(ServiceValidationError):
            await zet(fout)


async def test_middernacht(hass, huis) -> None:
    """De meting van 00:00 hoort bij gisteren: prijs, dag en apparaat."""
    huis.freezer.move_to(datetime(2026, 12, 21, 23, 40, 5, tzinfo=TZ))
    huis.prijzen([0.10] * 96, [0.50] * 96)
    huis.zon()
    await huis.start(actief=False)
    g = huis.co.gegevens
    g.schakelaars.update(apparaat_vandaag=True, apparaat_morgen=False)
    await huis.naar(datetime(2026, 12, 21, 23, 45, 0, 100, tzinfo=TZ))
    assert g.meting.verschillen is None  # eerste meting
    huis.meters(afname=11000.5, airco=500.2)
    await huis.naar(datetime(2026, 12, 21, 23, 59, 30, tzinfo=TZ))
    await huis.naar(datetime(2026, 12, 22, 0, 0, 0, 100, tzinfo=TZ))
    d = g.werkelijk.vandaag
    imp = round((0.10 + 0.02 + 0.088) * 1.21, 5)
    assert d.datum == "2026-12-21"
    assert d.tellers[11] == pytest.approx(0.5 * imp, abs=1e-4)  # v0.5: prijs van 0:00
    assert g.apparaat_profiel is not None  # gisteren stond het apparaat aan
    assert not g.schakelaars["apparaat_vandaag"]  # daarna de stand van morgen
    # Volgende kwartier: nieuwe dag, gisteren schuift door.
    huis.prijzen([0.50] * 96)
    huis.meters(afname=11000.6, airco=500.2)
    await huis.naar(datetime(2026, 12, 22, 0, 14, 0, tzinfo=TZ))
    await huis.naar(datetime(2026, 12, 22, 0, 15, 0, 100, tzinfo=TZ))
    assert g.werkelijk.vandaag.datum == "2026-12-22"
    assert g.werkelijk.dagen[0].datum == "2026-12-21"
    assert huis.staat("sensor.accustrategie_werkelijk_dag_1") == "2026-12-21"


V05 = {
    "input_number.strategie_btw": "21.0",
    "input_number.strategie_opslag_leverancier": "0.02",
    "input_number.strategie_vermogen_bij_reeks": "3600.0",
    "input_number.strategie_minimale_winstmarge": "unknown",
    "input_boolean.strategie_actief": "on",
    "input_boolean.strategie_zonbonus_terugleveren": "on",
    "input_boolean.strategie_apparaat_meenemen": "on",
    "input_boolean.strategie_apparaat_meenemen_morgen": "off",
    "input_text.strategie_verbruiksprofiel_per_uur": ",".join(["172.1"] * 24),
    "input_text.strategie_apparaat_profiel_per_uur": "beschadigd",
    "input_text.strategie_kwartiermeting": (
        "1797811200;0.0,227.0,268.0,11000.0,9000.0;0.0,0.0,0.0,0.276,0.0;0.0;0.276"
    ),
    "input_text.strategie_apparaat_meting": "1797811200;500.0",
    "input_text.strategie_werkelijk_vandaag": "2026-12-21;;" + ",".join(["1.5"] * 14),
    "input_text.strategie_werkelijk_dag_1": "2026-12-20;" + ",".join(["0.5"] * 14),
}


@pytest.mark.parametrize("bij_installatie", [True, False])
async def test_overnemen(hass, huis, bij_installatie) -> None:
    for e, w in V05.items():
        hass.states.async_set(e, w)
    voor = {e: hass.states.get(e) for e in V05}
    await huis.start(conf={**CONF, "overnemen_v05": bij_installatie}, vul=False)
    if not bij_installatie:
        r = await hass.services.async_call(
            "accustrategie",
            "overnemen_uit_v05",
            blocking=True,
            return_response=True,
        )
        assert "Btw: 21 %" in r["overgenomen"]
    g = huis.co.gegevens
    assert g.instellingen["btw"] == 21
    assert g.instellingen["laadvermogen_reeks"] == 3500  # besluit: niet uit v0.5
    assert g.instellingen["winstmarge"] is None
    assert not g.schakelaars["actief"]  # nooit vanzelf aan
    assert g.schakelaars["zonbonus"] and g.schakelaars["apparaat_vandaag"]
    assert g.profiel == [172.1] * 24
    assert g.apparaat_profiel is None
    assert g.meting.standen[3] == 11000
    assert g.werkelijk.vandaag.tellers == [1.5] * 14
    assert g.werkelijk.dagen[0].datum == "2026-12-20"
    assert "overnemen_v05" not in huis.entry.data or not bij_installatie
    assert all(hass.states.get(e) is s for e, s in voor.items())


async def test_oude_apparaatknop_wijkt_af(hass, huis) -> None:
    hass.states.async_set("input_boolean.strategie_apparaat_meenemen", "on")
    await huis.start(actief=False)

    def meldingen():
        a = hass.states.get("sensor.accustrategie_controle").attributes
        return [x for x in a["waarschuwingen"] if "strategie_apparaat_meenemen" in x]

    assert len(meldingen()) == 1
    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": "switch.accustrategie_apparaat_vandaag"},
        blocking=True,
    )
    assert meldingen() == []


async def test_opslag_overleeft_herladen(hass, huis) -> None:
    await huis.start(actief=False)
    await huis.naar(huis.nu() + timedelta(minutes=15))
    assert await hass.config_entries.async_reload(huis.entry.entry_id)
    await hass.async_block_till_done()
    g = huis.co.gegevens
    assert g.meting is not None
    assert g.profiel == [400.0] * 24


async def test_plan_bij_leeg_profiel(hass, huis) -> None:
    """Direct na installatie is er een plan, met de melding dat er geleerd wordt."""
    huis.prijzen([0.02, 0.1, 0.35, 0.2] * 24, [0.1] * 96)
    huis.zon(0.8)
    huis.accupilot(soc=45)
    await huis.start()
    huis.co.gegevens.zet_profiel("profiel", None)
    await huis.co.async_refresh()
    assert huis.co.data.invoer.verbruik[0] == 0
    assert huis.co.data.uitkomst is not None


async def test_vol_geweest_blijft_bewaard(hass, huis) -> None:
    """Vol geweest geldt tot onder 95%, ook na een herstart."""
    huis.prijzen([0.02, 0.1, 0.35, 0.2] * 24, [0.1] * 96)
    huis.zon(0.8)
    huis.accupilot(soc=100)
    await huis.start()
    assert huis.co.gegevens.vol_geweest
    assert uit_dict(naar_dict(huis.co.gegevens)).vol_geweest
    for soc, vol in ((96, True), (94, False), (97, False)):
        huis.ap("sensor", "laadpercentage", soc)
        await huis.co.async_refresh()
        assert huis.co.gegevens.vol_geweest is vol
