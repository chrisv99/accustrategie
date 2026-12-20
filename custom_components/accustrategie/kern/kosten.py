"""Verwachte kosten van een simulatie: netafname min teruglevering.

Per interval vanaf nu (het lopende naar rato van de resterende tijd):
  afname       = verbruik dat zon en batterij niet dekken + laden van het net
  teruglevering = zon die niet in de batterij gaat + ontladen naar het net
De energie die aan het eind in de batterij zit, is later nog iets waard; die
restwaarde telt mee tegen de gemiddelde importprijs maal het ontlaadrendement,
zodat plannen met een andere eindstand eerlijk te vergelijken zijn. Slijtage
telt mee per kWh die de batterij levert, zoals de planner er ook mee rekent.
"""

from __future__ import annotations

from dataclasses import dataclass

from .invoer import Invoer
from .planner import Batterij, Simulatie
from .prijzen import Prijzen


@dataclass(frozen=True)
class Kosten:
    """Verwachte kosten in euro over de rest van de planning."""

    afname_kwh: float
    teruglevering_kwh: float
    kosten: float  # afname x importprijs - teruglevering x exportprijs
    slijtage: float  # slijtagekosten van het ontladen
    restwaarde: float  # waarde van de energie die aan het eind over is
    netto: float  # kosten + slijtage - restwaarde


def verwachte_kosten(
    prijzen: Prijzen,
    invoer: Invoer,
    sim: Simulatie,
    bat: Batterij,
    rest: float,
    rend_ontladen: float,
    slijtage: float = 0,
) -> Kosten:
    kw = prijzen.kwartier_nu or 0
    n = len(prijzen.importprijs)
    af = tl = eur = geleverd = 0.0
    for t in range(kw, n):
        f = rest if t == kw else 1
        L, pv = invoer.verbruik[t] * f, invoer.zon[t] * f
        dr = min(L, pv)
        imp = (L - dr) - sim.ontladen_huis[t] + sim.laden_net[t]
        exp = (pv - dr) - sim.laden_zon[t] + sim.ontladen_net[t]
        geleverd += sim.ontladen_huis[t] + sim.ontladen_net[t]
        af += imp
        tl += exp
        eur += imp * prijzen.importprijs[t] - exp * prijzen.exportprijs[t]
    socs = [s for s in sim.soc if s is not None]
    eind = (socs[-1] if socs else bat.soc) - bat.min_soc
    gem = sum(prijzen.importprijs[kw:]) / max(n - kw, 1)
    eta_o = rend_ontladen / 100
    waarde = max(gem * eta_o - slijtage * eta_o, 0)
    rw = max(eind, 0) / 100 * bat.capaciteit * waarde
    sl = geleverd * slijtage
    return Kosten(af, tl, eur, sl, rw, eur + sl - rw)
