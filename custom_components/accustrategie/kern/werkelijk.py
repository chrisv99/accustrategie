"""Werkelijke kosten bijhouden (automatisering 'kosten bijhouden' van v0.5).

Bij elke nieuwe kwartiermeting telt hij de energiestromen van dat kwartier op
en waardeert ze tegen de prijs van dat kwartier. 14 tellers:
   0  laden uit het net (kWh)          1  idem, kosten
   2  laden met zon (kWh)              3  idem, gemiste teruglevering
   4  ontladen voor het huis (kWh)     5  idem, vermeden afname
   6  ontladen naar het net (kWh)      7  idem, opbrengst
   8  netto netkosten met batterij     9  netto netkosten zonder batterij
  10  verbruik uit het net (kWh)      11  idem, kosten
  12  directe teruglevering zon (kWh) 13  idem, opbrengst
Laden uit het net is nooit meer dan de afname van dat kwartier.

Verschil met v0.5: valt het kwartier buiten de prijslijst van nu (de meting
van 00:00 hoort bij 23:45 van gisteren), dan gebruikt v0.5 de prijs van nu.
Hier komt de prijs uit de lijst waar het kwartier in stond; is er geen, dan
telt het kwartier niet mee.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import tzinfo

from .hulp import lokaal, rond
from .meten import Kwartiermeting

AANTAL = 14


@dataclass(frozen=True)
class Dag:
    """De tellers van één dag."""

    datum: str
    tellers: list[float]


@dataclass
class Werkelijk:
    """Vandaag en de vier dagen daarvoor (dag 1 = gisteren)."""

    vandaag: Dag | None = None
    dagen: list[Dag | None] = field(default_factory=lambda: [None] * 4)


def _datum(ts: float, tz: tzinfo) -> str:
    return lokaal(ts, tz).strftime("%Y-%m-%d")


def tel_op(
    w: Werkelijk,
    meting: Kwartiermeting | None,
    prijs: Callable[[float], tuple[float, float] | None],
    nu: float,
    tz: tzinfo,
) -> Werkelijk:
    """Verwerk een nieuwe kwartiermeting. `prijs(ts)` geeft (import, export).

    Geeft een nieuwe Werkelijk terug; `w` blijft ongewijzigd.
    """
    vandaag = w.vandaag
    dagen = list(w.dagen)
    # Dagwissel: de eindstand van gisteren bewaren en de rest doorschuiven.
    if vandaag is not None and vandaag.datum != _datum(nu - 450, tz):
        dagen = [vandaag, dagen[0], dagen[1], dagen[2]]

    nd = _datum(nu - 450, tz)
    leeg = [0.0] * AANTAL
    ok = meting is not None and meting.verschillen is not None
    prijzen = prijs(meting.ts - 450) if ok else None
    if not ok or prijzen is None:
        nieuw = (
            vandaag if (vandaag is not None and vandaag.datum == nd) else Dag(nd, leeg)
        )
        return Werkelijk(nieuw, dagen)

    ts = meting.ts - 450
    dag = _datum(ts, tz)
    acc = list(vandaag.tellers) if vandaag is not None else []
    if vandaag is None or vandaag.datum != dag or len(acc) != AANTAL:
        acc = list(leeg)
    p, kx = prijzen
    d = meting.verschillen
    s = meting.zon
    bd, bc, gi, ge = d[1], d[2], d[3], d[4]
    L = meting.huis
    direct = min(s, L)
    sur = s - direct
    sb = min(bc, sur)
    gb = min(bc - sb, gi)
    sb = bc - gb
    xd = max(min(bd, ge - (sur - sb)), 0)
    ud = bd - xd
    hg = max(gi - gb, 0)
    zd = max(ge - xd, 0)
    v = acc
    nv = [
        v[0] + gb,
        v[1] + gb * p,
        v[2] + sb,
        v[3] + sb * kx,
        v[4] + ud,
        v[5] + ud * p,
        v[6] + xd,
        v[7] + xd * kx,
        v[8] + gi * p - ge * kx,
        v[9] + max(L - s, 0) * p - max(s - L, 0) * kx,
        v[10] + hg,
        v[11] + hg * p,
        v[12] + zd,
        v[13] + zd * kx,
    ]
    return Werkelijk(Dag(dag, [rond(x, 4) for x in nv]), dagen)
