"""Eén volledige berekening: prijzen, invoer, plan, simulatie, gewenste modus.

Draait in de executor. Krijgt een momentopname van alle bronnen en
instellingen mee (Momentopname) en raakt Home Assistant niet aan.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import tzinfo

from .kern.invoer import Invoer, Zonperiode, bereken_invoer
from .kern.planner import (
    Batterij,
    Planinstellingen,
    Planuitkomst,
    Regelgrenzen,
    Vermogens,
    bereken,
)
from .kern.prijzen import Interval, Prijsinstellingen, Prijzen, bereken_prijzen


@dataclass(frozen=True)
class Momentopname:
    nu: float
    tz: tzinfo
    inst: dict[str, float | None]
    zonbonus: bool
    uurprijzen: bool
    nordpool: tuple[list[Interval], list[Interval], bool, float | None] | None
    zon_op: float | None
    zon_onder: float | None
    zonbronnen: list[list[Zonperiode] | None]
    profiel: list[float] | None
    apparaat_module: bool
    apparaat_profiel: list[float] | None
    apparaat_vandaag: bool
    apparaat_morgen: bool
    # Accupilot
    soc: float | None
    capaciteit: float | None
    min_soc: float | None
    max_soc: float | None
    max_laad: float | None
    max_ontlaad: float | None
    snel_laad: float | None
    snel_ontlaad: float | None
    grenzen: tuple[float | None, ...]  # 6 waarden, volgorde van Regelgrenzen
    vermogen_nu: float | None
    vorige_modus: str | None
    vorige_reeks: str | None
    vol_geweest: bool = False
    # Grens van de omvormer zelf; None = niet gemeld, dan telt hij niet mee
    omvormer_laad: float | None = None
    omvormer_ontlaad: float | None = None


@dataclass
class Resultaat:
    nu: float
    prijzen: Prijzen | None
    invoer: Invoer | None
    uitkomst: Planuitkomst
    bat: Batterij | None
    vm: Vermogens | None

    @property
    def letter(self) -> str | None:
        """Planletter van het huidige kwartier, None = geen plan."""
        p, pr = self.uitkomst.plan, self.prijzen
        if p is None or pr is None or pr.kwartier_nu is None:
            return None
        kw = pr.kwartier_nu
        ch = p[kw] if kw < len(p) else None
        return ch if ch in ("N", "H", "O", "C", "X") else None

    @property
    def kwartier(self) -> int | None:
        """Begin van het huidige kwartier als tijdstempel."""
        pr = self.prijzen
        if pr is None or pr.kwartier_nu is None:
            return None
        return pr.start + pr.kwartier_nu * pr.interval_s


RICHTING_W = 30  # onder dit vermogen staat de batterij stil


def _alles(*w: float | None) -> bool:
    return all(x is not None for x in w)


def _laagste(w: float, grens: float | None) -> float:
    return w if grens is None else min(w, grens)


def reken(m: Momentopname) -> Resultaat:
    i = m.inst

    pi: Prijsinstellingen | None = None
    if _alles(i["opslag"], i["energiebelasting"], i["btw"], i["exportvergoeding"]) and (
        not m.zonbonus or i["zonbonus_percentage"] is not None
    ):
        pi = Prijsinstellingen(
            opslag=i["opslag"],
            energiebelasting=i["energiebelasting"],
            btw=i["btw"],
            exportvergoeding=i["exportvergoeding"],
            zonbonus=m.zonbonus,
            zonbonus_pct=i["zonbonus_percentage"] or 0,
            uurprijzen=m.uurprijzen,
        )
    prijzen = None
    if m.nordpool is not None:
        vandaag, morgen, geldig, actueel = m.nordpool
        prijzen = bereken_prijzen(
            vandaag,
            morgen,
            geldig,
            m.nu,
            pi,
            m.tz,
            zon_op=m.zon_op,
            zon_onder=m.zon_onder,
            actuele_prijs=actueel,
        )

    invoer = bereken_invoer(
        prijzen,
        m.profiel,
        m.zonbronnen,
        i["zon_voorzichtigheid"],
        m.nu,
        m.tz,
        apparaat=m.apparaat_profiel if m.apparaat_module else None,
        apparaat_vandaag=m.apparaat_module and m.apparaat_vandaag,
        apparaat_morgen=m.apparaat_module and m.apparaat_morgen,
    )

    bat = None
    if _alles(m.soc, m.capaciteit, m.min_soc, m.max_soc):
        bat = Batterij(m.soc, m.capaciteit, m.min_soc, m.max_soc)

    inst = None
    if _alles(
        i["rendement_laden"],
        i["rendement_ontladen"],
        i["winstmarge"],
        i["slijtage"],
        i["eigen_verbruik"],
        i["planblok"],
    ):
        inst = Planinstellingen(
            i["rendement_laden"],
            i["rendement_ontladen"],
            i["winstmarge"],
            i["slijtage"],
            i["eigen_verbruik"],
            i["planblok"],
        )

    vm = None
    if _alles(
        i["laadvermogen_los"],
        i["ontlaadvermogen_los"],
        i["laadvermogen_reeks"],
        i["ontlaadvermogen_reeks"],
        m.snel_laad,
        m.snel_ontlaad,
        m.max_laad,
        m.max_ontlaad,
    ):
        # Het maximum van de batterij geldt overal, ook voor een los kwartier.
        max_laad = _laagste(m.max_laad, m.omvormer_laad)
        max_ontlaad = _laagste(m.max_ontlaad, m.omvormer_ontlaad)
        vm = Vermogens(
            laad=min(i["laadvermogen_los"], m.snel_laad, max_laad),
            ontlaad=min(i["ontlaadvermogen_los"], m.snel_ontlaad, max_ontlaad),
            reeks=min(i["laadvermogen_reeks"], max_laad),
            reeks_ontlaad=min(i["ontlaadvermogen_reeks"], max_ontlaad),
            nom_laad=max_laad,
            nom_ontlaad=max_ontlaad,
        )

    g = None
    if _alles(*m.grenzen, m.vermogen_nu):
        w = m.vermogen_nu
        richting = 1 if w > RICHTING_W else -1 if w < -RICHTING_W else 0
        g = Regelgrenzen(*m.grenzen, richting_nu=richting)

    # Zonder de grenzen van Accupilot geen plan (geen stille terugval).
    uitkomst = bereken(
        prijzen,
        invoer,
        bat,
        inst,
        vm if g is not None else None,
        m.nu,
        m.vorige_modus,
        m.vorige_reeks,
        g,
        m.vol_geweest,
    )
    return Resultaat(m.nu, prijzen, invoer, uitkomst, bat, vm)
