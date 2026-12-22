"""Eigen opslag (helpers.storage.Store) in plaats van input_text en
input_number: instellingen, profielen, de laatste meting en de werkelijke
kosten. Blijft bewaard over een herstart."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, INSTELLINGEN, SCHAKELAARS
from .kern.meten import Apparaatmeting, Kwartiermeting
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
    meting: Kwartiermeting | None = None
    apparaat_meting: Apparaatmeting | None = None
    werkelijk: Werkelijk = field(default_factory=Werkelijk)
    # Begin van het kwartier -> gekozen planletter, alleen van vandaag
    gekozen: dict[int, str] = field(default_factory=dict)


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
        "gekozen": {str(ts): ch for ts, ch in g.gekozen.items()},
    }


def uit_dict(data: dict[str, Any] | None) -> Gegevens:
    g = Gegevens()
    if not data:
        return g
    for k, v in (data.get("instellingen") or {}).items():
        if k in g.instellingen:
            g.instellingen[k] = None if v is None else float(v)
    for k, v in (data.get("schakelaars") or {}).items():
        if k in g.schakelaars:
            g.schakelaars[k] = bool(v)
    g.profiel = data.get("profiel")
    g.apparaat_profiel = data.get("apparaat_profiel")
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
