"""Laat de nieuwe rekenkern hetzelfde scenario uitrekenen."""

from __future__ import annotations

from custom_components.accustrategie.kern.invoer import Zonperiode, bereken_invoer
from custom_components.accustrategie.kern.planner import (
    Batterij,
    Planinstellingen,
    Vermogens,
    bereken,
)
from custom_components.accustrategie.kern.prijzen import (
    Interval,
    Prijsinstellingen,
    bereken_prijzen,
)

from .harness import Uitkomst, nordpool_lijst, solcast
from .scenario import TZ, Scenario


def _iv(s: Scenario, morgen: bool) -> list[Interval]:
    return [
        Interval(x["start"].timestamp(), x["end"].timestamp(), x["value"])
        for x in nordpool_lijst(s, morgen)
    ]


def _zon(s: Scenario, morgen: bool) -> list[Zonperiode]:
    return [
        Zonperiode(
            f["period_start"].timestamp(), f["pv_estimate"], f.get("pv_estimate10")
        )
        for f in solcast(s, morgen)
    ]


def kern_invoer(s: Scenario):
    """Prijzen, invoer, batterij, instellingen, vermogens en nu voor de kern."""
    nu = s.nu.timestamp()
    pi = Prijsinstellingen(
        opslag=s.opslag,
        energiebelasting=s.energiebelasting,
        btw=s.btw,
        exportvergoeding=s.exportvergoeding,
        zonbonus=s.zonbonus,
        zonbonus_pct=s.zonbonus_pct,
        uurprijzen=s.uurprijzen,
    )
    pr = bereken_prijzen(
        _iv(s, False),
        _iv(s, True) if s.prijzen_morgen else [],
        s.prijzen_morgen is not None,
        nu,
        pi,
        TZ,
        zon_op=s.zon_op.timestamp() if s.zon_op else None,
        zon_onder=s.zon_onder.timestamp() if s.zon_onder else None,
        actuele_prijs=s.prijzen_vandaag[0],
    )
    bronnen = []
    if s.zon_vandaag is not None:
        bronnen.append(_zon(s, False))
    if s.zon_morgen is not None:
        bronnen.append(_zon(s, True))
    module = s.apparaat is not None
    iv = bereken_invoer(
        pr,
        s.profiel,
        bronnen,
        s.zon_voorzichtigheid,
        nu,
        TZ,
        apparaat=None if (not module or s.apparaat_leeg) else s.apparaat,
        apparaat_vandaag=module and s.apparaat_vandaag,
        apparaat_morgen=module and s.apparaat_morgen,
    )
    bat = Batterij(s.soc, s.capaciteit, s.min_soc, s.max_soc)
    inst = Planinstellingen(
        s.rend_laden,
        s.rend_ontladen,
        s.winstmarge,
        s.slijtage,
        s.eigen_verbruik,
        s.planblok,
    )
    vm = (
        Vermogens(*s.reeks)
        if s.reeks
        else Vermogens(s.gielz_laad, s.gielz_ontlaad, None)
    )
    return pr, iv, bat, inst, vm, nu


def bereken_kern(s: Scenario) -> Uitkomst:
    pr, iv, bat, inst, vm, nu = kern_invoer(s)
    pu = bereken(pr, iv, bat, inst, vm, nu, s.vorige_modus, s.vorige_reeks)
    sim = pu.simulatie
    return Uitkomst(
        prijzen=None
        if pr is None
        else {
            "start": pr.start,
            "interval_s": pr.interval_s,
            "eind_morgen": pr.eind_morgen,
            "morgen_bekend": pr.morgen_bekend,
            "import": pr.importprijs,
            "export": pr.exportprijs,
            "kwartier_nu": pr.kwartier_nu,
            "import_nu": pr.import_nu,
        },
        invoer=None
        if iv is None
        else {
            "start": iv.start,
            "interval_s": iv.interval_s,
            "verbruik": iv.verbruik,
            "zon": iv.zon,
        },
        plan=pu.plan,
        simulatie=None
        if sim is None
        else {
            "start": pr.start,
            "interval_s": pr.interval_s,
            "soc_start": sim.soc_start,
            "reeks": sim.reeks,
            "soc": sim.soc,
            "laden_net": sim.laden_net,
            "laden_zon": sim.laden_zon,
            "ontladen_huis": sim.ontladen_huis,
            "ontladen_net": sim.ontladen_net,
        },
        simulatie_staat=None if sim is None or sim.staat is None else str(sim.staat),
        gewenste_modus=pu.gewenste_modus,
        reeks=pu.reeks,
        planblok=None if pu.planblok is None else str(pu.planblok),
        importprijs_nu=None if pr is None else str(pr.import_nu),
        exportprijs_nu=None if pr is None else str(pr.export_nu),
    )
