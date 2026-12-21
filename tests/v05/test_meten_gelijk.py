"""Meten, bijleren en kosten: gelijk aan de automatiseringen van v0.5.

De echte automatiseringen draaien in een nagebootst Home Assistant. Elke reeks
kwartieren krijgt dezelfde meterstanden, met uitval, terugsprongen, gaten en
een dagwissel.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import random

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import load_yaml
import pytest
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.accustrategie.kern.meten import meten
from custom_components.accustrategie.kern.werkelijk import Werkelijk, tel_op

from .scenario import TZ

BRON = Path(__file__).parent / "bron"
TEKSTEN = [
    "strategie_verbruiksprofiel_per_uur",
    "strategie_kwartiermeting",
    "strategie_werkelijk_vandaag",
    *(f"strategie_werkelijk_dag_{n}" for n in range(1, 5)),
]
METERS = [
    "sensor.zon",
    "sensor.zendure_2400_ac_energie_export",
    "sensor.zendure_2400_ac_energie_import",
    "sensor.afname",
    "sensor.levering",
]
EENHEID = ["Wh", "kWh", "kWh", "kWh", "MWh"]
FACTOR = [0.001, 1, 1, 1, 1000]
APP = "sensor.apparaat"


def _lijst(x):
    return "" if x is None else ",".join(str(v) for v in x)


async def _opzet(hass: HomeAssistant, module: bool, leertempo: float) -> None:
    await hass.config.async_set_time_zone("Europe/Amsterdam")
    teksten = list(TEKSTEN)
    if module:
        teksten += ["strategie_apparaat_profiel_per_uur", "strategie_apparaat_meting"]
        hass.states.async_set(
            "sensor.strategie_bronnen_apparaat", "ok", {"energie": APP}
        )
    assert await async_setup_component(
        hass, "input_text", {"input_text": {t: {"max": 255} for t in teksten}}
    )
    hass.states.async_set("input_number.strategie_profiel_leertempo", str(leertempo))
    hass.states.async_set(
        "sensor.strategie_bronnen",
        "ok",
        {
            "zon_opbrengst": METERS[0],
            "net_verbruik": METERS[3],
            "net_teruglevering": METERS[4],
        },
    )
    async_mock_service(hass, "logbook", "log")
    autos = [
        {**load_yaml(BRON / f"automatisering_{n}.yaml"), "id": n}
        for n in ("verbruik_meten", "kosten_bijhouden")
    ]
    autos[0]["triggers"] = [{"trigger": "event", "event_type": "meet_nu"}]
    assert await async_setup_component(hass, "automation", {"automation": autos})
    await hass.async_block_till_done()


@pytest.mark.parametrize("zaad", range(8))
async def test_meten_en_kosten_gelijk(hass, freezer, zaad) -> None:
    r = random.Random(zaad)
    module = zaad % 2 == 1
    leertempo = [0, 5, 20, 30][zaad % 4]
    nu = datetime(2026, 12, 20, 21, 0, tzinfo=TZ) + timedelta(hours=r.randint(0, 2))
    freezer.move_to(nu)
    await _opzet(hass, module, leertempo)

    standen = [3000.0, 200.0, 240.0, 11000.0, 9000.0]
    app_stand = 5000.0
    meting = app_meting = profiel = app_profiel = None
    w = Werkelijk()
    for stap in range(26):
        if stap:
            nu += timedelta(minutes=r.choice([15] * 9 + [30, 45, 90]))
        freezer.move_to(nu)
        if r.random() < 0.8:
            standen[0] += r.choice([0, 0.2, 0.6])
            standen[r.choice([1, 2])] += r.random() * 0.8
            standen[3] += r.random() * 0.7
            standen[4] += r.choice([0, 0.3])
            app_stand += r.random() * 0.3
        # Drie decimalen, zoals echte meters. Bij een verschil onder 0,0001 kWh
        # breekt v0.5 af: '2.9e-05' blijft daar tekst (fout in v0.5).
        standen = [round(x, 3) for x in standen]
        ruw = list(standen)
        soort = r.random()
        if soort < 0.08:
            ruw[r.randrange(5)] = None  # meter weg
        elif soort < 0.16:
            ruw[r.randrange(5)] -= 0.3  # terugsprong
        elif soort < 0.24:
            standen[r.randrange(5)] += 12  # grote sprong
            ruw = list(standen)
        for e, s, eenh, f in zip(METERS, ruw, EENHEID, FACTOR, strict=True):
            hass.states.async_set(
                e,
                "unavailable" if s is None else str(round(s / f, 6)),
                {"unit_of_measurement": eenh},
            )
        app_weg = module and r.random() < 0.1
        mee = module and r.random() < 0.8
        hass.states.async_set(
            APP,
            "unavailable" if app_weg else str(round(app_stand, 3)),
            {"unit_of_measurement": "kWh"},
        )
        if module:
            hass.states.async_set(
                "input_boolean.strategie_apparaat_meenemen", "on" if mee else "off"
            )
        # Prijzen vanaf middernacht van de dag waar het kwartier in valt, zodat
        # de fout van v0.5 bij 00:00 hier niet meespeelt (aparte test).
        dag = (nu - timedelta(seconds=450)).replace(hour=0, minute=0, second=0)
        start = int(dag.timestamp())
        imp = [round(0.2 + (i * 7 % 13) / 100, 5) for i in range(96)]
        exp = [round(0.05 + (i * 5 % 11) / 100, 5) for i in range(96)]
        zonder_prijs = r.random() < 0.08
        hass.states.async_set(
            "sensor.strategie_prijzen",
            "unavailable" if zonder_prijs else "0.1",
            {
                "start": start,
                "interval_s": 900,
                "import": imp,
                "export": exp,
                "import_nu": 0.3,
            },
        )

        hass.bus.async_fire("meet_nu")
        await hass.async_block_till_done()

        def prijs(ts, start=start, imp=imp, exp=exp, weg=zonder_prijs):
            ix = int((ts - start) // 900)
            return None if weg else (imp[ix], exp[ix])

        gelezen = [
            None if s is None else float(str(round(s / f, 6))) * f
            for s, f in zip(ruw, FACTOR, strict=True)
        ]
        uit = meten(
            nu.timestamp(),
            gelezen,
            meting,
            profiel,
            leertempo,
            TZ,
            apparaat_module=module,
            apparaat_stand=None if app_weg else round(app_stand, 3),
            apparaat_vorige=app_meting,
            apparaat_profiel=app_profiel,
            apparaat_vandaag=mee,
        )
        if uit.opgeslagen:
            meting = uit.meting
            app_meting = uit.apparaat_meting or app_meting
            profiel = uit.profiel or profiel
            app_profiel = uit.apparaat_profiel or app_profiel
            w = tel_op(w, meting, prijs, nu.timestamp(), TZ)

        def t(naam):
            x = hass.states.get(f"input_text.{naam}").state
            return "" if x == "unknown" else x

        wat = f"zaad {zaad}, stap {stap}, {nu}"
        if meting:
            ts, st, d, zon, huis = t("strategie_kwartiermeting").split(";")
            assert int(ts) == meting.ts, wat
            assert [float(x) for x in st.split(",")] == meting.standen, wat
            assert (d == "") == (meting.verschillen is None), wat
            if d:
                assert [float(x) for x in d.split(",")] == meting.verschillen, wat
            assert (float(zon), float(huis)) == (meting.zon, meting.huis), wat
        assert t("strategie_verbruiksprofiel_per_uur") == _lijst(profiel), wat
        if module:
            assert t("strategie_apparaat_profiel_per_uur") == _lijst(app_profiel), wat
        if w.vandaag:
            datum, _, tellers = t("strategie_werkelijk_vandaag").split(";")
            assert datum == w.vandaag.datum, wat
            assert [float(x) for x in tellers.split(",")] == w.vandaag.tellers, wat
        for n, d in enumerate(w.dagen, 1):
            oud = t(f"strategie_werkelijk_dag_{n}")
            if d is None:
                assert oud == "", wat
            else:
                datum, tellers = oud.split(";")
                assert datum == d.datum, wat
                assert [float(x) for x in tellers.split(",")] == d.tellers, wat
    assert profiel is not None
    assert w.vandaag is not None
