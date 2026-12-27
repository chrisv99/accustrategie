"""Zon en verbruik per interval (sensor.strategie_invoer in v0.5).

Vanaf het eerste interval van de prijzen tot het eind van morgen, ook als de
prijzen van morgen er nog niet zijn.
  zon[i]      = (1 - z) x P50 + z x P10 van Solcast, z = zon-voorzichtigheid;
                een Solcast-periode van 30 minuten gaat gelijk over de
                intervallen erin; een periode die in twee sensoren staat,
                telt één keer
  verbruik[i] = verbruiksprofiel van het uur (W) x intervallengte, plus het
                apparaatprofiel als het apparaat die dag meetelt
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import tzinfo

from .hulp import als_getal, lokaal
from .prijzen import Prijzen


@dataclass(frozen=True)
class Zonperiode:
    """Eén periode van Solcast. None = het veld ontbreekt in de voorspelling."""

    start: float
    p50: object
    p10: object


@dataclass(frozen=True)
class Invoer:
    """Zon en verbruik in kWh per interval."""

    start: int
    interval_s: int
    verbruik: list[float]
    zon: list[float]

    @property
    def aantal(self) -> int:
        return len(self.zon)


def bereken_invoer(
    prijzen: Prijzen | None,
    profiel: Sequence[float] | None,
    zonbronnen: Sequence[Sequence[Zonperiode] | None],
    voorzichtigheid: float | None,
    nu: float,
    tz: tzinfo,
    *,
    apparaat: Sequence[float] | None = None,
    apparaat_vandaag: bool = False,
    apparaat_morgen: bool = False,
) -> Invoer | None:
    """Reken zon en verbruik uit; None als er iets ontbreekt.

    `zonbronnen` bevat per ingevulde Solcast-sensor de voorspelling, of None
    als die sensor geen voorspelling heeft. Geen zonnepanelen = lege lijst.
    `apparaat` is het apparaatprofiel; None = module uit of profiel nog leeg
    (telt als 0).
    """
    if prijzen is None or profiel is None or len(profiel) != 24:
        return None
    if any(b is None for b in zonbronnen) or voorzichtigheid is None:
        return None
    t0, slot_s = prijzen.start, prijzen.interval_s
    n = int(max(len(prijzen.importprijs), (prijzen.eind_morgen - t0) // slot_s))
    ap = list(apparaat) if apparaat is not None else [0] * 24
    vandaag = lokaal(nu, tz).strftime("%Y-%m-%d")
    verbruik = []
    for i in range(n):
        ts = t0 + i * slot_s
        moment = lokaal(ts, tz)
        mee = (
            apparaat_vandaag
            if moment.strftime("%Y-%m-%d") <= vandaag
            else (apparaat_morgen)
        )
        uur = moment.hour
        verbruik.append((profiel[uur] + (ap[uur] if mee else 0)) / 1000 * slot_s / 3600)
    # Ontbreekt P50 of P10 in een periode, dan kan v0.5 de zon niet uitrekenen
    # (de template stopt met een fout); de invoer is dan niet beschikbaar.
    if any(f.p50 is None or f.p10 is None for b in zonbronnen for f in b or []):
        return None
    zw = voorzichtigheid / 100
    cnt = max(1800 // slot_s, 1)
    zon: list[float] = [0] * n
    geteld: set[float] = set()
    for bron in zonbronnen:
        for f in bron or []:
            # Rond middernacht staat dezelfde dag soms even in beide sensoren.
            if f.start in geteld:
                continue
            geteld.add(f.start)
            ix = int((f.start - t0) // slot_s)
            p50 = als_getal(f.p50, 0)
            p10 = als_getal(f.p10, p50)
            pv = (1 - zw) * p50 + zw * p10
            for j in range(cnt):
                if 0 <= ix + j < n:
                    zon[ix + j] = zon[ix + j] + pv * 0.5 / cnt
    return Invoer(start=t0, interval_s=slot_s, verbruik=verbruik, zon=zon)
