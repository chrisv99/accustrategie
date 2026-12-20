"""Kostenvergelijking met v0.5 (zie tests/kern/vergelijk.py voor de tabel)."""

from __future__ import annotations

import statistics

from .vergelijk import vergelijk


def test_planner_met_grenzen_niet_duurder_dan_v05_gemiddeld():
    regels = vergelijk(80)
    d = [x.alleen_grenzen - x.v05_werkelijk for x in regels]
    assert statistics.fmean(d) <= 0.0005


def test_v05_verwachting_wijkt_af_van_uitvoering_door_accupilot():
    """v0.5 rekent met NOM-ontladen en zonneladen dat Accupilot niet doet."""
    regels = vergelijk(80)
    d = [x.v05_werkelijk - x.v05_verwacht for x in regels]
    assert statistics.fmean(d) > 0
