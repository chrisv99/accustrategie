"""Leren vanaf een lege installatie."""

from __future__ import annotations

from datetime import UTC

from custom_components.accustrategie.kern.meten import (
    Apparaatmeting,
    Kwartiermeting,
    meten,
)
from custom_components.accustrategie.opslag import naar_dict, uit_dict

NU = 10 * 3600 + 900  # 10:15, het kwartier 10:00-10:15
STAND = [0.0, 0.0, 0.0, 100.0, 0.0]


def kwartier(watt, *, nu=NU, profiel=None, geleerd=None, tempo=5.0, **kw):
    """Een meting waarin het huis `watt` gebruikte."""
    vorige = Kwartiermeting(int(nu) - 900, STAND, None, 0, 0)
    nieuw = [*STAND[:3], STAND[3] + watt / 4000, 0.0]
    return meten(
        nu,
        nieuw,
        vorige,
        profiel,
        tempo,
        UTC,
        geleerd=geleerd or [0] * 24,
        **kw,
    )


def test_eerste_meting_vult_ook_de_andere_uren():
    uit = kwartier(3000)
    assert uit.profiel == [3000.0] * 24
    assert uit.geleerd == [0] * 10 + [1] + [0] * 13


def test_eerste_dag_is_het_gemiddelde_daarna_het_leertempo():
    profiel, geleerd = None, None
    for watt in (3000, 200, 200, 200):
        uit = kwartier(watt, profiel=profiel, geleerd=geleerd)
        profiel, geleerd = uit.profiel, uit.geleerd
    assert profiel[10] == 900.0 and geleerd[10] == 4
    later = kwartier(100, profiel=profiel, geleerd=geleerd)
    assert 880 < later.profiel[10] < 900 and later.geleerd[10] == 4


def test_nieuw_uur_vervangt_het_gemiddelde():
    eerst = kwartier(3000)
    uit = kwartier(200, nu=NU + 3600, profiel=eerst.profiel, geleerd=eerst.geleerd)
    assert uit.profiel[10:12] == [3000.0, 200.0]
    assert uit.profiel[0] == 1600.0


def test_leertempo_nul_leert_niet_en_leeg_leert_alleen_de_eerste_dag():
    assert kwartier(500, tempo=0).profiel is None
    assert kwartier(500, tempo=None).profiel == [500.0] * 24
    vol = kwartier(500, tempo=None, profiel=[100.0] * 24, geleerd=[4] * 24)
    assert vol.profiel == [100.0] * 24


def test_apparaat_vult_andere_uren_niet():
    uit = kwartier(
        2500,
        apparaat_module=True,
        apparaat_stand=10.5,
        apparaat_vorige=Apparaatmeting(NU - 900, 10.0),
        apparaat_vandaag=True,
    )
    assert uit.apparaat_profiel == [0.0] * 10 + [2000.0] + [0.0] * 13
    assert uit.apparaat_geleerd[10] == 1
    assert uit.profiel == [500.0] * 24


def test_bestaand_profiel_geldt_als_geleerd():
    g = uit_dict({"profiel": [300.0] * 24})
    assert g.geleerd == [4] * 24 and g.apparaat_geleerd == [0] * 24
    g.geleerd[3] = 2
    assert uit_dict(naar_dict(g)).geleerd[3] == 2
    g.zet_profiel("profiel", None)
    assert g.geleerd == [0] * 24
