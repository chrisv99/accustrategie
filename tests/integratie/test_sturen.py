"""Sturen: naadloos, overrulen, herstart en een plan dat wegvalt."""

from datetime import datetime, timedelta

from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.accustrategie.kern.planner import Planuitkomst
from tests.v05.scenario import TZ


async def zet(hass, dienst, e, **data):
    domein = e.split(".")[0]
    await hass.services.async_call(
        domein, dienst, {"entity_id": e, **data}, blocking=True
    )
    await hass.async_block_till_done()


async def test_uit_rekent_mee_en_stuurt_niet(hass, huis) -> None:
    await huis.start(actief=False)
    await huis.loop(30)
    assert huis.verstuurd == []
    assert len(huis.staat("sensor.accustrategie_plan")) == 96
    assert huis.staat("sensor.accustrategie_sturing") == "Uit"
    # Aan: direct sturen. Uit: één keer stoppen.
    await zet(hass, "turn_on", "switch.accustrategie_strategie_actief")
    assert huis.verstuurd[-1][0] == "geef"
    assert huis.staat("sensor.accustrategie_sturing") == "Stuurt"
    await zet(hass, "turn_off", "switch.accustrategie_strategie_actief")
    await huis.loop(20)
    assert [x[0] for x in huis.verstuurd] == ["geef", "stop"]


async def test_dag_naadloos(hass, huis) -> None:
    """Een hele dag: nooit terug naar de eigen modus, niets onnodig dubbel."""
    huis.prijzen([0.02, 0.30, 0.15, 0.40, 0.05, 0.25] * 16)
    await huis.start()
    huis.verloop = [huis.doet()]
    for i in range(4 * 12):
        # Het percentage schommelt; dat mag binnen een kwartier niets wisselen.
        huis.ap("sensor", "laadpercentage", 40 + i % 7)
        voor = len(huis.verloop)
        await huis.loop(15, 60)
        assert len(huis.verloop) - voor <= 1, huis.verloop[voor - 1 :]
    assert not [x for x in huis.verloop if x.startswith("eigen")]
    assert len(set(huis.verloop)) > 1


async def test_reeks_via_snel_met_reeksvermogen(hass, huis) -> None:
    await huis.start()
    assert huis.doet() == "Snel laden 3500"
    nu = "sensor.accustrategie_laadvermogen_nu"
    assert huis.staat(nu) == "3500"
    assert hass.states.get(nu).attributes["geldt_voor"] == "Reeks"
    assert huis.staat("sensor.accustrategie_ontlaadvermogen_nu") == "4000"
    e = "number.accustrategie_{}_bij_reeks"
    await zet(hass, "set_value", e.format("ontlaadvermogen"), value=2000)
    await zet(hass, "set_value", e.format("laadvermogen"), value=3000)
    assert huis.staat(nu) == "3500"  # de lopende opdracht staat dit kwartier vast
    await huis.loop(15)
    assert huis.doet() == "Snel laden 3000"
    assert huis.staat(nu) == "3000"


async def test_maximum_van_de_batterij_geldt_direct(hass, huis) -> None:
    await huis.start()
    assert huis.doet() == "Snel laden 3500"
    huis.ap("number", "max_laadvermogen", 2000)
    huis.ap("number", "omvormer_max_ontladen", 1500)
    await huis.loop(2)
    assert huis.doet() == "Snel laden 2000"
    assert huis.staat("sensor.accustrategie_laadvermogen_nu") == "2000"
    huis.ap("number", "max_ontlaadvermogen", 2400)
    await huis.loop(2)
    assert huis.staat("sensor.accustrategie_ontlaadvermogen_nu") == "1500"


async def test_oude_reeksinstelling_gesplitst(hass, huis, hass_storage) -> None:
    """Van 0.3: één waarde gaat naar beide instellingen, de oude entiteit weg."""
    await huis.start(actief=False)
    entry = huis.entry
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    inst = hass_storage[f"accustrategie.{entry.entry_id}"]["data"]["instellingen"]
    del inst["laadvermogen_reeks"], inst["ontlaadvermogen_reeks"]
    inst["vermogen_reeks"] = 3000.0
    reg = er.async_get(hass)
    oud = reg.async_get_or_create(
        "number", "accustrategie", "accustrategie_vermogen_reeks", config_entry=entry
    ).entity_id
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert reg.async_get(oud) is None
    for k in ("laadvermogen", "ontlaadvermogen"):
        assert huis.staat(f"number.accustrategie_{k}_bij_reeks") == "3000.0"


async def test_externe_opdrachten_uit_en_aan(hass, huis) -> None:
    await huis.start()
    n = len(huis.verstuurd)
    huis.zet_extern(False)
    await hass.async_block_till_done()
    await huis.loop(30)
    assert len(huis.verstuurd) == n  # niets gestuurd, ook geen stop
    assert not huis.extern()  # de schakelaar blijft van de gebruiker
    assert huis.staat("sensor.accustrategie_sturing") == "Genegeerd"
    assert len(huis.staat("sensor.accustrategie_plan")) == 96  # rekent door
    huis.zet_extern(True)
    await hass.async_block_till_done()
    assert huis.doet() == "Snel laden 3500"  # direct, zonder te wachten


@pytest.mark.parametrize("extern", [True, False])
async def test_herstart(hass, huis, extern) -> None:
    await huis.start()
    if not extern:
        huis.zet_extern(False)
        await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(huis.entry.entry_id)
    n = len(huis.verstuurd)
    huis.opdracht = None  # Accupilot is zijn opdracht kwijt na een herstart
    await huis.naar(huis.nu() + timedelta(minutes=2))
    assert await hass.config_entries.async_setup(huis.entry.entry_id)
    await hass.async_block_till_done()
    assert huis.staat("switch.accustrategie_strategie_actief") == "on"
    assert huis.staat("number.accustrategie_btw") == "21.0"
    if extern:
        assert huis.doet() == "Snel laden 3500"
    else:
        await huis.loop(10)
        assert len(huis.verstuurd) == n
        assert not huis.extern()


