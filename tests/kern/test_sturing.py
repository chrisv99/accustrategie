"""Naadloze sturing: geen geflipper, geen terugval naar de eigen modus.

Een nagebootste Accupilot houdt bij welke opdracht loopt en wanneer die
afloopt. Elke 30 seconden zegt de sturing wat er moet gebeuren.
"""

from __future__ import annotations

from custom_components.accustrategie.kern.opdracht import Opdracht
from custom_components.accustrategie.kern.sturing import Stand, Sturing

from .maak import VM_ACCUPILOT

T0 = 1_800_000_000
STAP = 30


class NepAccupilot:
    def __init__(self) -> None:
        self.lopend: Opdracht | None = None
        self.eind = 0.0
        self.externe = True
        self.wissels: list[tuple[float, Opdracht | None]] = []
        self.terugval: list[float] = []  # momenten dat de eigen modus gold

    def verwerk(self, nu: float, actie) -> None:
        if self.lopend and nu >= self.eind:
            self.lopend = None
            self.terugval.append(nu)
        if actie is None or not self.externe:
            return
        if actie.soort == "stop":
            self.lopend = None
            self.wissels.append((nu, None))
            return
        if actie.opdracht != self.lopend:
            self.wissels.append((nu, actie.opdracht))
        self.lopend = actie.opdracht
        self.eind = nu + actie.duur_min * 60


def stand(nu, letter="N", reeks="Geen", soc=50.0, **kw) -> Stand:
    basis = dict(
        soc_limiet=1 if soc >= 100 else (2 if soc <= 30 else 0),
        nu=nu,
        actief=True,
        externe_opdrachten=True,
        letter=letter,
        reeks=reeks,
        kwartier=int(nu - (nu - T0) % 900),
        plan_bijgewerkt=nu - 10,
        soc=soc,
        min_soc=30,
        max_soc=100,
        vm=VM_ACCUPILOT,
        snel_laadvermogen=4000,
        snel_ontlaadvermogen=4000,
    )
    basis.update(kw)
    return Stand(**basis)


def draai(st: Sturing, ap: NepAccupilot, standen) -> list:
    acties = []
    for s in standen:
        a = st.stap(s)
        ap.externe = s.externe_opdrachten
        ap.verwerk(s.nu, a)
        acties.append(a)
    return acties


def tijden(uren: float, start: float = T0):
    return [start + i * STAP for i in range(int(uren * 3600 / STAP))]


def test_loopt_nooit_af_en_vernieuwt_elke_5_minuten():
    st, ap = Sturing(), NepAccupilot()
    acties = draai(st, ap, [stand(t) for t in tijden(6)])
    assert ap.terugval == []
    geef = [a for a in acties if a]
    assert len(geef) == 6 * 12  # elke 5 minuten
    assert len(ap.wissels) == 1


