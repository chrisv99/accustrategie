"""Eigen opslag (helpers.storage.Store) in plaats van input_text en
input_number: instellingen, profielen, de laatste meting en de werkelijke
kosten. Blijft bewaard over een herstart."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, INSTELLINGEN, OUD_VERMOGEN_REEKS, SCHAKELAARS
from .kern.meten import EERSTE_DAG, Apparaatmeting, Kwartiermeting
from .kern.werkelijk import Dag, Werkelijk

VERSIE = 1
BEWAAR_NA_S = 2


@dataclass
class Gegevens:
    """Alles wat de strategie onthoudt."""

    # None = nog niet ingesteld (dan is wat ervan afhangt niet beschikbaar)
    instellingen: dict[str, float | None] = field(
        default_factory=lambda: {i.key: i.begin for i in INSTELLINGEN}
    )
    schakelaars: dict[str, bool] = field(
        default_factory=lambda: {s.key: False for s in SCHAKELAARS}
    )
    profiel: list[float] | None = None  # 24 waarden in W, None = leeg
    apparaat_profiel: list[float] | None = None
    # Gemeten kwartieren per uur (0 tot 4), zie kern/meten.py
    geleerd: list[int] = field(default_factory=lambda: [0] * 24)
    apparaat_geleerd: list[int] = field(default_factory=lambda: [0] * 24)
    meting: Kwartiermeting | None = None
    apparaat_meting: Apparaatmeting | None = None
    werkelijk: Werkelijk = field(default_factory=Werkelijk)
    # Vol geweest en nog niet onder de herlaadgrens (kern/planner.py)
    vol_geweest: bool = False
    # Begin van het kwartier -> gekozen planletter, alleen van vandaag
    gekozen: dict[int, str] = field(default_factory=dict)

    def zet_profiel(self, veld: str, waarden: list[float] | None) -> None:
        """Zelf ingevuld of overgenomen geldt als geleerd; leeg = opnieuw."""
        setattr(self, veld, waarden)
        geleerd = [EERSTE_DAG if waarden else 0] * 24
        setattr(self, veld.replace("profiel", "geleerd"), geleerd)


def _dag(d: Dag | None) -> dict[str, Any] | None:
    return None if d is None else {"datum": d.datum, "tellers": d.tellers}


def _naar_dag(d: Any) -> Dag | None:
    if not isinstance(d, dict):
        return None
    return Dag(str(d["datum"]), [float(x) for x in d["tellers"]])


def naar_dict(g: Gegevens) -> dict[str, Any]:
    m = g.meting
    am = g.apparaat_meting
    return {
        "instellingen": g.instellingen,
        "schakelaars": g.schakelaars,
        "profiel": g.profiel,
        "apparaat_profiel": g.apparaat_profiel,
        "geleerd": g.geleerd,
        "apparaat_geleerd": g.apparaat_geleerd,
        "meting": None
        if m is None
        else {
            "ts": m.ts,
            "standen": m.standen,
            "verschillen": m.verschillen,
            "zon": m.zon,
            "huis": m.huis,
        },
        "apparaat_meting": None if am is None else {"ts": am.ts, "stand": am.stand},
        "werkelijk": {
            "vandaag": _dag(g.werkelijk.vandaag),
            "dagen": [_dag(d) for d in g.werkelijk.dagen],
        },
        "vol_geweest": g.vol_geweest,
        "gekozen": {str(ts): ch for ts, ch in g.gekozen.items()},
    }


def uit_dict(data: dict[str, Any] | None) -> Gegevens:
    g = Gegevens()
    if not data:
        return g
    instellingen = dict(data.get("instellingen") or {})
    if OUD_VERMOGEN_REEKS in instellingen:
        oud = instellingen.pop(OUD_VERMOGEN_REEKS)
        for k in ("laadvermogen_reeks", "ontlaadvermogen_reeks"):
            instellingen.setdefault(k, oud)
    for k, v in instellingen.items():
        if k in g.instellingen:
            g.instellingen[k] = None if v is None else float(v)
    for k, v in (data.get("schakelaars") or {}).items():
        if k in g.schakelaars:
            g.schakelaars[k] = bool(v)
    for veld in ("profiel", "apparaat_profiel"):
        g.zet_profiel(veld, data.get(veld))
        teller = veld.replace("profiel", "geleerd")
        # Ouder dan 0.3: een bestaand profiel is al geleerd
        if teller in data:
            setattr(g, teller, [int(x) for x in data[teller]])
    if m := data.get("meting"):
        g.meting = Kwartiermeting(
            int(m["ts"]), m["standen"], m["verschillen"], m["zon"], m["huis"]
        )
    if am := data.get("apparaat_meting"):
        g.apparaat_meting = Apparaatmeting(int(am["ts"]), am["stand"])
    w = data.get("werkelijk") or {}
    dagen = [_naar_dag(d) for d in (w.get("dagen") or [])][:4]
    dagen += [None] * (4 - len(dagen))
    g.werkelijk = Werkelijk(_naar_dag(w.get("vandaag")), dagen)
    g.vol_geweest = bool(data.get("vol_geweest"))
    g.gekozen = {int(ts): ch for ts, ch in (data.get("gekozen") or {}).items()}
    return g


class Opslag:
    """Lezen en (vertraagd) bewaren."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, VERSIE, f"{DOMAIN}.{entry_id}", private=True
        )
        self.gegevens = Gegevens()

    async def laden(self) -> Gegevens:
        self.gegevens = uit_dict(await self._store.async_load())
        return self.gegevens

    def bewaren(self) -> None:
        self._store.async_delay_save(lambda: naar_dict(self.gegevens), BEWAAR_NA_S)

    async def nu_bewaren(self) -> None:
        await self._store.async_save(naar_dict(self.gegevens))

    async def verwijderen(self) -> None:
        await self._store.async_remove()
