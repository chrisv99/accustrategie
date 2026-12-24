"""Een nagebootst huis: Nordpool, Solcast, P1 en Accupilot."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
import voluptuous as vol

from tests.v05.scenario import TZ, intervallen

NP = "sensor.nordpool_test"
CONF = {
    "nordpool": NP,
    "p1_afname": "sensor.p1_afname",
    "p1_teruglevering": "sensor.p1_terug",
    "zon_vandaag": "sensor.zon_v",
    "zon_morgen": "sensor.zon_m",
    "apparaat_energie": "sensor.airco",
    "apparaat_naam": "Airco",
}
INSTELLINGEN = {
    "opslag": 0.02,
    "energiebelasting": 0.088,
    "btw": 21,
    "exportvergoeding": 0.02,
    "zonbonus_percentage": 10,
    "winstmarge": 0.01,
    "slijtage": 0.015,
    "planblok": 15,
    "zon_voorzichtigheid": 20,
    "rendement_laden": 92,
    "rendement_ontladen": 92,
    "eigen_verbruik": 5,
    "laadvermogen_los": 4000,
    "ontlaadvermogen_los": 4000,
    "leertempo": 20,
}


@pytest.fixture(autouse=True)
def _aan(enable_custom_integrations):
    return


class Huis:
    """Zet de toestanden en speelt Accupilot na."""

    def __init__(self, hass: HomeAssistant, freezer) -> None:
        self.hass, self.freezer = hass, freezer
        self.voor = "thuis"
        self.opdracht: tuple | None = None
        self.eind: float = 0
        self.eigen_modus = "Nul op de meter"
        self.verstuurd: list[tuple[str, dict]] = []
        self.verloop: list[str] = []  # wat de batterij achter elkaar doet
        self.stuk = False
        self.entry: MockConfigEntry | None = None

    # ── Wereld ──
    def nu(self) -> datetime:
        return datetime.now(TZ)

    def prijzen(self, vandaag: list[float], morgen: list[float] | None = None, **a):
        d = self.nu()

        def lijst(w, dag):
            return [
                {"start": s, "end": e, "value": w[i % len(w)]}
                for i, (s, e) in enumerate(intervallen(dag, 900))
            ]

        self.hass.states.async_set(
            NP,
            str(vandaag[0]),
            {
                "raw_today": lijst(vandaag, d),
                "raw_tomorrow": lijst(morgen, d + timedelta(days=1)) if morgen else [],
                "tomorrow_valid": morgen is not None,
                "unit_of_measurement": "EUR/kWh",
                "additional_costs_current_hour": 0.0,
                **a,
            },
        )

    def zon(self, w: float = 0.0) -> None:
        for e, dagen in (("sensor.zon_v", 0), ("sensor.zon_m", 1)):
            dag = self.nu() + timedelta(days=dagen)
            fc = [
                {"period_start": s, "pv_estimate": w, "pv_estimate10": w}
                for s, _ in intervallen(dag, 1800)
            ]
            self.hass.states.async_set(e, "1", {"detailedForecast": fc})

    def meters(self, afname=11000.0, terug=9000.0, airco=500.0) -> None:
        for e, w in (
            ("sensor.p1_afname", afname),
            ("sensor.p1_terug", terug),
            ("sensor.airco", airco),
        ):
            self.hass.states.async_set(e, str(w), {"unit_of_measurement": "kWh"})

    def ap(self, domein: str, key: str, waarde, **attr) -> None:
        reg = er.async_get(self.hass)
        # Bewust andere namen dan accupilot_*: alleen de unique_id telt.
        naam = f"{self.voor}_{key}"
        e = reg.async_get_or_create(
            domein, "accupilot", f"accupilot_{key}", suggested_object_id=naam
        )
        self.hass.states.async_set(e.entity_id, str(waarde), attr)

    def accupilot(self, **anders) -> None:
        kwh = {"unit_of_measurement": "kWh"}
        self.ap("sensor", "laadpercentage", anders.get("soc", 20))
        self.ap("sensor", "totale_capaciteit", 8.0)
        self.ap("sensor", "vermogen", 0)
        self.ap("sensor", "soc_limiet", "Normale werking")
        self.ap("sensor", "energie_import", 268.0, **kwh)
        self.ap("sensor", "energie_export", 227.0, **kwh)
        for k, w in {
            "minimaal_laadpercentage": 10,
            "maximaal_laadpercentage": 100,
            "max_laadvermogen": 4000,
            "max_ontlaadvermogen": 4000,
            "snel_laadvermogen": 4000,
            "snel_ontlaadvermogen": 4000,
            "laden_starten_bij": 400,
            "laden_stoppen_onder": 200,
            "oplaadmarge": 50,
            "ontladen_starten_bij": 150,
            "ontladen_stoppen_onder": 100,
            "ontlaadmarge": 4,
        }.items():
            self.ap("number", k, w)
        self.ap("switch", "externe_opdrachten", anders.get("extern", "on"))
        self.ap("switch", "sturing", "on")
        self.ap("select", "modus", self.eigen_modus)

    # ── Accupilot ──
    def diensten(self) -> None:
        async def geef(call) -> None:
            if self.stuk:
                raise vol.Invalid("stuk")
            self.verstuurd.append(("geef", dict(call.data)))
            if not self.extern():
                return
            self.opdracht = (call.data["modus"], call.data.get("vermogen"))
            self.eind = self.nu().timestamp() + call.data["duur"] * 60
            self.noteer()
            # Zoals echt: na een opdracht ververst Accupilot zijn sensoren.
            self.tik = getattr(self, "tik", 0) + 1
            e = f"sensor.{self.voor}_laadpercentage"
            self.hass.states.async_set(
                e, self.hass.states.get(e).state, {"tik": self.tik}
            )

        async def stop(call) -> None:
            self.verstuurd.append(("stop", {}))
            self.opdracht = None
            self.noteer()

        self.hass.services.async_register(
            "accupilot",
            "geef_opdracht",
            geef,
            vol.Schema(
                {
                    vol.Required("modus"): str,
                    vol.Optional("vermogen"): vol.Coerce(float),
                    vol.Required("duur"): vol.Coerce(float),
                    vol.Optional("reden"): str,
                }
            ),
        )
        self.hass.services.async_register("accupilot", "stop_opdracht", stop)

    def extern(self) -> bool:
        return (
            self.hass.states.get(f"switch.{self.voor}_externe_opdrachten").state == "on"
        )

    def zet_extern(self, aan: bool) -> None:
        if not aan:
            self.opdracht = None
        self.noteer()
        self.ap("switch", "externe_opdrachten", "on" if aan else "off")

    def doet(self) -> str:
        if self.opdracht and self.nu().timestamp() >= self.eind:
            self.opdracht = None
        if self.opdracht is None:
            return f"eigen: {self.eigen_modus}"
        m, w = self.opdracht
        return m if w is None else f"{m} {w:.0f}"

    def noteer(self) -> None:
        d = self.doet()
        if not self.verloop or self.verloop[-1] != d:
            self.verloop.append(d)

    # ── Tijd en opzet ──
    async def naar(self, t: datetime) -> None:
        self.freezer.move_to(t)
        async_fire_time_changed(self.hass, t)
        await self.hass.async_block_till_done(wait_background_tasks=True)
        self.noteer()

    async def loop(self, minuten: int, stap_s: int = 60) -> None:
        for _ in range(minuten * 60 // stap_s):
            await self.naar(self.nu() + timedelta(seconds=stap_s))

    async def start(
        self, actief: bool = True, conf: dict | None = None, vul: bool = True
    ) -> None:
        self.entry = MockConfigEntry(
            domain="accustrategie", title="Accustrategie", data=conf or CONF
        )
        self.entry.add_to_hass(self.hass)
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()
        if vul:
            g = self.co.gegevens
            g.instellingen.update(INSTELLINGEN)
            g.zet_profiel("profiel", [400.0] * 24)
            g.schakelaars["actief"] = actief
            await self.co.async_refresh()
            await self.hass.async_block_till_done()

    @property
    def co(self):
        return self.entry.runtime_data

    def staat(self, e: str) -> str:
        return self.hass.states.get(e).state


@pytest.fixture
async def huis(hass: HomeAssistant, freezer) -> Huis:
    await hass.config.async_set_time_zone("Europe/Amsterdam")
    freezer.move_to(datetime(2026, 12, 21, 1, 0, 5, tzinfo=TZ))
    h = Huis(hass, freezer)
    # Goedkoop van 01:00 tot 02:45, te kort om vol te laden: nu laden is het beste.
    h.prijzen([0.10] * 4 + [0.02] * 7 + [0.30] * 85)
    h.zon()
    h.meters()
    h.accupilot()
    h.diensten()
    return h