async def test_accupilot_later_dan_wij(hass, huis) -> None:
    """Na een herstart kan Accupilot nog even niet beschikbaar zijn."""
    huis.ap("sensor", "laadpercentage", "unavailable")
    await huis.start()
    assert huis.verstuurd == []
    huis.ap("sensor", "laadpercentage", 20)
    await huis.loop(1, 15)
    assert huis.doet() == "Snel laden 3500"


async def test_plan_weg(hass, huis) -> None:
    await huis.start()
    goed = hass.states.get("sensor.nordpool_test")
    hass.states.async_set("sensor.nordpool_test", "unavailable")
    await huis.loop(3)
    assert huis.doet() == "Snel laden 3500"  # even weg: niets veranderen
    assert huis.staat("sensor.accustrategie_plan") == "unavailable"
    await huis.loop(4)
    assert huis.doet() == "eigen: Nul op de meter"
    assert huis.verstuurd[-1][0] == "stop"
    assert huis.staat("sensor.accustrategie_sturing") == "Geen plan"
    hass.states.async_set(goed.entity_id, goed.state, goed.attributes)
    await huis.loop(1)
    assert huis.doet() == "Snel laden 3500"


async def test_berekening_blijft_mislukken(hass, huis, monkeypatch) -> None:
    await huis.start()

    def stuk(_):
        raise ZeroDivisionError

    monkeypatch.setattr("custom_components.accustrategie.coordinator.reken", stuk)
    await huis.loop(18)
    assert huis.verstuurd[-1][0] == "stop"
    assert huis.doet().startswith("eigen")


async def test_versturen_mislukt_en_lukt_weer(hass, huis) -> None:
    huis.stuk = True
    await huis.start()
    a = hass.states.get("sensor.accustrategie_sturing").attributes
    assert "mislukt" in a["laatste_fout"]
    huis.stuk = False
    await huis.loop(1)
    assert huis.doet() == "Snel laden 3500"


async def test_vol_bij_laadlimiet(hass, huis) -> None:
    await huis.start()
    huis.ap("sensor", "laadpercentage", 100)
    await hass.async_block_till_done()
    assert huis.doet() == "Snel laden 3500"  # 100% maar nog geen laadlimiet
    huis.ap("sensor", "soc_limiet", "Laadlimiet bereikt")
    await hass.async_block_till_done()
    assert huis.doet() == "Alleen laden"


async def test_leest_alleen_mee_en_eigen_modus(hass, huis) -> None:
    huis.eigen_modus = "Standby"
    huis.accupilot()
    huis.ap("switch", "sturing", "off")
    await huis.start()
    await huis.loop(1)
    assert huis.staat("sensor.accustrategie_sturing") == "Leest alleen mee"
    m = hass.states.get("sensor.accustrategie_controle").attributes["waarschuwingen"]
    assert any("Standby" in x for x in m)


async def test_oude_opdracht_komt_niet_terug(hass, huis) -> None:
    """Bij een wissel ververst Accupilot zelf; dat mag niet dubbel sturen."""
    huis.prijzen([0.10] * 4 + [0.02] * 2 + [0.30] * 90)
    await huis.start()
    huis.verloop = [huis.doet()]
    await huis.loop(60, 20)
    assert len(huis.verloop) == len(set(huis.verloop)), huis.verloop


def test_planuitkomst_zonder_plan() -> None:
    assert Planuitkomst(None, None, "Geen", None, None).plan is None


async def test_dagwissel_met_bronnen_die_na_elkaar_omgaan(hass, huis) -> None:
    """27 december: Solcast vandaag was al om, Solcast morgen nog niet."""
    huis.freezer.move_to(datetime(2026, 12, 21, 23, 40, 5, tzinfo=TZ))
    huis.prijzen([0.10] * 96, [0.02] * 28 + [0.30] * 68)
    huis.zon()
    huis.accupilot(soc=60)
    await huis.start()
    await huis.naar(datetime(2026, 12, 21, 23, 59, 50, tzinfo=TZ))
    voor, eind = huis.doet(), huis.eind
    huis.verloop.clear()
    middernacht = datetime(2026, 12, 22, 0, 0, 0, 300000, tzinfo=TZ)
    huis.freezer.move_to(middernacht)
    morgen = hass.states.get("sensor.zon_m")
    hass.states.async_set("sensor.zon_v", "2", morgen.attributes)
    await huis.naar(middernacht)
    enkel = huis.co._res.invoer.zon
    assert huis.doet() == voor
    assert huis.eind >= eind and huis.eind - huis.nu().timestamp() > 300
    assert huis.staat("sensor.accustrategie_plan")  # het plan blijft zichtbaar
    # Nu gaan ook de andere bronnen om.
    huis.zon()
    huis.prijzen([0.02] * 28 + [0.30] * 68)
    await huis.naar(datetime(2026, 12, 22, 0, 0, 40, tzinfo=TZ))
    assert huis.doet() == voor and huis.co._res.invoer.zon[:96] == enkel[96:192]
    assert huis.co.gegevens.gekozen.get(huis.co._res.kwartier) is None
    await huis.naar(datetime(2026, 12, 22, 0, 1, 0, 100, tzinfo=TZ))
    assert huis.co.gegevens.gekozen[huis.co._res.kwartier] == huis.co._res.letter
    assert huis.co.sturing._kwartier == huis.co._res.kwartier
    assert not any(v.startswith("eigen") for v in huis.verloop)
