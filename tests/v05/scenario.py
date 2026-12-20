"""Scenario's: alles wat v0.5 en de nieuwe kern als invoer krijgen.

Een scenario beschrijft de buitenwereld (prijzen, zon, batterij, instellingen,
de vorige toestand) op één moment. De testopstelling zet dat in een
nagebootst Home Assistant met het echte pakket van v0.5; de kern krijgt
dezelfde waarden rechtstreeks.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import random
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Amsterdam")
MODI = [
    "Nul op de meter",
    "Snel opladen",
    "Snel ontladen",
    "Alleen slim opladen",
    "Alleen slim ontladen",
]


@dataclass
class Scenario:
    """Eén toestand van de wereld."""

    naam: str
    nu: datetime
    # Kale prijzen per interval vanaf middernacht (lokale tijd) van vandaag.
    prijzen_vandaag: list[float]
    prijzen_morgen: list[float] | None
    interval_s: int = 900
    # Solcast: per halfuur (P50, P10) vanaf middernacht; None = geen zon.
    zon_vandaag: list[tuple[float, float]] | None = None
    zon_morgen: list[tuple[float, float]] | None = None
    zon_p10_ontbreekt: bool = False
    # Batterij (Gielz-namen in v0.5)
    soc: float = 50
    capaciteit: float = 8.0
    min_soc: float = 10
    max_soc: float = 100
    gielz_laad: float = 2400
    gielz_ontlaad: float = 2400
    # Aanvulling reeks: None = niet geïnstalleerd
    reeks: tuple[float, float, float] | None = None  # (los laden, los ontladen, reeks)
    # Instellingen
    opslag: float = 0.02
    energiebelasting: float = 0.1108
    btw: float = 21
    exportvergoeding: float = -0.01
    zonbonus: bool = False
    zonbonus_pct: float = 10
    uurprijzen: bool = False
    winstmarge: float = 0.02
    slijtage: float = 0.02
    rend_laden: float = 92
    rend_ontladen: float = 92
    eigen_verbruik: float = 5
    zon_voorzichtigheid: float = 0
    planblok: float = 15
    profiel: list[float] = field(default_factory=lambda: [300.0] * 24)
    # Module apart apparaat: None = niet geïnstalleerd
    apparaat: list[float] | None = None
    apparaat_leeg: bool = False
    apparaat_vandaag: bool = False
    apparaat_morgen: bool = False
    # Zon-integratie (voor de zonbonus)
    zon_op: datetime | None = None
    zon_onder: datetime | None = None
    # Vorige toestand van de sensoren die hun eigen vorige waarde lezen
    vorige_modus: str = "Nul op de meter"
    vorige_reeks: str = "Geen"
    # Nordpool nog niet bijgewerkt: raw_today is nog van gisteren (dagen terug)
    prijzen_achter: int = 0

    def dagstart(self) -> datetime:
        return self.nu.astimezone(TZ).replace(hour=0, minute=0, second=0, microsecond=0)


def intervallen(dag: datetime, interval_s: int) -> list[tuple[datetime, datetime]]:
    """Begin en eind van elk interval van een lokale dag, ook bij zomer/wintertijd."""
    begin = dag.astimezone(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    eind = (begin + timedelta(days=1)).replace(hour=0)
    t, ts_eind, uit = begin.timestamp(), eind.timestamp(), []
    while t < ts_eind:
        uit.append(
            (
                datetime.fromtimestamp(t, TZ),
                datetime.fromtimestamp(t + interval_s, TZ),
            )
        )
        t += interval_s
    return uit


# ── Generator ──────────────────────────────────────────────────────────────


def _dagprijzen(r: random.Random, n: int, soort: str) -> list[float]:
    """Een prijsverloop over een dag: winter, zomer of negatief."""
    uit = []
    for i in range(n):
        u = 24 * i / n
        if soort == "winter":
            p = 0.10 + 0.08 * (7 <= u < 10) + 0.12 * (17 <= u < 21)
        elif soort == "zomer":
            p = 0.12 - 0.10 * (10 <= u < 16) + 0.10 * (18 <= u < 22)
        elif soort == "negatief":
            p = 0.08 - 0.18 * (11 <= u < 15) + 0.15 * (19 <= u < 21)
        else:  # vlak
            p = 0.10
        uit.append(round(p + r.uniform(-0.03, 0.03), 3))
    return uit


def _zon(r: random.Random, piek: float) -> list[tuple[float, float]]:
    uit = []
    for h in range(48):
        u = h / 2
        v = max(0.0, piek * (1 - ((u - 13) / 5.5) ** 2)) * r.uniform(0.6, 1.0)
        uit.append((round(v, 4), round(v * r.uniform(0.3, 0.8), 4)))
    return uit


def maak(r: random.Random, nr: int, nu: datetime | None = None, **vast) -> Scenario:
    """Een willekeurig maar herhaalbaar scenario."""
    if nu is None:
        dag = datetime(
            2026, r.choice([1, 3, 6, 7, 10, 12]), r.randint(1, 28), tzinfo=TZ
        )
        nu = dag + timedelta(minutes=r.randrange(0, 24 * 60), seconds=r.randrange(60))
    interval = vast.pop("interval_s", 900)
    soort = r.choice(["winter", "zomer", "negatief", "vlak"])
    n_v = len(intervallen(nu, interval))
    n_m = len(intervallen(nu + timedelta(days=1), interval))
    morgen_bekend = r.random() < 0.6
    zonnig = r.random() < 0.7
    piek = r.choice([0.5, 2.0, 4.5])
    min_soc = r.choice([5, 10, 20, 30])
    max_soc = r.choice([90, 100])
    soc = r.choice(
        [
            min_soc - 3,
            min_soc,
            min_soc + 1,
            50,
            max_soc - 0.5,
            max_soc,
            r.randint(0, 100),
        ]
    )
    reeks = None
    if r.random() < 0.5:
        reeks = (r.choice([2400, 4000]), r.choice([2400, 4000]), r.choice([1200, 3600]))
    app = None
    if r.random() < 0.35:
        app = [round(r.uniform(0, 800), 1) for _ in range(24)]
    profiel = [round(r.uniform(150, 900), 1) for _ in range(24)]
    s = Scenario(
        naam=f"s{nr}",
        nu=nu,
        prijzen_vandaag=_dagprijzen(r, n_v, soort),
        prijzen_morgen=_dagprijzen(r, n_m, r.choice(["winter", "zomer", "negatief"]))
        if morgen_bekend
        else None,
        interval_s=interval,
        zon_vandaag=_zon(r, piek) if zonnig else None,
        zon_morgen=_zon(r, piek) if zonnig else None,
        zon_p10_ontbreekt=zonnig and r.random() < 0.1,
        soc=soc,
        capaciteit=r.choice([2.88, 8.0, 5.76]),
        min_soc=min_soc,
        max_soc=max_soc,
        gielz_laad=r.choice([800, 2400, 4000]),
        gielz_ontlaad=r.choice([800, 2400, 4000]),
        reeks=reeks,
        opslag=r.choice([0.0, 0.0182, 0.025]),
        energiebelasting=r.choice([0.1108, 0.0]),
        btw=r.choice([21, 9]),
        exportvergoeding=r.choice([-0.02, 0.0, 0.015]),
        zonbonus=r.random() < 0.3,
        zonbonus_pct=r.choice([5, 10, 15]),
        uurprijzen=r.random() < 0.3,
        winstmarge=r.choice([0.0, 0.01, 0.03]),
        slijtage=r.choice([0.0, 0.02, 0.05]),
        rend_laden=r.choice([88, 92, 95]),
        rend_ontladen=r.choice([88, 92, 95]),
        eigen_verbruik=r.choice([0, 5, 15]),
        zon_voorzichtigheid=r.choice([0, 25, 100]),
        planblok=r.choice([15, 15, 30, 45, 60, 90, 120]),
        profiel=profiel,
        apparaat=app,
        apparaat_leeg=app is not None and r.random() < 0.15,
        apparaat_vandaag=r.random() < 0.5,
        apparaat_morgen=r.random() < 0.5,
        zon_op=nu.replace(hour=8, minute=r.choice([5, 45]), second=0)
        + timedelta(days=1),
        zon_onder=nu.replace(hour=r.choice([16, 21]), minute=30, second=0),
        vorige_modus=r.choice(MODI),
        vorige_reeks=r.choice(["Geen", "Laden", "Ontladen"]),
    )
    return replace(s, **vast)


def scenarios(aantal: int, zaad: int = 5) -> list[Scenario]:
    """Willekeurige scenario's plus vaste randgevallen."""
    r = random.Random(zaad)
    lijst = [maak(r, i) for i in range(aantal)]
    vast = [
        # Zomertijd in (92 kwartieren) en wintertijd in (100 kwartieren)
        dict(nu=datetime(2026, 3, 29, 1, 50, tzinfo=TZ)),
        dict(nu=datetime(2026, 3, 29, 14, 7, tzinfo=TZ)),
        dict(nu=datetime(2026, 3, 28, 22, 3, tzinfo=TZ)),
        dict(nu=datetime(2026, 10, 25, 2, 20, tzinfo=TZ)),
        dict(nu=datetime(2026, 10, 25, 2, 20, tzinfo=TZ) + timedelta(hours=1)),
        dict(nu=datetime(2026, 10, 24, 20, 59, tzinfo=TZ)),
        # Dagwissel en net na middernacht
        dict(nu=datetime(2026, 12, 20, 23, 59, 30, tzinfo=TZ)),
        dict(nu=datetime(2026, 12, 21, 0, 0, 5, tzinfo=TZ)),
        dict(nu=datetime(2026, 12, 21, 0, 14, 59, tzinfo=TZ)),
        # Nordpool na middernacht nog niet bijgewerkt
        dict(nu=datetime(2026, 12, 21, 0, 3, tzinfo=TZ), prijzen_achter=1),
        dict(nu=datetime(2026, 6, 21, 0, 9, tzinfo=TZ), prijzen_achter=1),
        # Uurprijzen van Nordpool (interval 1 uur)
        dict(interval_s=3600),
        dict(interval_s=3600, nu=datetime(2026, 10, 25, 9, 10, tzinfo=TZ)),
        # Accu leeg, onder het minimum, vol
        dict(soc=0, min_soc=10),
        dict(soc=4, min_soc=10, eigen_verbruik=15),
        dict(soc=100, max_soc=100),
        dict(soc=95, max_soc=90),
    ]
    for i, extra in enumerate(vast):
        lijst.append(maak(r, 1000 + i, **extra))
    return lijst
