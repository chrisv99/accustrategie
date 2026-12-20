"""Import- en terugleverprijs per interval (sensor.strategie_prijzen in v0.5).

import  = (kale prijs + opslag + energiebelasting) x (1 + btw)
export  = kale prijs + exportvergoeding, x (1 + zonbonus) als de zonbonus aan
          staat, het interval tussen zonsopkomst en zonsondergang begint en de
          som positief is
Met uurprijzen is de kale prijs het gemiddelde van de intervallen van het
klokuur.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta, tzinfo
import statistics

from .hulp import lokaal, rond, uur_min


@dataclass(frozen=True)
class Interval:
    """Eén prijs van Nordpool: begin en eind als tijdstempel, kale prijs."""

    start: float
    eind: float
    waarde: float


@dataclass(frozen=True)
class Prijsinstellingen:
    """Instellingen voor de prijzen. Btw en zonbonus in procenten."""

    opslag: float
    energiebelasting: float
    btw: float
    exportvergoeding: float
    zonbonus: bool
    zonbonus_pct: float
    uurprijzen: bool


@dataclass(frozen=True)
class Prijzen:
    """Prijzen vanaf middernacht van vandaag, zolang bekend."""

    start: int
    interval_s: int
    eind_morgen: int
    morgen_bekend: bool
    importprijs: list[float]
    exportprijs: list[float]
    kwartier_nu: int | None
    import_nu: float
    export_nu: float


def bereken_prijzen(
    vandaag: Sequence[Interval],
    morgen: Sequence[Interval],
    morgen_geldig: bool,
    nu: float,
    inst: Prijsinstellingen | None,
    tz: tzinfo,
    *,
    zon_op: float | None = None,
    zon_onder: float | None = None,
    actuele_prijs: float | None = None,
) -> Prijzen | None:
    """Reken de prijzen uit; None als er iets ontbreekt (niet beschikbaar).

    `zon_op` en `zon_onder` zijn de volgende zonsopkomst en -ondergang, alleen
    nodig met de zonbonus. `actuele_prijs` is de toestand van de
    Nordpool-sensor, voor als het huidige interval niet in de lijst staat.
    """
    if len(vandaag) < 2 or inst is None:
        return None
    if inst.zonbonus and (zon_op is None or zon_onder is None):
        return None
    rm = list(morgen) if morgen_geldig else []
    btw = inst.btw / 100
    zb = inst.zonbonus_pct / 100
    zr = uur_min(zon_op, tz) if inst.zonbonus else ""
    zs = uur_min(zon_onder, tz) if inst.zonbonus else ""
    lijst = list(vandaag) + rm
    uren = [int(x.start // 3600) for x in lijst]
    imp: list[float] = []
    exp: list[float] = []
    ix: int | None = None
    for i, x in enumerate(lijst):
        if inst.uurprijzen:
            kaal = statistics.fmean(
                [lijst[j].waarde for j, h in enumerate(uren) if h == uren[i]]
            )
        else:
            kaal = x.waarde
        imp.append(rond((kaal + inst.opslag + inst.energiebelasting) * (1 + btw), 5))
        exp.append(rond(_export(kaal, inst, zb, zr, zs, uur_min(x.start, tz)), 5))
        if ix is None and x.start <= nu < x.eind:
            ix = i
    if ix is not None:
        en, inu = exp[ix], imp[ix]
    else:
        # Huidig interval niet in de lijst: de actuele Nordpool-waarde.
        if actuele_prijs is None:
            return None
        kb = float(actuele_prijs)
        en = rond(_export(kb, inst, zb, zr, zs, uur_min(nu, tz)), 5)
        inu = rond((kb + inst.opslag + inst.energiebelasting) * (1 + btw), 5)
    eerste = vandaag[0]
    eind = (lokaal(eerste.start, tz) + timedelta(days=2)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return Prijzen(
        start=int(eerste.start),
        interval_s=int(rond(eerste.eind - eerste.start)),
        eind_morgen=int(eind.timestamp()),
        morgen_bekend=morgen_geldig,
        importprijs=imp,
        exportprijs=exp,
        kwartier_nu=ix,
        import_nu=inu,
        export_nu=en,
    )


def _export(
    kaal: float, inst: Prijsinstellingen, zb: float, zr: str, zs: str, tod: str
) -> float:
    k = kaal + inst.exportvergoeding
    if inst.zonbonus and zr <= tod and tod < zs and k > 0:
        return k * (1 + zb)
    return k
