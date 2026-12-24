"""Instellingen, profielen en werkelijke kosten overnemen uit v0.5.

Leest de input_number, input_boolean en input_text van v0.5 zoals ze nu
staan. Wat ontbreekt of niet leesbaar is, blijft hier zoals het was. Strategie
actief wordt niet overgenomen. In v0.5 verandert niets.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from . import const as c
from .kern.hulp import is_getal
from .kern.meten import Apparaatmeting, Kwartiermeting
from .kern.werkelijk import AANTAL, Dag
from .opslag import Gegevens


def _tekst(hass: HomeAssistant, eid: str) -> str | None:
    st = hass.states.get(eid)
    if st is None or st.state in ("unknown", "unavailable", ""):
        return None
    return st.state


def _getallen(t: str, aantal: int) -> list[float] | None:
    delen = t.split(",")
    if len(delen) != aantal or not all(is_getal(x) for x in delen):
        return None
    return [float(x) for x in delen]


def _meting(t: str) -> Kwartiermeting | None:
    p = t.split(";")
    if len(p) != 5 or not all(is_getal(p[i]) for i in (0, 3, 4)):
        return None
    standen = _getallen(p[1], 5)
    if standen is None:
        return None
    return Kwartiermeting(
        int(float(p[0])), standen, _getallen(p[2], 5), float(p[3]), float(p[4])
    )


def _dag(t: str, plek: int) -> Dag | None:
    """`plek` = positie van de tellers: 2 bij vandaag, 1 bij dag 1-4."""
    p = t.split(";")
    if len(p) != plek + 1:
        return None
    tellers = _getallen(p[plek], AANTAL)
    return None if tellers is None else Dag(p[0], tellers)


def neem_over(hass: HomeAssistant, g: Gegevens) -> list[str]:
    """Zet de waarden van v0.5 in `g`. Geeft terug wat er overgenomen is."""
    uit: list[str] = []
    for i in c.INSTELLINGEN:
        if i.v05 is None:
            continue
        t = _tekst(hass, f"input_number.{i.v05}")
        if t is not None and is_getal(t) and i.laag <= float(t) <= i.hoog:
            g.instellingen[i.key] = float(t)
            uit.append(f"{i.naam}: {float(t):g} {i.eenheid}")
    for s in c.SCHAKELAARS:
        if s.v05 is None:
            continue
        t = _tekst(hass, f"input_boolean.{s.v05}")
        if t in ("on", "off"):
            g.schakelaars[s.key] = t == "on"
            uit.append(f"{s.naam}: {'aan' if t == 'on' else 'uit'}")
    for eid, veld, naam in (
        (c.V05_PROFIEL, "profiel", "Verbruiksprofiel"),
        (c.V05_APPARAAT_PROFIEL, "apparaat_profiel", "Apparaatprofiel"),
    ):
        if (t := _tekst(hass, eid)) and (w := _getallen(t, 24)):
            g.zet_profiel(veld, w)
            uit.append(naam)
    if (t := _tekst(hass, c.V05_KWARTIERMETING)) and (m := _meting(t)):
        g.meting = m
        uit.append("Laatste kwartiermeting")
        am = (_tekst(hass, c.V05_APPARAAT_METING) or "").split(";")
        if len(am) == 2 and all(is_getal(x) for x in am):
            g.apparaat_meting = Apparaatmeting(int(float(am[0])), float(am[1]))
    if (t := _tekst(hass, c.V05_WERKELIJK_VANDAAG)) and (d := _dag(t, 2)):
        g.werkelijk.vandaag = d
        uit.append(f"Werkelijke kosten {d.datum}")
    for n in range(4):
        t = _tekst(hass, c.V05_WERKELIJK_DAG.format(n + 1))
        if t and (d := _dag(t, 1)):
            g.werkelijk.dagen[n] = d
            uit.append(f"Werkelijke kosten {d.datum}")
    return uit
