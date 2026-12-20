"""Bewijs: de rekenkern geeft dezelfde uitkomst als de Jinja-templates van v0.5.

Elk scenario draait door het echte pakket van v0.5 in een nagebootst Home
Assistant en door de kern. Alles wat v0.5 uitrekent moet precies gelijk zijn:
prijzen, invoer, plan, simulatie, reeks, planblok en gewenste modus.
"""

from __future__ import annotations

import os

import pytest

from .harness import Uitkomst, bereken_v05
from .omzet import bereken_kern
from .scenario import scenarios

AANTAL = int(os.environ.get("V05_AANTAL", "150"))
LIJST = scenarios(AANTAL)


def _schoon(d: dict | None) -> dict | None:
    """Alleen de rekenattributen, zonder naam, icoon en eenheid."""
    if d is None:
        return None
    weg = {"friendly_name", "icon", "unit_of_measurement"}
    return {str(k): v for k, v in d.items() if str(k) not in weg}


def _verschil(v05: Uitkomst, kern: Uitkomst) -> list[str]:
    fout = []
    for veld in Uitkomst.__dataclass_fields__:
        a, b = getattr(v05, veld), getattr(kern, veld)
        if isinstance(a, dict) or isinstance(b, dict):
            a, b = _schoon(a), _schoon(b)
        if a != b:
            if isinstance(a, dict) and isinstance(b, dict):
                for k in sorted(set(a) | set(b)):
                    if a.get(k) != b.get(k):
                        fout.append(
                            f"{veld}.{k}: v0.5={a.get(k)!r:.300} kern={b.get(k)!r:.300}"
                        )
            else:
                fout.append(f"{veld}: v0.5={a!r:.300} kern={b!r:.300}")
    return fout


@pytest.mark.parametrize("s", LIJST, ids=[s.naam for s in LIJST])
async def test_gelijk_aan_v05(hass, freezer, s) -> None:
    v05 = await bereken_v05(hass, freezer, s)
    kern = bereken_kern(s)
    if s.zon_p10_ontbreekt:
        # Bekend verschil (fout in v0.5): zonder P10 in de Solcast-voorspelling
        # stopt de zon-template met een fout; v0.5 rekent dan niet en laat het
        # oude plan staan tot de bewaking ingrijpt. De kern maakt de invoer
        # direct niet beschikbaar: geen plan, gewenste modus 'onbekend'.
        assert v05.plan is None
        assert kern.invoer is None and kern.plan is None
        assert kern.gewenste_modus == "onbekend"
        return
    fout = _verschil(v05, kern)
    assert not fout, f"{s.naam} {s.nu.isoformat()}\n" + "\n".join(fout)
