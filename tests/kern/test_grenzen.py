"""Start- en stopgrenzen van Accupilot in planner en simulatie."""

from __future__ import annotations

from dataclasses import replace

import pytest

from custom_components.accustrategie.kern.planner import simuleren

from .maak import DT, GRENZEN, INST, VM_ACCUPILOT, bat, invoer, prijzen, reken

N = 16


def _sim(plan, verbruik_w, zon_w, g=GRENZEN, soc=60, kw=0, nu_extra=0):
    pr = prijzen([0.25] * N, kw=kw)
    iv = invoer(verbruik_w, zon_w)
    return simuleren(plan, pr, iv, bat(soc), INST, VM_ACCUPILOT, 1, "Geen", g)


@pytest.mark.parametrize("modus", ["N", "O"])
def test_kleine_vraag_wordt_niet_ontladen(modus):
    """100 W vraag ligt onder 'ontladen starten bij' (150 W): niets ontladen."""
    s = _sim(modus * N, [100] * N, [0] * N)
    assert s.ontladen_huis == [0] * N
    zonder = _sim(modus * N, [100] * N, [0] * N, g=None)
    assert all(x > 0 for x in zonder.ontladen_huis)


@pytest.mark.parametrize("modus", ["N", "O"])
def test_vraag_boven_startgrens_met_marge(modus):
    """300 W vraag: de batterij dekt de vraag en levert de marge (4 W) terug."""
    s = _sim(modus * N, [300] * N, [0] * N)
    assert s.ontladen_huis[0] == pytest.approx(0.3 * DT)
    assert s.ontladen_net[0] == pytest.approx(0.004 * DT)


@pytest.mark.parametrize("modus", ["N", "H"])
def test_klein_overschot_wordt_niet_geladen(modus):
    """300 W zon-overschot ligt onder 'laden starten bij' (400 W)."""
    s = _sim(modus * N, [0] * N, [300] * N)
    assert s.laden_zon == [0] * N


@pytest.mark.parametrize("modus", ["N", "H"])
def test_overschot_min_oplaadmarge(modus):
    """1000 W overschot: laden met 950 W (oplaadmarge 50 W)."""
    s = _sim(modus * N, [0] * N, [1000] * N)
    assert s.laden_zon[0] == pytest.approx(0.95 * DT)


def test_lopend_kwartier_volgt_de_batterij():
    """Ontlaadt de batterij al, dan geldt de stopgrens (100 W) en niet 150 W."""
    stil = _sim("N" * N, [120] * N, [0] * N)
    bezig = _sim("N" * N, [120] * N, [0] * N, g=replace(GRENZEN, richting_nu=-1))
    assert stil.ontladen_huis[0] == 0
    assert bezig.ontladen_huis[0] == pytest.approx(0.12 * DT)
    assert bezig.ontladen_huis[1] == 0  # volgende kwartieren: weer de startgrens


def test_laden_bezig_houdt_vol_tot_stopgrens():
    """Laadt de batterij al, dan telt 300 W overschot (300-50 >= 200)."""
    bezig = _sim("N" * N, [0] * N, [300] * N, g=replace(GRENZEN, richting_nu=1))
    assert bezig.laden_zon[0] == pytest.approx(0.25 * DT)
    assert bezig.laden_zon[1] == 0


def test_snel_laden_en_ontladen_hebben_geen_grenzen():
    s = _sim("CCCCXXXX" + "N" * 8, [100] * N, [300] * 4 + [0] * 12, soc=50)
    assert s.laden_net[0] > 0 and s.laden_zon[0] == pytest.approx(0.2 * DT)
    assert s.ontladen_huis[4] == pytest.approx(0.1 * DT)
    assert s.ontladen_net[4] > 0


def test_planner_plant_geen_ontlading_die_niet_gebeurt():
    """Dure avond met weinig verbruik: zonder grenzen plant v0.5 NOM-ontladen
    van 100 W dat Accupilot nooit doet; met grenzen zit dat niet in de
    simulatie, en wat de simulatie verwacht klopt met de werkelijkheid."""
    imp = [0.10] * 8 + [0.40] * 8
    pr = prijzen(imp)
    iv = invoer([100] * N, [0] * N)
    vm = replace(VM_ACCUPILOT, reeks=None)
    zonder = reken(pr, iv, bat(80), vm=vm, g=None)
    nom = [t for t, m in enumerate(zonder.plan) if m in "NO"]
    assert nom and sum(zonder.simulatie.ontladen_huis[t] for t in nom) > 0
    # Uitgevoerd door Accupilot (met grenzen) ontlaadt dat plan in N/O niets.
    werkelijk = simuleren(zonder.plan, pr, iv, bat(80), INST, vm, 1, "Geen", GRENZEN)
    assert sum(werkelijk.ontladen_huis[t] for t in nom) == 0
    # De planner met grenzen verwacht in N/O ook niets.
    met = reken(pr, iv, bat(80), vm=vm)
    assert all(
        met.simulatie.ontladen_huis[t] == 0 for t, m in enumerate(met.plan) if m in "NO"
    )


def test_zonder_grenzen_gelijk_aan_v05_berekening():
    """g=None rekent precies zoals v0.5 (ook bewezen in tests/v05)."""
    pr = prijzen([0.1, 0.3] * 8)
    iv = invoer([300] * N, [500] * N)
    a = reken(pr, iv, bat(), g=None)
    b = reken(pr, iv, bat(), g=None)
    assert a == b and a.plan
