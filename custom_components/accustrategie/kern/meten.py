"""Elk kwartier meten en het verbruiksprofiel bijleren (automatisering
'verbruik meten en bijleren' van v0.5).

Meterstanden in kWh, in deze volgorde:
  0 zonne-opbrengst (0 als er geen zonnemeter is)
  1 batterij ontladen (Accupilot energie export)
  2 batterij geladen (Accupilot energie import)
  3 afname van het net (P1)
  4 teruglevering aan het net (P1)

Regels zoals in v0.5:
- ontbreekt een meterstand, dan wordt er niets opgeslagen; de volgende meting
  telt dan het hele tijdvak, tot een uur;
- springt een meterstand van de batterij of de P1-meter meer dan 50 Wh terug of
  meer dan 10 kWh vooruit, dan telt het kwartier niet mee;
- bij de zonnemeter telt een terugsprong of een sprong van meer dan 10 kWh als
  0; de zon volgt dan uit de netbalans;
- bijleren alleen als de vorige meting minder dan 20 minuten oud is;
- een uur dat nog niet geleerd is, neemt de eerste meetdag het gemiddelde van
  zijn kwartieren over; daarna schuift het met het leertempo. Uren van het
  gewone profiel die nog niet gemeten zijn, krijgen het gemiddelde van de
  gemeten uren (anders dan v0.5; alleen met `geleerd`);
- met een apart apparaat leert het gewone profiel het huisverbruik zonder het
  apparaat, en het apparaatprofiel alleen als 'apparaat vandaag' aan staat.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import tzinfo

from .hulp import lokaal, rond

MAX_SPRONG_KWH = 10
TERUGSPRONG_KWH = 0.05
GELDIG_S = 3900  # verschillen tellen als de vorige meting minder dan 65 min oud is
LEREN_S = 1200  # bijleren als de vorige meting minder dan 20 min oud is
MAX_PROFIEL_W = 10000
EERSTE_DAG = 4  # kwartieren per uur; zo veel heeft een geleerd uur er minstens


@dataclass(frozen=True)
class Kwartiermeting:
    """Eén opgeslagen meting (input_text.strategie_kwartiermeting in v0.5)."""

    ts: int
    standen: list[float]
    verschillen: list[float] | None  # None = telt niet mee
    zon: float
    huis: float


@dataclass(frozen=True)
class Apparaatmeting:
    """De meterstand van het aparte apparaat bij een kwartiermeting."""

    ts: int
    stand: float | None


@dataclass
class Meetuitkomst:
    """Wat er na een meting opgeslagen moet worden."""

    opgeslagen: bool  # False = een meterstand ontbrak, niets veranderd
    meting: Kwartiermeting | None = None
    apparaat_meting: Apparaatmeting | None = None
    profiel: list[float] | None = None
    apparaat_profiel: list[float] | None = None
    sprong: bool = False
    geleerd: list[int] | None = None
    apparaat_geleerd: list[int] | None = None
    meldingen: list[str] = field(default_factory=list)


def meten(
    nu: float,
    standen: Sequence[float | None],
    vorige: Kwartiermeting | None,
    profiel: Sequence[float] | None,
    leertempo: float | None,
    tz: tzinfo,
    *,
    apparaat_module: bool = False,
    apparaat_stand: float | None = None,
    apparaat_vorige: Apparaatmeting | None = None,
    apparaat_profiel: Sequence[float] | None = None,
    apparaat_vandaag: bool = False,
    geleerd: Sequence[int] | None = None,
    apparaat_geleerd: Sequence[int] | None = None,
) -> Meetuitkomst:
    """Eén kwartiermeting. `standen[i]` None = ontbreekt of verkeerde eenheid.

    `profiel` en `apparaat_profiel`: None of leeg = nog niet gevuld.
    `geleerd` en `apparaat_geleerd`: gemeten kwartieren per uur (0 tot 4);
    None = leren zoals v0.5.
    """
    ts = int(nu)
    rd = [-1.0 if s is None else float(s) for s in standen]
    prev = list(vorige.standen) if vorige is not None else []
    prev_ts = vorige.ts if vorige is not None else None

    d: list[float] = []
    for i in range(5):
        df = max(rd[i] - (prev[i] if i < len(prev) else rd[i]), 0)
        d.append(rond(0 if (i == 0 and df > MAX_SPRONG_KWH) else df, 6))
    sprong = False
    if len(prev) == 5:
        for i in range(1, 5):
            if rd[i] < prev[i] - TERUGSPRONG_KWH or rd[i] - prev[i] > MAX_SPRONG_KWH:
                sprong = True
    zon = rond(max(d[0], d[4] + d[2] - d[3] - d[1]), 6)
    huis = rond(max(zon + d[3] - d[4] + d[1] - d[2], 0), 6)

    app = apparaat_module
    app_rd = float(apparaat_stand) if (app and apparaat_stand is not None) else -1.0
    app_p = (
        apparaat_vorige
        if app and apparaat_vorige is not None and apparaat_vorige.stand is not None
        else None
    )
    app_d: float | None = None
    if (
        app_rd >= 0
        and app_p is not None
        and app_p.ts == prev_ts
        and app_rd >= app_p.stand - TERUGSPRONG_KWH
        and app_rd - app_p.stand <= MAX_SPRONG_KWH
    ):
        app_d = rond(max(app_rd - app_p.stand, 0), 6)
    huis_basis = rond(max(huis - app_d, 0), 6) if app_d is not None else huis

    if min(rd) < 0:
        return Meetuitkomst(opgeslagen=False)

    geldig = (
        len(prev) == 5
        and not sprong
        and prev_ts is not None
        and (nu - prev_ts) < GELDIG_S
    )
    uit = Meetuitkomst(
        opgeslagen=True,
        meting=Kwartiermeting(
            ts=ts,
            standen=[rond(x, 3) for x in rd],
            verschillen=[rond(x, 6) for x in d] if geldig else None,
            zon=rond(zon, 6),
            huis=rond(huis, 6),
        ),
        sprong=sprong,
    )
    if app:
        uit.apparaat_meting = Apparaatmeting(
            ts, rond(app_rd, 6) if app_rd >= 0 else None
        )
    if sprong:
        uit.meldingen.append(
            "Meterstand teruggesprongen of onwaarschijnlijk grote sprong (oud "
            f"{', '.join(str(x) for x in prev)}, nieuw "
            f"{', '.join(str(x) for x in rd)}): dit kwartier telt niet mee "
            "voor verbruiksprofiel en kosten"
        )

    recent = (
        len(prev) == 5
        and not sprong
        and prev_ts is not None
        and (nu - prev_ts) < LEREN_S
    )
    uur = lokaal(nu - 450, tz).hour

    mag_huis = recent and (not app or app_d is not None)
    mag_app = recent and app and app_d is not None and apparaat_vandaag
    if geleerd is not None:
        if mag_huis and leertempo != 0:
            uit.profiel, uit.geleerd = _leer_vanaf_nul(
                profiel, geleerd, huis_basis, uur, leertempo, vul_aan=True
            )
        if mag_app and leertempo != 0:
            uit.apparaat_profiel, uit.apparaat_geleerd = _leer_vanaf_nul(
                apparaat_profiel,
                apparaat_geleerd or [0] * 24,
                app_d,
                uur,
                leertempo,
                vul_aan=False,
            )
        return uit

    prof = list(profiel) if profiel else []
    if not prof and recent and (not app or app_d is not None):
        prof = [rond(min(huis_basis * 4000, MAX_PROFIEL_W), 1)] * 24
        uit.profiel = prof
    if (
        len(prof) == 24
        and leertempo is not None
        and leertempo > 0
        and recent
        and (not app or app_d is not None)
    ):
        uit.profiel = _leer(prof, huis_basis, uur, leertempo)

    if app and app_d is not None and apparaat_vandaag:
        aprof = list(apparaat_profiel) if apparaat_profiel else []
        if not aprof and recent:
            aprof = [rond(min(app_d * 4000, MAX_PROFIEL_W), 1)] * 24
            uit.apparaat_profiel = aprof
        if len(aprof) == 24 and leertempo is not None and leertempo > 0 and recent:
            uit.apparaat_profiel = _leer(aprof, app_d, uur, leertempo)
    return uit


def _leer_vanaf_nul(
    profiel: Sequence[float] | None,
    geleerd: Sequence[int],
    kwh: float,
    uur: int,
    leertempo: float | None,
    *,
    vul_aan: bool,
) -> tuple[list[float], list[int]]:
    """De eerste meetdag telt de meting zelf, daarna het leertempo."""
    prof = list(profiel) if profiel else [0.0] * 24
    tel = list(geleerd)
    n = tel[uur]
    if n < EERSTE_DAG:
        w = min(kwh * 4000, MAX_PROFIEL_W)
        prof[uur] = rond((prof[uur] * n + w) / (n + 1), 1)
        tel[uur] = n + 1
    elif leertempo:
        prof = _leer(prof, kwh, uur, leertempo)
    gemeten = [prof[i] for i in range(24) if tel[i]]
    if vul_aan and gemeten:
        gemiddeld = rond(sum(gemeten) / len(gemeten), 1)
        prof = [prof[i] if tel[i] else gemiddeld for i in range(24)]
    return prof, tel


def _leer(prof: list[float], kwh: float, uur: int, leertempo: float) -> list[float]:
    """Schuif het uur een stukje richting de meting (kwartier in kWh)."""
    w = min(kwh * 4000, MAX_PROFIEL_W)
    r = leertempo / 100
    aq = 1 - (1 - r) ** 0.25
    return [
        rond((1 - aq) * prof[i] + aq * w, 1) if i == uur else rond(prof[i], 1)
        for i in range(24)
    ]