def test_herberekening_midden_in_kwartier_verandert_niets():
    """Het plan wisselt elke minuut tussen N en H: de opdracht blijft het hele
    kwartier gelijk en wisselt alleen op de kwartiergrens."""
    st, ap = Sturing(), NepAccupilot()
    standen = [stand(t, letter="NH"[int((t - T0) // 60) % 2]) for t in tijden(2)]
    draai(st, ap, standen)
    assert ap.terugval == []
    assert all((t - T0) % 900 == 0 for t, _ in ap.wissels)


def test_reeks_en_los_wisselen_niet_binnen_een_kwartier():
    st, ap = Sturing(), NepAccupilot()
    standen = [
        stand(t, letter="C", reeks="Laden" if int(t) % 120 else "Geen")
        for t in tijden(1)
    ]
    draai(st, ap, standen)
    assert all((t - T0) % 900 == 0 for t, _ in ap.wissels)


def test_volle_accu_flipt_niet_tussen_laden_en_alleen_laden():
    """Het percentage springt tussen 99 en 100: één keer naar Alleen laden en
    daar blijven, ook in de volgende laadkwartieren."""
    st, ap = Sturing(), NepAccupilot()
    standen = []
    for i, t in enumerate(tijden(2)):
        soc = 90 + i * 0.5 if i < 20 else (100 if i % 2 else 99)
        standen.append(stand(t, letter="C", soc=soc))
    draai(st, ap, standen)
    modi = [o.modus for _, o in ap.wissels]
    assert modi == ["Snel laden", "Alleen laden"]
    assert ap.terugval == []


def test_reserve_flipt_niet_tussen_ontladen_en_nul_op_de_meter():
    st, ap = Sturing(), NepAccupilot()
    standen = []
    for i, t in enumerate(tijden(2)):
        soc = 50 - i if i < 16 else (35 if i % 2 else 36)
        standen.append(stand(t, letter="X", reeks="Ontladen", soc=soc))
    draai(st, ap, standen)
    assert [(o.modus, o.vermogen) for _, o in ap.wissels] == [
        ("Snel ontladen", -3500),
        ("Nul op de meter", None),
    ]


def test_vol_mag_weer_laden_na_flinke_daling():
    st, ap = Sturing(), NepAccupilot()
    standen = [stand(t, letter="C", soc=100) for t in tijden(0.5)]
    standen += [stand(t, letter="C", soc=90) for t in tijden(0.5, T0 + 1800)]
    draai(st, ap, standen)
    assert [o.modus for _, o in ap.wissels] == ["Alleen laden", "Snel laden"]


def test_plan_even_weg_op_de_kwartiergrens_geen_terugval():
    """Om 00:00 of bij nieuwe prijzen is het plan even weg: de laatste
    opdracht loopt door, daarna geldt meteen het nieuwe plan."""
    st, ap = Sturing(), NepAccupilot()
    standen = []
    for t in tijden(1):
        weg = T0 + 900 <= t < T0 + 900 + 120
        standen.append(stand(t, letter=None if weg else ("N" if t < T0 + 900 else "O")))
    acties = draai(st, ap, standen)
    assert ap.terugval == []
    assert not any(a and a.soort == "stop" for a in acties)
    assert [(t - T0, o.modus) for t, o in ap.wissels] == [
        (0, "Nul op de meter"),
        (1020, "Alleen ontladen"),
    ]


def test_plan_5_minuten_weg_stopt_een_keer():
    st, ap = Sturing(), NepAccupilot()
    standen = [stand(t, letter="H" if t < T0 + 600 else None) for t in tijden(1)]
    acties = draai(st, ap, standen)
    stops = [
        s.nu - T0
        for s, a in zip(standen, acties, strict=True)
        if a and a.soort == "stop"
    ]
    assert stops == [900]


def test_verouderd_plan_stopt():
    st, ap = Sturing(), NepAccupilot()
    standen = [stand(t, plan_bijgewerkt=min(t, T0 + 300) - 10) for t in tijden(1)]
    acties = draai(st, ap, standen)
    stops = [
        s.nu - T0
        for s, a in zip(standen, acties, strict=True)
        if a and a.soort == "stop"
    ]
    # Laatst bijgewerkt op 290 s: 16 minuten later (eerste stap 1260 s) stoppen.
    assert stops == [1260]


def test_externe_opdrachten_uit_en_weer_aan():
    st, ap = Sturing(), NepAccupilot()
    standen = [
        stand(t, letter="X", externe_opdrachten=not (T0 + 300 <= t < T0 + 700))
        for t in tijden(0.25)
    ]
    acties = draai(st, ap, standen)
    uit = [a for s, a in zip(standen, acties, strict=True) if not s.externe_opdrachten]
    assert uit == [None] * len(uit)
    weer = next(a for s, a in zip(standen, acties, strict=True) if s.nu == T0 + 720)
    assert weer and weer.soort == "geef"  # direct, niet pas na 5 minuten


def test_herstart_stuurt_direct():
    eerste = Sturing().stap(stand(T0 + 400, letter="C"))
    assert eerste and eerste.opdracht.modus == "Snel laden"


def test_strategie_uit_stopt_een_keer():
    st, ap = Sturing(), NepAccupilot()
    standen = [stand(t, actief=t < T0 + 600) for t in tijden(0.5)]
    acties = draai(st, ap, standen)
    assert [a.soort for a in acties if a and a.soort == "stop"] == ["stop"]
    assert ap.lopend is None


def test_mislukte_vernieuwingen_overleven():
    """Mislukt het versturen 6 minuten lang, dan loopt de opdracht nog."""
    st, ap = Sturing(), NepAccupilot()
    for t in tijden(1):
        a = st.stap(stand(t))
        if T0 + 290 <= t < T0 + 290 + 360 and a:
            st.mislukt()
            a = None
        ap.verwerk(t, a)
    assert ap.terugval == []


def test_doorlopende_dag_zonder_terugval_en_wissels_alleen_op_kwartiergrens():
    plan = "NNNNHHHHCCCCCCNNOOOOXXXXNNHHNNNN" * 3
    st, ap = Sturing(), NepAccupilot()
    standen = []
    soc = 50.0
    for t in tijden(24):
        k = int((t - T0) // 900) % len(plan)
        letter = plan[k]
        reeks = "Laden" if letter == "C" else ("Ontladen" if letter == "X" else "Geen")
        soc = min(100, soc + 0.3) if letter == "C" else max(30, soc - 0.1)
        standen.append(stand(t, letter=letter, reeks=reeks, soc=round(soc)))
    draai(st, ap, standen)
    assert ap.terugval == []
    overgangen = sum(plan[i] != plan[i - 1] for i in range(1, 96)) + 1
    veilig = sum(o.modus in ("Alleen laden", "Nul op de meter") for _, o in ap.wissels)
    assert len(ap.wissels) <= overgangen + veilig
    assert all(
        (t - T0) % 900 == 0 or o.modus in ("Alleen laden", "Nul op de meter")
        for t, o in ap.wissels
    )


def test_vol_pas_bij_laadlimiet():
    """100% maar nog geen laadlimiet (de BMS balanceert nog): door met laden.
    Pas als Accupilot 'Laadlimiet bereikt' meldt, wordt het Alleen laden."""
    st, ap = Sturing(), NepAccupilot()
    standen = [
        stand(t, letter="C", soc=100, soc_limiet=1 if t >= T0 + 600 else 0)
        for t in tijden(0.5)
    ]
    draai(st, ap, standen)
    assert [(t - T0, o.modus) for t, o in ap.wissels] == [
        (0, "Snel laden"),
        (600, "Alleen laden"),
    ]


def test_onbekende_soc_limiet_dan_het_percentage():
    st, ap = Sturing(), NepAccupilot()
    standen = [stand(t, letter="C", soc=100, soc_limiet=None) for t in tijden(0.25)]
    draai(st, ap, standen)
    assert [o.modus for _, o in ap.wissels] == ["Alleen laden"]


def test_maximum_onder_100_gewoon_het_percentage():
    """Maximum 90%: vol op 90%, de laadlimiet speelt dan geen rol."""
    st, ap = Sturing(), NepAccupilot()
    standen = [
        stand(t, letter="C", soc=85 if t < T0 + 300 else 90, max_soc=90, soc_limiet=0)
        for t in tijden(0.25)
    ]
    draai(st, ap, standen)
    assert [(t - T0, o.modus) for t, o in ap.wissels] == [
        (0, "Snel laden"),
        (300, "Alleen laden"),
    ]


def test_dagwissel_kiest_pas_na_een_minuut() -> None:
    """27 december: de eerste berekening na middernacht gaf even een fout plan."""
    st, ap = Sturing(), NepAccupilot()
    voor = [stand(T0 + t, "H") for t in range(0, 900, STAP)]
    fout = [stand(T0 + 900 + t, "N", dagwissel=True) for t in (1, 30, 59)]
    na = [stand(T0 + 960 + t, "H") for t in range(0, 840, STAP)]
    draai(st, ap, [*voor, *fout, *na])
    assert [o.modus for _, o in ap.wissels] == ["Alleen laden"]
    assert not ap.terugval


def test_dagwissel_kiest_daarna_wel_het_nieuwe_plan() -> None:
    st, ap = Sturing(), NepAccupilot()
    draai(st, ap, [stand(T0 + t, "H") for t in range(0, 900, STAP)])
    draai(st, ap, [stand(T0 + 901, "N", dagwissel=True)])
    assert ap.lopend.modus == "Alleen laden"
    draai(st, ap, [stand(T0 + 960, "N")])
    assert ap.lopend.modus == "Nul op de meter"


def test_dagwissel_vol_stopt_het_laden_wel() -> None:
    st, ap = Sturing(), NepAccupilot()
    draai(st, ap, [stand(T0 + 870, "C", soc=99)])
    assert ap.lopend.modus == "Snel laden"
    draai(st, ap, [stand(T0 + 910, "C", soc=100, dagwissel=True)])
    assert ap.lopend.modus == "Alleen laden"


def test_start_tijdens_dagwissel_wacht() -> None:
    st = Sturing()
    assert st.stap(stand(T0 + 5, "N", dagwissel=True)) is None
    assert st.stap(stand(T0 + 60, "N")).opdracht.modus == "Nul op de meter"
