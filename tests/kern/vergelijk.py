"""Verwachte kosten: v0.5 tegenover de Accustrategie, uitgevoerd door Accupilot.

Elk plan wordt 'uitgevoerd' met de simulatie mét de start- en stopgrenzen van
Accupilot en de vermogens waarmee het gestuurd wordt. Zo is te zien wat elk
plan in werkelijkheid oplevert, en hoe ver de eigen verwachting van v0.5
daarvan af zat. Uitvoeren: .venv/bin/python -m tests.kern.vergelijk [aantal]
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import random
import statistics
import sys

from custom_components.accustrategie.kern.kosten import verwachte_kosten
from custom_components.accustrategie.kern.planner import (
    Vermogens,
    plan_maken,
    reeks_nu,
    rest_van_interval,
    simuleren,
)

from ..v05.omzet import kern_invoer
from ..v05.scenario import maak
from .maak import GRENZEN

VM_V05 = Vermogens(4000, 4000, 3600)
VM_NIEUW = Vermogens(4000, 4000, 3500, nom_laad=4000, nom_ontlaad=4000)


@dataclass
class Regel:
    v05_verwacht: float
    v05_werkelijk: float
    alleen_grenzen: float  # v0.5-vermogens, planner met grenzen
    nieuw: float


def _uitvoeren(plan, pr, iv, bat, inst, vm, rest, vorige_reeks):
    reeks = reeks_nu(plan, pr.kwartier_nu, vm, vorige_reeks)
    sim = simuleren(plan, pr, iv, bat, inst, vm, rest, reeks, GRENZEN)
    return verwachte_kosten(
        pr, iv, sim, bat, rest, inst.rend_ontladen, inst.slijtage
    ).netto


def vergelijk(aantal: int, zaad: int = 11) -> list[Regel]:
    r = random.Random(zaad)
    uit = []
    while len(uit) < aantal:
        s = maak(
            r,
            len(uit),
            capaciteit=8.0,
            min_soc=30,
            max_soc=100,
            reeks=(4000, 4000, 3600),
            planblok=r.choice([15, 15, 30, 60]),
            zon_p10_ontbreekt=False,
            prijzen_achter=0,
        )
        pr, iv, bat, inst, _vm, nu = kern_invoer(s)
        if pr is None or iv is None or pr.kwartier_nu is None:
            continue
        from custom_components.accustrategie.kern.planner import begin_planblok

        blok = begin_planblok(pr, inst.planblok_min)
        rest = rest_van_interval(pr, nu)
        p05 = plan_maken(pr, iv, bat, inst, VM_V05, blok, rest, s.vorige_modus)
        pg = plan_maken(pr, iv, bat, inst, VM_V05, blok, rest, s.vorige_modus, GRENZEN)
        pn = plan_maken(
            pr, iv, bat, inst, VM_NIEUW, blok, rest, s.vorige_modus, GRENZEN
        )
        if "onbekend" in (p05, pn):
            continue
        reeks05 = reeks_nu(p05, pr.kwartier_nu, VM_V05, s.vorige_reeks)
        eigen = simuleren(p05, pr, iv, bat, inst, VM_V05, rest, reeks05)
        uit.append(
            Regel(
                verwachte_kosten(
                    pr, iv, eigen, bat, rest, inst.rend_ontladen, inst.slijtage
                ).netto,
                _uitvoeren(p05, pr, iv, bat, inst, VM_V05, rest, s.vorige_reeks),
                _uitvoeren(pg, pr, iv, bat, inst, VM_V05, rest, s.vorige_reeks),
                _uitvoeren(pn, pr, iv, bat, inst, VM_NIEUW, rest, s.vorige_reeks),
            )
        )
    return uit


def samenvatting(regels: list[Regel]) -> str:
    def rij(naam, a, b):
        d = [y - x for x, y in zip(a, b, strict=True)]
        beter = sum(x < -0.0005 for x in d)
        slechter = sum(x > 0.0005 for x in d)
        return (
            f"{naam:<44} {statistics.fmean(d):+8.4f} {min(d):+8.4f} "
            f"{max(d):+8.4f} {beter:6} {slechter:8}"
        )

    w05 = [x.v05_werkelijk for x in regels]
    return "\n".join(
        [
            f"{len(regels)} scenario's; verschil in euro per planning"
            " (negatief = goedkoper)",
            f"{'':<44} {'gem':>8} {'min':>8} {'max':>8} {'beter':>6} {'slechter':>8}",
            rij(
                "v0.5: eigen verwachting -> werkelijk",
                [x.v05_verwacht for x in regels],
                w05,
            ),
            rij(
                "v0.5 -> planner met grenzen (3600 W)",
                w05,
                [x.alleen_grenzen for x in regels],
            ),
            rij(
                "v0.5 -> Accustrategie (grenzen, reeks 3500 W)",
                w05,
                [x.nieuw for x in regels],
            ),
        ]
    )


# ── Doorlopend: elk kwartier opnieuw plannen, één kwartier uitvoeren ─────────


@dataclass(frozen=True)
class Strategie:
    naam: str
    vm_plan: Vermogens
    grenzen_in_plan: bool
    vm_uitvoer: Vermogens


V05 = Strategie("v0.5 (reeks 3600 W)", VM_V05, False, VM_V05)
MET_GRENZEN = Strategie("planner met grenzen (3600 W)", VM_V05, True, VM_V05)
NIEUW = Strategie("Accustrategie (grenzen, 3500 W)", VM_NIEUW, True, VM_NIEUW)


def rollend(s, strat: Strategie, kwartieren: int = 96) -> float | None:
    """Werkelijke kosten over `kwartieren`, met elk kwartier een nieuw plan."""
    from custom_components.accustrategie.kern.planner import (
        Batterij,
        begin_planblok,
        gewenste_modus,
    )

    pr0, iv, bat, inst, _vm, _nu = kern_invoer(s)
    if pr0 is None or iv is None or pr0.kwartier_nu is None:
        return None
    k0 = pr0.kwartier_nu
    if k0 + kwartieren > len(pr0.importprijs):
        return None
    soc, modus, rk, richting, eur = bat.soc, s.vorige_modus, s.vorige_reeks, 0, 0.0
    for k in range(k0, k0 + kwartieren):
        pr = replace(pr0, kwartier_nu=k)
        b = Batterij(soc, bat.capaciteit, bat.min_soc, bat.max_soc)
        g = replace(GRENZEN, richting_nu=richting)
        blok = begin_planblok(pr, inst.planblok_min)
        plan = plan_maken(
            pr,
            iv,
            b,
            inst,
            strat.vm_plan,
            blok,
            1,
            modus,
            g if strat.grenzen_in_plan else None,
        )
        if plan == "onbekend":
            return None
        rk = reeks_nu(plan, k, strat.vm_plan, rk)
        modus = gewenste_modus(plan, pr, b)
        sim = simuleren(plan, pr, iv, b, inst, strat.vm_uitvoer, 1, rk, g)
        L, pv = iv.verbruik[k], iv.zon[k]
        dr = min(L, pv)
        ud, xd, gc, sc = (
            sim.ontladen_huis[k],
            sim.ontladen_net[k],
            sim.laden_net[k],
            sim.laden_zon[k],
        )
        imp = (L - dr) - ud + gc
        exp = (pv - dr) - sc + xd
        eur += imp * pr.importprijs[k] - exp * pr.exportprijs[k]
        eur += (ud + xd) * inst.slijtage
        soc = sim.soc[k]
        richting = -1 if ud + xd > 0 else (1 if sc + gc > 0 else 0)
    gem = statistics.fmean(pr0.importprijs[k0 + kwartieren :] or pr0.importprijs)
    eta_o = inst.rend_ontladen / 100
    waarde = max(gem * eta_o - inst.slijtage * eta_o, 0)
    return eur - max(soc - bat.min_soc, 0) / 100 * bat.capaciteit * waarde


def vergelijk_rollend(aantal: int, zaad: int = 13) -> str:
    r = random.Random(zaad)
    rijen: list[tuple[float, float, float]] = []
    while len(rijen) < aantal:
        s = maak(
            r,
            len(rijen),
            capaciteit=8.0,
            min_soc=30,
            max_soc=100,
            reeks=(4000, 4000, 3600),
            planblok=r.choice([15, 15, 30, 60]),
            zon_p10_ontbreekt=False,
            prijzen_achter=0,
        )
        if s.prijzen_morgen is None:
            continue
        uit = [rollend(s, st) for st in (V05, MET_GRENZEN, NIEUW)]
        if None not in uit:
            rijen.append(tuple(uit))
    v05 = [x[0] for x in rijen]

    def rij(naam, b):
        d = [y - x for x, y in zip(v05, b, strict=True)]
        return (
            f"{naam:<44} {statistics.fmean(d):+8.4f} {min(d):+8.4f} "
            f"{max(d):+8.4f} {sum(x < -0.0005 for x in d):6} "
            f"{sum(x > 0.0005 for x in d):8}"
        )

    return "\n".join(
        [
            f"{len(rijen)} scenario's, 24 uur doorlopend; v0.5 gemiddeld "
            f"{statistics.fmean(v05):.3f} euro per dag",
            f"{'verschil met v0.5 (euro per dag)':<44} {'gem':>8} {'min':>8} "
            f"{'max':>8} {'beter':>6} {'slechter':>8}",
            rij("planner met grenzen (3600 W)", [x[1] for x in rijen]),
            rij("Accustrategie (grenzen, reeks 3500 W)", [x[2] for x in rijen]),
        ]
    )


if __name__ == "__main__":
    aantal = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    print(samenvatting(vergelijk(aantal)))
    print()
    print(vergelijk_rollend(max(aantal // 5, 10)))
