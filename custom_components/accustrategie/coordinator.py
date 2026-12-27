"""Rekenen, sturen, meten en controleren.

- Rekenen: elke minuut, bij elk nieuw kwartier en na een wijziging van een
  bron of instelling. De berekening draait in de executor.
- Sturen: na elke berekening, en direct bij een wijziging van Strategie
  actief, Externe opdrachten, het laadpercentage of de SOC-limiet. Alleen via
  accupilot.geef_opdracht en accupilot.stop_opdracht.
  De eerste minuut na middernacht wacht de keuze tot alle bronnen om zijn.
- Meten: elk kwartier om :00, :15, :30 en :45.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
import voluptuous as vol

from . import const as c
from .bronnen import (
    Accupilot,
    controleer_meter,
    controleer_nordpool,
    meterstand,
    nordpool,
    solcast,
    zon_op_onder,
)
from .kern.meten import meten
from .kern.planner import Vermogens, is_vol_geweest
from .kern.prijzen import Prijzen
from .kern.sturing import Actie, Stand, Sturing
from .kern.werkelijk import tel_op
from .opslag import Gegevens, Opslag
from .reken import Momentopname, Resultaat, reken

_LOGGER = logging.getLogger(__name__)

ELKE = timedelta(seconds=60)
GRENZEN = (
    c.AP_LADEN_STARTEN,
    c.AP_LADEN_STOPPEN,
    c.AP_OPLAADMARGE,
    c.AP_ONTLADEN_STARTEN,
    c.AP_ONTLADEN_STOPPEN,
    c.AP_ONTLAADMARGE,
)
# Van de lopende opdracht terug naar de modus waarmee de planner rekent.
NAAR_PLANNER = {
    "Nul op de meter": "Nul op de meter",
    "Alleen laden": "Alleen slim opladen",
    "Alleen ontladen": "Alleen slim ontladen",
    "Snel laden": "Snel opladen",
    "Snel ontladen": "Snel ontladen",
}
# De planletter per modus van de planner, voor de kwartieren die voorbij zijn.
LETTER = {
    "Nul op de meter": "N",
    "Alleen slim opladen": "H",
    "Alleen slim ontladen": "O",
    "Snel opladen": "C",
    "Snel ontladen": "X",
}

type AccustrategieEntry = ConfigEntry[Coordinator]


class Coordinator(DataUpdateCoordinator[Resultaat]):
    """Alles wat de Accustrategie doet."""

    config_entry: AccustrategieEntry

    def __init__(
        self, hass: HomeAssistant, entry: AccustrategieEntry, opslag: Opslag
    ) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=c.NAAM, update_interval=ELKE
        )
        self.opslag = opslag
        self.conf: dict[str, Any] = {**entry.data, **entry.options}
        self.accupilot = Accupilot(hass)
        self.sturing = Sturing()
        self._vorige_modus: str | None = None
        self._vorige_reeks: str | None = None
        self._plan_bijgewerkt: float | None = None
        # Het nieuwste resultaat. `data` loopt achter tot de berekening en het
        # versturen klaar zijn; daarmee sturen zou de vorige opdracht herhalen.
        self._res: Resultaat | None = None
        self._slot = asyncio.Lock()
        self._prijslijsten: list[Prijzen] = []
        self.fouten: list[str] = []  # zonder dit geen plan of verkeerde cijfers
        self.waarschuwingen: list[str] = []
        self.in_orde: list[str] = []
        self.laatst_verzonden: datetime | None = None
        self.laatste_fout: str | None = None

    @property
    def gegevens(self) -> Gegevens:
        return self.opslag.gegevens

    def bron(self, sleutel: str) -> str | None:
        return self.conf.get(sleutel) or None

    @property
    def apparaat_naam(self) -> str:
        return self.conf.get(c.CONF_APPARAAT_NAAM) or "Apparaat"

    # ── Starten ────────────────────────────────────────────────────────────

    @callback
    def async_luisteren(self) -> None:
        """Zet de tijden en de luisteraars op; ze stoppen met de config entry."""
        entry = self.config_entry
        entry.async_on_unload(
            async_track_time_change(
                self.hass, self._async_kwartier, minute=[0, 15, 30, 45], second=0
            )
        )
        entry.async_on_unload(
            async_track_time_change(
                self.hass, self._async_na_dagwissel, hour=0, minute=1, second=0
            )
        )
        bronnen = [
            e
            for k in (c.CONF_NORDPOOL, c.CONF_ZON_VANDAAG, c.CONF_ZON_MORGEN)
            if (e := self.bron(k))
        ]
        # Een ander maximum werkt meteen door, ook in de lopende opdracht.
        bronnen += [
            e
            for k in (
                c.AP_MAX_LAAD,
                c.AP_MAX_ONTLAAD,
                c.AP_OMVORMER_LAAD,
                c.AP_OMVORMER_ONTLAAD,
                c.AP_SNEL_LAAD,
                c.AP_SNEL_ONTLAAD,
            )
            if (e := self.accupilot.entiteit(k))
        ]
        entry.async_on_unload(
            async_track_state_change_event(self.hass, bronnen, self._bron_gewijzigd)
        )
        direct = [
            e
            for k in (
                c.AP_EXTERNE_OPDRACHTEN,
                c.AP_SOC,
                c.AP_SOC_LIMIET,
                c.AP_MODUS,
                c.AP_OPDRACHT,
                c.AP_STURING,
            )
            if (e := self.accupilot.entiteit(k))
        ]
        if direct:
            entry.async_on_unload(
                async_track_state_change_event(
                    self.hass, direct, self._accupilot_gewijzigd
                )
            )

    @callback
    def _bron_gewijzigd(self, event: Event) -> None:
        self.hass.async_create_task(self.async_request_refresh())

    @callback
    def _accupilot_gewijzigd(self, event: Event) -> None:
        """Tussen twee berekeningen in: alleen de sturing opnieuw bekijken."""
        if self._res is None or self._res.letter is None:
            # Accupilot is er net (herstart): meteen opnieuw rekenen.
            self.hass.async_create_task(self.async_request_refresh())
            return
        self.hass.async_create_task(self._async_stuur_en_meld())

    async def _async_stuur_en_meld(self) -> None:
        await self._async_stuur()
        self.async_update_listeners()

    # ── Rekenen ────────────────────────────────────────────────────────────

    async def _async_update_data(self) -> Resultaat:
        try:
            res = await self.hass.async_add_executor_job(reken, self._momentopname())
        except Exception as fout:
            # Blijf de sturing aanroepen: die stopt zelf als het plan te oud is.
            _LOGGER.exception("Berekening mislukt")
            await self._async_stuur()
            raise UpdateFailed(f"Berekening mislukt: {fout}") from fout
        self._res = res
        if res.prijzen is not None:
            self._bewaar_prijzen(res.prijzen)
        if res.uitkomst.plan is not None:
            self._plan_bijgewerkt = res.nu
            self._vorige_modus = res.uitkomst.gewenste_modus
        self._vorige_reeks = res.uitkomst.reeks
        self._controleer(res)
        await self._async_stuur()
        self._onthoud_keuze(res)
        return res

    def _onthoud_keuze(self, res: Resultaat) -> None:
        """Bewaar per kwartier de modus die bij het begin gekozen is.

        Dat is het besluit van de sturing (een volle accu geeft Alleen laden),
        of de keuze van het plan als er niets gestuurd wordt.
        """
        ts, p = res.kwartier, res.prijzen
        if self._dagwissel():
            return
        if res.letter is None or ts is None or p is None:
            return
        g = self.gegevens
        if ts in g.gekozen:
            return
        letter = res.letter
        if self.sturing.lopend is not None:
            letter = LETTER.get(self._modus_nu() or "", letter)
        g.gekozen = {t: ch for t, ch in g.gekozen.items() if t >= p.start}
        g.gekozen[ts] = letter
        self.opslag.bewaren()

    def _bewaar_prijzen(self, p: Prijzen) -> None:
        """De lijst van nu en die van de vorige dag, voor de meting van 00:00."""
        if self._prijslijsten and self._prijslijsten[-1].start == p.start:
            self._prijslijsten[-1] = p
        else:
            self._prijslijsten = [*self._prijslijsten[-1:], p]

    def prijs_op(self, ts: float) -> tuple[float, float] | None:
        """Import- en exportprijs van het kwartier waar `ts` in valt."""
        for p in reversed(self._prijslijsten):
            ix = int((ts - p.start) // p.interval_s)
            if 0 <= ix < len(p.importprijs) and 0 <= ix < len(p.exportprijs):
                return p.importprijs[ix], p.exportprijs[ix]
        return None

    def _onthoud_vol(self) -> None:
        """Bijhouden of de batterij vol is geweest; blijft na een herstart."""
        g, ap = self.gegevens, self.accupilot
        soc, max_soc = ap.getal(c.AP_SOC), ap.getal(c.AP_MAX_SOC)
        if soc is None or max_soc is None:
            return
        vol = is_vol_geweest(g.vol_geweest, soc, max_soc)
        if vol != g.vol_geweest:
            g.vol_geweest = vol
            self.opslag.bewaren()

    def _momentopname(self) -> Momentopname:
        self._onthoud_vol()
        g = self.gegevens
        ap = self.accupilot
        zon_op, zon_onder = zon_op_onder(self.hass)
        zonbronnen = [
            solcast(self.hass, e)
            for k in (c.CONF_ZON_VANDAAG, c.CONF_ZON_MORGEN)
            if (e := self.bron(k))
        ]
        return Momentopname(
            nu=time.time(),
            tz=dt_util.get_default_time_zone(),
            inst=dict(g.instellingen),
            zonbonus=g.schakelaars["zonbonus"],
            uurprijzen=g.schakelaars["uurprijzen"],
            nordpool=nordpool(self.hass, self.conf[c.CONF_NORDPOOL]),
            zon_op=zon_op,
            zon_onder=zon_onder,
            zonbronnen=zonbronnen,
            # Nog niets geleerd: het plan rekent met 0 W en toont al wat
            profiel=g.profiel or [0.0] * 24,
            apparaat_module=self.bron(c.CONF_APPARAAT_ENERGIE) is not None,
            apparaat_profiel=g.apparaat_profiel,
            apparaat_vandaag=g.schakelaars["apparaat_vandaag"],
            apparaat_morgen=g.schakelaars["apparaat_morgen"],
            soc=ap.getal(c.AP_SOC),
            capaciteit=ap.getal(c.AP_CAPACITEIT),
            min_soc=ap.getal(c.AP_MIN_SOC),
            max_soc=ap.getal(c.AP_MAX_SOC),
            max_laad=ap.getal(c.AP_MAX_LAAD),
            max_ontlaad=ap.getal(c.AP_MAX_ONTLAAD),
            snel_laad=ap.getal(c.AP_SNEL_LAAD),
            snel_ontlaad=ap.getal(c.AP_SNEL_ONTLAAD),
            grenzen=tuple(ap.getal(k) for k in GRENZEN),
            vermogen_nu=ap.getal(c.AP_VERMOGEN),
            vorige_modus=self._modus_nu(),
            vorige_reeks=self._vorige_reeks,
            vol_geweest=g.vol_geweest,
            omvormer_laad=ap.getal(c.AP_OMVORMER_LAAD),
            omvormer_ontlaad=ap.getal(c.AP_OMVORMER_ONTLAAD),
        )

    def _modus_nu(self) -> str | None:
        """Wat de batterij nu doet: de lopende opdracht, anders het vorige plan."""
        o = self.sturing.lopend
        if o is None:
            return self._vorige_modus
        return NAAR_PLANNER.get(o.modus)

    # ── Sturen ─────────────────────────────────────────────────────────────

    def _stand(self, res: Resultaat) -> Stand:
        ap = self.accupilot
        soc, mn, mx = ap.getal(c.AP_SOC), ap.getal(c.AP_MIN_SOC), ap.getal(c.AP_MAX_SOC)
        sl, so = ap.getal(c.AP_SNEL_LAAD), ap.getal(c.AP_SNEL_ONTLAAD)
        compleet = None not in (soc, mn, mx, sl, so) and res.vm is not None
        return Stand(
            nu=time.time(),
            actief=self.gegevens.schakelaars["actief"],
            externe_opdrachten=ap.aan(c.AP_EXTERNE_OPDRACHTEN) is True,
            # Ontbreekt er iets van Accupilot, dan is er geen bruikbaar plan.
            letter=res.letter if compleet else None,
            reeks=res.uitkomst.reeks,
            kwartier=res.kwartier,
            plan_bijgewerkt=self._plan_bijgewerkt,
            soc=soc or 0,
            min_soc=mn or 0,
            max_soc=mx or 0,
            vm=res.vm or Vermogens(0, 0, None),
            snel_laadvermogen=sl or 0,
            snel_ontlaadvermogen=so or 0,
            soc_limiet=ap.soc_limiet(c.AP_SOC_LIMIET),
            dagwissel=self._dagwissel(),
        )

    @staticmethod
    def _dagwissel() -> bool:
        """De eerste minuut na middernacht: de bronnen schuiven nog een dag op."""
        lokaal = dt_util.now()
        return lokaal.hour == 0 and lokaal.minute == 0

    async def _async_na_dagwissel(self, _nu: datetime) -> None:
        """Alle bronnen zijn om: opnieuw rekenen en de modus kiezen."""
        await self.async_refresh()

    async def _async_stuur(self) -> None:
        async with self._slot:  # opdrachten in volgorde versturen
            if self._res is None:
                return
            actie = self.sturing.stap(self._stand(self._res))
            if actie is not None:
                await self._voer_uit(actie)

    async def _voer_uit(self, actie: Actie) -> None:
        if actie.soort == "stop":
            dienst, data = "stop_opdracht", {}
        else:
            o = actie.opdracht
            dienst = "geef_opdracht"
            data = {
                "modus": o.modus,
                "duur": actie.duur_min,
                "reden": f"Accustrategie: {o.reden}",
            }
            if o.vermogen is not None:
                data["vermogen"] = o.vermogen
        try:
            await self.hass.services.async_call(
                c.ACCUPILOT, dienst, data, blocking=True
            )
        except (HomeAssistantError, vol.Invalid) as fout:
            # Een gemiste stop is niet erg: de opdracht loopt binnen 12 minuten af.
            self.sturing.mislukt()
            self.laatste_fout = f"accupilot.{dienst} mislukt: {fout}"
            _LOGGER.warning(self.laatste_fout)
            return
        self.laatste_fout = None
        self.laatst_verzonden = dt_util.utcnow()

    @property
    def status(self) -> str:
        """Stuurt het plan, of wordt het genegeerd?"""
        ap = self.accupilot
        if not self.gegevens.schakelaars["actief"]:
            return "Uit"
        extern = ap.aan(c.AP_EXTERNE_OPDRACHTEN)
        if extern is None:
            return "Accupilot niet gevonden"
        if not extern:
            return "Genegeerd"
        if self.data is None or self.data.letter is None or self.sturing.lopend is None:
            return "Geen plan"
        if ap.aan(c.AP_STURING) is False:
            return "Leest alleen mee"
        return "Stuurt"

    @property
    def huidige_modus(self) -> str | None:
        """Wat Accupilot nu volgt: een opdracht, anders de eigen modus."""
        o = self.accupilot.tekst(c.AP_OPDRACHT)
        return o if o not in (None, "Geen") else self.accupilot.tekst(c.AP_MODUS)

    # ── Meten en bijleren ──────────────────────────────────────────────────

    async def _async_kwartier(self, _nu: datetime) -> None:
        self.meet(time.time())
        lokaal = dt_util.now()
        if lokaal.hour == 0 and lokaal.minute == 0:
            # Dagwissel: vandaag neemt de stand van morgen over; morgen blijft
            # staan. Na de meting, want die hoort nog bij gisteren.
            s = self.gegevens.schakelaars
            s["apparaat_vandaag"] = s["apparaat_morgen"]
            self.opslag.bewaren()
        await self.async_refresh()

    @callback
    def meet(self, nu: float) -> None:
        """Eén kwartiermeting: verschillen, profiel, apparaat en kosten."""
        g = self.gegevens
        zon = self.bron(c.CONF_ZON_OPBRENGST)
        module = self.bron(c.CONF_APPARAAT_ENERGIE)
        ap = self.accupilot
        uit = meten(
            nu,
            [
                0.0 if zon is None else meterstand(self.hass, zon),
                ap.meterstand(c.AP_ENERGIE_EXPORT),
                ap.meterstand(c.AP_ENERGIE_IMPORT),
                meterstand(self.hass, self.bron(c.CONF_P1_AFNAME)),
                meterstand(self.hass, self.bron(c.CONF_P1_TERUGLEVERING)),
            ],
            g.meting,
            g.profiel,
            g.instellingen["leertempo"],
            dt_util.get_default_time_zone(),
            apparaat_module=module is not None,
            apparaat_stand=meterstand(self.hass, module),
            apparaat_vorige=g.apparaat_meting,
            apparaat_profiel=g.apparaat_profiel,
            apparaat_vandaag=g.schakelaars["apparaat_vandaag"],
            geleerd=g.geleerd,
            apparaat_geleerd=g.apparaat_geleerd,
        )
        for m in uit.meldingen:
            _LOGGER.warning(m)
        if not uit.opgeslagen:
            return
        g.meting = uit.meting
        if uit.apparaat_meting is not None:
            g.apparaat_meting = uit.apparaat_meting
        if uit.profiel is not None:
            g.profiel = uit.profiel
        if uit.apparaat_profiel is not None:
            g.apparaat_profiel = uit.apparaat_profiel
        if uit.geleerd is not None:
            g.geleerd = uit.geleerd
        if uit.apparaat_geleerd is not None:
            g.apparaat_geleerd = uit.apparaat_geleerd
        g.werkelijk = tel_op(
            g.werkelijk, uit.meting, self.prijs_op, nu, dt_util.get_default_time_zone()
        )
        self.opslag.bewaren()

    # ── Controle ───────────────────────────────────────────────────────────

    def _controleer(self, res: Resultaat) -> None:
        """Vul de lijsten voor het blok Controle op het dashboard."""
        fout: list[str] = []
        let: list[str] = []
        goed: list[str] = []
        g, ap = self.gegevens, self.accupilot
        inst, knop = g.instellingen, g.schakelaars
        module = self.bron(c.CONF_APPARAAT_ENERGIE)

        # Bronnen
        fout += controleer_nordpool(self.hass.states.get(self.conf[c.CONF_NORDPOOL]))
        for k in (
            c.CONF_P1_AFNAME,
            c.CONF_P1_TERUGLEVERING,
            c.CONF_ZON_OPBRENGST,
            c.CONF_APPARAAT_ENERGIE,
        ):
            if e := self.bron(k):
                if f := controleer_meter(self.hass, e):
                    fout.append(f)
                elif meterstand(self.hass, e) is None:
                    fout.append(f"{e} is niet beschikbaar")
        for k in (c.CONF_ZON_VANDAAG, c.CONF_ZON_MORGEN):
            if (e := self.bron(k)) and solcast(self.hass, e) is None:
                fout.append(f"{e} heeft geen bruikbare zonvoorspelling")
        if knop["zonbonus"] and None in zon_op_onder(self.hass):
            fout.append("De zonbonus staat aan, maar de integratie Zon ontbreekt")

        # Instellingen
        nodig = [
            i.naam
            for i in c.INSTELLINGEN
            if inst[i.key] is None
            and (i.key != "zonbonus_percentage" or knop["zonbonus"])
        ]
        if nodig:
            fout.append(f"Nog niet ingesteld: {', '.join(nodig)}")
        for i in c.INSTELLINGEN:
            if i.key in ("btw", "energiebelasting", "opslag") and inst[i.key] == 0:
                let.append(f"{i.naam} staat op 0: klopt dat?")
            if (
                i.key.startswith(("rendement", "laadvermogen", "ontlaad", "vermogen"))
                and inst[i.key] == i.laag
            ):
                let.append(
                    f"{i.naam} staat op het minimum ({i.laag:g} {i.eenheid}): "
                    "klopt dat?"
                )
        if inst["leertempo"] == 0:
            let.append("Leertempo staat op 0: het verbruiksprofiel leert niet bij")

        # Accupilot
        if ap.entiteit(c.AP_SOC) is None:
            fout.append("Accupilot is niet gevonden")
        elif res.bat is None or (res.vm is None and not nodig):
            fout.append("Accupilot geeft niet alle waarden door")
        eigen = ap.tekst(c.AP_MODUS)
        if eigen is not None and eigen != c.EIGEN_MODUS_GEWENST:
            let.append(
                f"De eigen modus van Accupilot staat op {eigen}. Valt het plan weg, "
                "of na een herstart, dan geldt die modus. Aangeraden: "
                f"{c.EIGEN_MODUS_GEWENST}"
            )

        # Profielen en het aparte apparaat
        if (uren := sum(1 for n in g.geleerd if n)) < 24:
            let.append(
                f"Verbruik wordt nog geleerd ({uren} van 24 uur); tot dan is het "
                "plan een schatting"
            )
        if module:
            mee = {True: "mee", False: "niet mee"}
            goed.append(
                f"Apart apparaat ({self.apparaat_naam}): "
                f"vandaag {mee[knop['apparaat_vandaag']]}, "
                f"morgen {mee[knop['apparaat_morgen']]}"
                + ("" if g.apparaat_profiel else " (profiel nog leeg)")
            )
        elif g.apparaat_profiel or knop["apparaat_vandaag"] or knop["apparaat_morgen"]:
            let.append(
                "Er is geen meter voor het aparte apparaat gekozen: het "
                "apparaatprofiel en de knoppen vandaag en morgen tellen niet mee. "
                "Kies de meter bij de bronnen"
            )
        for s in c.SCHAKELAARS:
            if s.v05 is None or not s.key.startswith("apparaat"):
                continue
            oud = self.hass.states.get(f"input_boolean.{s.v05}")
            if (
                oud is not None
                and oud.state in ("on", "off")
                and (oud.state == "on") != knop[s.key]
            ):
                let.append(
                    f"input_boolean.{s.v05} (v0.5) staat anders dan "
                    f"'{s.naam}'. Stuurt een automatisering, bijvoorbeeld het "
                    "verwarmingsproject, nog de oude knop?"
                )
        goed.append(
            "Prijzen per uur (gemiddelde van 4 kwartieren)"
            if knop["uurprijzen"]
            else "Prijzen per kwartier"
        )
        self.fouten, self.waarschuwingen, self.in_orde = fout, let, goed
