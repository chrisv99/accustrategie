"""Eenvoudige invoer voor de kern-tests, zonder Home Assistant."""

from __future__ import annotations

from custom_components.accustrategie.kern.invoer import Invoer
from custom_components.accustrategie.kern.planner import (
    Batterij,
    Planinstellingen,
    Regelgrenzen,
    Vermogens,
    bereken,
)
from custom_components.accustrategie.kern.prijzen import Prijzen

T0 = 1_800_000_000 - 1_800_000_000 % 86400  # een middernacht (UTC)
KW = 900
DT = KW / 3600

# Accupilot-instellingen zoals bij de gebruiker
GRENZEN = Regelgrenzen(400, 200, 50, 150, 100, 4)
INST = Planinstellingen(92, 92, 0.02, 0.02, 5, 15)
VM_V05 = Vermogens(4000, 4000, 3600)
VM_ACCUPILOT = Vermogens(4000, 4000, 3500, nom_laad=4000, nom_ontlaad=4000)


def prijzen(imp: list[float], exp: list[float] | None = None, kw: int = 0) -> Prijzen:
    exp = exp if exp is not None else [round(p * 0.6, 5) for p in imp]
    return Prijzen(
        start=T0,
        interval_s=KW,
        eind_morgen=T0 + len(imp) * KW,
        morgen_bekend=True,
        importprijs=imp,
        exportprijs=exp,
        kwartier_nu=kw,
        import_nu=imp[kw],
        export_nu=exp[kw],
    )


def invoer(verbruik_w: list[float], zon_w: list[float]) -> Invoer:
    """Verbruik en zon als gemiddeld vermogen (W) per kwartier."""
    return Invoer(
        start=T0,
        interval_s=KW,
        verbruik=[w / 1000 * DT for w in verbruik_w],
        zon=[w / 1000 * DT for w in zon_w],
    )


def bat(soc: float = 60, cap: float = 8.0, mn: float = 10, mx: float = 100) -> Batterij:
    return Batterij(soc, cap, mn, mx)


def reken(pr, iv, b, vm=VM_ACCUPILOT, g=GRENZEN, inst=INST, nu=None, vorige=None):
    nu = T0 + (pr.kwartier_nu or 0) * KW if nu is None else nu
    return bereken(pr, iv, b, inst, vm, nu, vorige, "Geen", g)
