"""Zonder fasebeperking: de strategie plant opnieuw vanaf het werkelijke percentage.

Laadt de batterij minder dan gepland (bijvoorbeeld door de fasegrens in
Accupilot), dan is het werkelijke percentage lager dan de simulatie verwachtte.
De volgende berekening start vanaf dat percentage en plant de rest opnieuw.
"""

from __future__ import annotations

from .maak import KW, bat, invoer, prijzen, reken

N = 16


def test_plant_opnieuw_vanaf_werkelijk_percentage():
    imp = [0.05] * 4 + [0.40] * 12
    iv = invoer([400] * N, [0] * N)
    eerst = reken(prijzen(imp), iv, bat(20))
    assert eerst.plan.startswith("C")
    verwacht = eerst.simulatie.soc[0]
    # Een kwartier later: de batterij laadde maar half zo veel.
    werkelijk = 20 + (verwacht - 20) / 2
    later = reken(prijzen(imp, kw=1), iv, bat(werkelijk))
    assert later.simulatie.soc_start == round(werkelijk, 3)
    assert later.plan[0] == "."
    assert later.plan[1] == "C"  # het laden gaat door om het tekort in te halen
    assert later.simulatie.soc[1] > werkelijk


def test_geen_fase_instellingen_meer():
    import dataclasses

    from custom_components.accustrategie.kern.planner import Vermogens

    velden = {f.name for f in dataclasses.fields(Vermogens)}
    assert not any("fase" in v for v in velden)
    assert KW == 900
