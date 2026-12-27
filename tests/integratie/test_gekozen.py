"""De gekozen modus per kwartier, voor de kwartieren die voorbij zijn."""

from datetime import datetime, timedelta

from tests.v05.scenario import TZ


def gekozen(hass) -> str:
    return hass.states.get("sensor.accustrategie_plan").attributes["gekozen"]


async def test_besluit_per_kwartier(hass, huis) -> None:
    await huis.start()
    assert huis.doet() == "Snel laden 3500"
    g = gekozen(hass)
    assert len(g) == 96
    assert g == "...." + "C" + "." * 91  # 01:00, een laadreeks
    # Vol midden in het kwartier: de keuze van dit kwartier blijft staan,
    # het volgende kwartier begint met Alleen laden.
    huis.ap("sensor", "laadpercentage", 100)
    huis.ap("sensor", "soc_limiet", "Laadlimiet bereikt")
    await hass.async_block_till_done()
    assert huis.doet() == "Alleen laden"
    assert gekozen(hass)[4] == "C"
    # Het kwartier dat voorbij is houdt zijn letter, in het plan is het een punt.
    await huis.loop(16)
    assert gekozen(hass)[4] == "C"
    assert huis.staat("sensor.accustrategie_plan")[4] == "."
    assert gekozen(hass)[5] in "HN"


async def test_ook_zonder_sturen(hass, huis) -> None:
    await huis.start(actief=False)
    assert gekozen(hass)[4] == "C"
    await huis.loop(16)
    assert gekozen(hass)[4] == "C" and gekozen(hass)[5] != "."


async def test_na_herstart_en_middernacht(hass, huis) -> None:
    await huis.start()
    await huis.loop(16)
    voor = gekozen(hass)
    assert await hass.config_entries.async_unload(huis.entry.entry_id)
    await huis.naar(huis.nu() + timedelta(minutes=2))
    assert await hass.config_entries.async_setup(huis.entry.entry_id)
    await hass.async_block_till_done()
    assert gekozen(hass) == voor
    # Nieuwe dag: de letters van gisteren zijn weg.
    huis.freezer.move_to(datetime(2026, 12, 22, 0, 0, 30, tzinfo=TZ))
    huis.prijzen([0.30] * 96)
    huis.zon()
    await huis.loop(1)
    g = gekozen(hass)
    assert g[0] != "." and set(g[1:]) == {"."}
    assert len(huis.co.gegevens.gekozen) == 1
