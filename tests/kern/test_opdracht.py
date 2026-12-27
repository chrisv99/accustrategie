"""Van gewenste modus naar een Accupilot-opdracht."""

from __future__ import annotations

from dataclasses import replace

import pytest

from custom_components.accustrategie.kern.opdracht import (
    Opdracht,
    effectief,
    opdracht_voor,
)

from .maak import VM_ACCUPILOT

SNEL = 4000
LOS, REEKS = "Los kwartier", "Reeks"


@pytest.mark.parametrize(
    ("gewenst", "modus"),
    [
        ("Nul op de meter", "Nul op de meter"),
        ("Alleen slim opladen", "Alleen laden"),
        ("Alleen slim ontladen", "Alleen ontladen"),
        ("Snel opladen", "Snel laden"),
        ("Snel ontladen", "Snel ontladen"),
    ],
)
def test_vertaling(gewenst, modus):
    o = opdracht_voor(gewenst, "Geen", VM_ACCUPILOT, SNEL, SNEL)
    assert o.modus == modus and o.vermogen is None


def test_los_kwartier_gebruikt_het_snelle_vermogen_van_accupilot():
    o = opdracht_voor("Snel opladen", "Geen", VM_ACCUPILOT, SNEL, SNEL)
    assert (o.modus, o.vermogen) == ("Snel laden", None)


def test_los_kwartier_lager_planvermogen_gaat_mee():
    vm = replace(VM_ACCUPILOT, laad=2500, ontlaad=3000)
    assert opdracht_voor("Snel opladen", "Geen", vm, SNEL, SNEL).vermogen == 2500
    assert opdracht_voor("Snel ontladen", "Geen", vm, SNEL, SNEL).vermogen == -3000


def test_reeks_gaat_met_reeksvermogen():
    laden = opdracht_voor("Snel opladen", "Laden", VM_ACCUPILOT, SNEL, SNEL)
    ontladen = opdracht_voor("Snel ontladen", "Ontladen", VM_ACCUPILOT, SNEL, SNEL)
    assert (laden.modus, laden.vermogen) == ("Snel laden", 3500)
    assert (ontladen.modus, ontladen.vermogen) == ("Snel ontladen", -3500)


def test_laden_en_ontladen_hebben_elk_een_reeksvermogen():
    vm = replace(VM_ACCUPILOT, reeks=3000, reeks_ontlaad=2000)
    assert opdracht_voor("Snel opladen", "Laden", vm, SNEL, SNEL).vermogen == 3000
    assert opdracht_voor("Snel ontladen", "Ontladen", vm, SNEL, SNEL).vermogen == -2000


@pytest.mark.parametrize(
    ("reeks", "lopend", "laden", "ontladen"),
    [
        ("Geen", None, (4000, LOS), (3800, LOS)),
        ("Laden", None, (3000, REEKS), (3800, LOS)),
        ("Ontladen", None, (4000, LOS), (2000, REEKS)),
        # De lopende opdracht gaat voor het plan
        ("Geen", ("Snel ontladen", -2500, "", True), (4000, LOS), (2500, REEKS)),
        ("Laden", ("Alleen laden", None, ""), (4000, LOS), (3800, LOS)),
        ("Geen", ("Snel laden", 2700, ""), (2700, LOS), (3800, LOS)),
    ],
)  # fmt: skip
def test_effectief_vermogen(reeks, lopend, laden, ontladen):
    vm = replace(VM_ACCUPILOT, ontlaad=3800, reeks=3000, reeks_ontlaad=2000)
    o = lopend and Opdracht(*lopend)
    assert effectief(vm, reeks, o, True) == laden
    assert effectief(vm, reeks, o, False) == ontladen


def test_lager_maximum_begrenst_de_lopende_opdracht():
    vm = replace(VM_ACCUPILOT, laad=2000, nom_laad=2000)
    assert (
        effectief(vm, "Laden", Opdracht("Snel laden", 3500, "", True), True)[0] == 2000
    )


def test_vol_of_op_reserve_gaat_niet_snel():
    """Gewenste modus zet C bij een volle accu om in Alleen slim opladen en X op
    de reserve in Nul op de meter; dan niet snel, ook niet in een reeks."""
    vol = opdracht_voor("Alleen slim opladen", "Laden", VM_ACCUPILOT, SNEL, SNEL)
    leeg = opdracht_voor("Nul op de meter", "Ontladen", VM_ACCUPILOT, SNEL, SNEL)
    assert vol.modus == "Alleen laden" and leeg.modus == "Nul op de meter"


@pytest.mark.parametrize("gewenst", ["onbekend", None, ""])
def test_geen_plan_geen_opdracht(gewenst):
    assert opdracht_voor(gewenst, "Geen", VM_ACCUPILOT, SNEL, SNEL) is None
