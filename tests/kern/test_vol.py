"""Na vol pas weer snel laden onder de herlaadgrens; zon mag altijd."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC

from custom_components.accustrategie.kern.invoer import Zonperiode, bereken_invoer
from custom_components.accustrategie.kern.planner import bereken, is_vol_geweest

from .maak import GRENZEN, INST, T0, VM_ACCUPILOT, bat, invoer, prijzen

# Goedkope nacht; na twee losse kwartieren van 4000 W is de batterij vol, maar
# met het reeksvermogen van 3000 W lijkt er nog een derde nodig.
PRIJS = [0.150] * 8 + [0.1355, 0.139, 0.139, 0.1367, 0.138, 0.138, 0.138, 0.1391]
PRIJS += [0.139] * 12 + [0.27] * 40
INST_NU = replace(INST, winstmarge=0.01, slijtage=0.015)
VM_NU = replace(VM_ACCUPILOT, reeks=3000)


def plan(soc, vol, prijs=PRIJS, zon=0, verbruik=180):
    n = len(prijs)
    return bereken(
        prijzen(prijs),
        invoer([verbruik] * n, [zon] * n),
        bat(soc, mn=30),
        INST_NU,
        VM_NU,
        T0,
        None,
        "Geen",
        GRENZEN,
        vol,
    )


def laden_na_vol(uit) -> list[float]:
    """Percentages waarop snel laden begint nadat de batterij vol was."""
    vol, fout, vorige = False, [], uit.simulatie.soc_start
    for letter, soc in zip(uit.plan, uit.simulatie.soc, strict=True):
        if vorige >= 99.5:
            vol = True
        elif vorige < 95:
            vol = False
        if letter == "C" and vol:
            fout.append(vorige)
        vorige = soc
    return fout


def test_geen_bijvulkwartier_na_vol():
    zonder, met = plan(82.5, None), plan(82.5, False)
    assert laden_na_vol(zonder)  # zo ontstond het extra kwartier
    assert not laden_na_vol(met)
    assert "C" in met.plan and max(met.simulatie.soc) > 99.9


def test_grens_is_onder_95_procent():
    goedkoop = [0.10] + [0.40] * 31
    assert plan(96, False, goedkoop).plan[0] == "C"
    assert "C" not in plan(96, True, goedkoop).plan
    assert "C" not in plan(95, True, goedkoop).plan
    assert plan(94, True, goedkoop).plan[0] == "C"


def test_zon_laadt_ook_na_vol():
    uit = plan(96, True, [0.20] * 32, zon=2000)
    assert "C" not in uit.plan
    assert sum(uit.simulatie.laden_zon) > 0


def test_vol_geweest_onthoudt_tot_onder_de_grens():
    vol = False
    verloop = []
    for soc in (97, 100, 99, 95, 94, 97):
        vol = is_vol_geweest(vol, soc, 100)
        verloop.append(vol)
    assert verloop == [False, True, True, True, False, False]
    assert is_vol_geweest(False, 90, 90) and not is_vol_geweest(True, 84, 90)


def test_zelfde_dag_in_twee_zonvoorspellingen_telt_een_keer() -> None:
    """27 december: met dubbele zon ging hij om 00:00 onnodig ontladen."""
    pr = prijzen([0.25] * 96)
    dag = [Zonperiode(pr.start + i * 1800, 1.0, 1.0) for i in range(48)]
    uit = [
        bereken_invoer(pr, [400.0] * 24, b, 0, pr.start, UTC)
        for b in ([dag, []], [dag, dag], [[], dag])
    ]
    assert uit[0].zon == uit[1].zon == uit[2].zon
    assert sum(uit[0].zon) > 0
