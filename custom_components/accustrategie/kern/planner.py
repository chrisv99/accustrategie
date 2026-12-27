"""Planner, reeks, simulatie en gewenste modus (het planner-blok van v0.5).

Per planblok kiest de planner een van vijf acties:
  N  Nul op de meter      H  alleen laden (met zon)    O  alleen ontladen
  C  snel laden           X  snel ontladen
Een terugrekening (dynamisch programmeren) over 21 standen van de energie in
de batterij bepaalt de waarde van elke stand; daarna loopt de planner vooruit
en kiest per blok de beste actie. De berekening volgt de Jinja-template van
v0.5 tot op de volgorde van de bewerkingen, zodat de uitkomst gelijk is.
"""

from __future__ import annotations

from dataclasses import dataclass

from .hulp import rond, rond_omhoog
from .invoer import Invoer
from .prijzen import Prijzen

RESERVE = 0.05
"""Deel van de capaciteit dat snel ontladen in de batterij laat."""

VOL_MARGE = 0.5
"""Zoveel procent onder het maximum geldt de batterij al als vol."""

HERLADEN_ONDER = 5
"""Na vol pas weer snel laden als hij zoveel procent onder het maximum zit."""

MODUS_LETTER = {
    "Nul op de meter": "N",
    "Alleen slim opladen": "H",
    "Alleen slim ontladen": "O",
    "Snel opladen": "C",
    "Snel ontladen": "X",
}


@dataclass(frozen=True)
class Batterij:
    """Toestand en grenzen van de batterij. Percentages 0-100, kWh."""

    soc: float
    capaciteit: float
    min_soc: float
    max_soc: float


@dataclass(frozen=True)
class Planinstellingen:
    """Instellingen van de planner. Rendementen in %, eigen verbruik in W."""

    rend_laden: float
    rend_ontladen: float
    winstmarge: float
    slijtage: float
    eigen_verbruik: float
    planblok_min: float


@dataclass(frozen=True)
class Vermogens:
    """Vermogens in W: plafond laden en ontladen, en het vermogen in een reeks.

    `reeks` None = geen reeks (v0.5 zonder de reeks-aanvulling). `reeks` geldt
    voor laden, en ook voor ontladen zolang `reeks_ontlaad` None is (v0.5).
    """

    laad: float
    ontlaad: float
    reeks: float | None
    # Plafond in Nul op de meter, Alleen laden en Alleen ontladen. None = gelijk
    # aan laad/ontlaad (zo rekent v0.5). Bij Accupilot: max. (ont)laadvermogen.
    nom_laad: float | None = None
    nom_ontlaad: float | None = None
    reeks_ontlaad: float | None = None

    @property
    def laad_in_reeks(self) -> float:
        """Laadvermogen in een reeks, nooit meer dan bij een los interval."""
        return self.laad if self.reeks is None else min(self.laad, self.reeks)

    @property
    def ontlaad_in_reeks(self) -> float:
        """Ontlaadvermogen in een reeks, nooit meer dan bij een los interval."""
        if self.reeks is None:
            return self.ontlaad
        w = self.reeks if self.reeks_ontlaad is None else self.reeks_ontlaad
        return min(self.ontlaad, w)


@dataclass(frozen=True)
class Regelgrenzen:
    """Start- en stopgrenzen van Nul op de meter in Accupilot (W).

    Een kwartier telt zonne-overschot alleen als laadbaar als het gemiddelde
    overschot boven *laden starten bij* ligt; de batterij laadt dan het
    overschot min de oplaadmarge. Ontladen gebeurt alleen als de gemiddelde
    vraag boven *ontladen starten bij* ligt; de batterij levert dan de vraag
    plus de ontlaadmarge (die marge gaat het net op). Voor het lopende kwartier
    telt wat de batterij nu doet: laadt of ontlaadt hij al, dan gelden de
    stopgrenzen in plaats van de startgrenzen.
    """

    laden_starten_bij: float
    laden_stoppen_onder: float
    oplaadmarge: float
    ontladen_starten_bij: float
    ontladen_stoppen_onder: float
    ontlaadmarge: float
    richting_nu: int = 0  # +1 laadt nu, -1 ontlaadt nu, 0 staat stil


def is_vol_geweest(vorige: bool, soc: float, max_soc: float) -> bool:
    """Vol geweest en sindsdien niet onder de herlaadgrens gezakt?"""
    if soc >= max_soc - VOL_MARGE:
        return True
    return vorige and soc >= max_soc - HERLADEN_ONDER


def _grenzen(
    g: Regelgrenzen, R: float, sur: float, dt: float, lopend: bool
) -> tuple[float, float, float]:
    """(dekbare vraag, laadbaar overschot, ontlaadmarge) in kWh."""
    if dt <= 0:
        return 0, 0, 0
    vraag_w = R / dt * 1000
    over_w = sur / dt * 1000
    r = g.richting_nu if lopend else 0
    if r < 0:
        ontladen = vraag_w + g.ontlaadmarge >= g.ontladen_stoppen_onder
    else:
        ontladen = vraag_w > g.ontladen_starten_bij
    if r > 0:
        laden = over_w - g.oplaadmarge >= g.laden_stoppen_onder
    else:
        laden = over_w > g.laden_starten_bij
    D = R if ontladen else 0
    M = g.ontlaadmarge * dt / 1000 if ontladen else 0
    Z = max(sur - g.oplaadmarge * dt / 1000, 0) if laden else 0
    return D, Z, M


@dataclass(frozen=True)
class Simulatie:
    """Verwacht verloop per interval; voorbije intervallen None of 0."""

    soc_start: float
    reeks: list[bool]
    soc: list[float | None]
    laden_net: list[float]
    laden_zon: list[float]
    ontladen_huis: list[float]
    ontladen_net: list[float]

    @property
    def staat(self) -> int | None:
        """Het eerste verwachte percentage, afgerond (toestand van de sensor)."""
        s = [x for x in self.soc if x is not None]
        return rond(s[0]) if s else None


@dataclass(frozen=True)
class Planuitkomst:
    """Alles wat het planner-blok uitrekent."""

    planblok: int | None
    plan: str | None
    reeks: str
    simulatie: Simulatie | None
    gewenste_modus: str | None


def rest_van_interval(prijzen: Prijzen, nu: float) -> float:
    """Deel van het lopende interval dat nog over is (0-1), per hele minuut."""
    i = prijzen.kwartier_nu
    if i is None:
        return 1
    sl = prijzen.interval_s
    over = rond_omhoog((prijzen.start + (i + 1) * sl - nu) / 60)
    return min(max(over * 60 / sl, 0), 1)


def begin_planblok(prijzen: Prijzen, planblok_min: float) -> int | None:
    """Tijdstempel van het begin van het huidige planblok."""
    if prijzen.kwartier_nu is None:
        return None
    m = max(rond(planblok_min / 15), 1) * 15
    s = m * 60
    return int(prijzen.start + ((prijzen.kwartier_nu * prijzen.interval_s) // s) * s)


def plan_maken(
    prijzen: Prijzen,
    invoer: Invoer,
    bat: Batterij,
    inst: Planinstellingen,
    vm: Vermogens,
    blok: int,
    rest: float,
    vorige_modus: str | None,
    g: Regelgrenzen | None = None,
) -> str:
    """Het plan: één letter per interval, '.' voor voorbije intervallen.

    `vorige_modus` is de gewenste modus van de vorige berekening (voor het
    gladstrijken van het lopende blok). Geeft 'onbekend' als het niet kan.
    """
    imp, exl = prijzen.importprijs, prijzen.exportprijs
    t0, slot_s = prijzen.start, prijzen.interval_s
    kw = prijzen.kwartier_nu
    n = len(imp)
    sl = invoer.verbruik[:n]
    spv = invoer.zon[:n]
    eta_l = inst.rend_laden / 100
    eta_o = inst.rend_ontladen / 100
    marge = inst.winstmarge
    wear = inst.slijtage
    rust = inst.eigen_verbruik / 1000
    pmax = vm.laad_in_reeks / 1000
    pout = vm.ontlaad_in_reeks / 1000
    plN = (vm.nom_laad if vm.nom_laad is not None else vm.laad) / 1000
    poN = (vm.nom_ontlaad if vm.nom_ontlaad is not None else vm.ontlaad) / 1000
    cap = bat.capaciteit
    minsoc, maxsoc, soc = bat.min_soc, bat.max_soc, bat.soc
    blokf = float(blok)
    bmin = max(rond(inst.planblok_min / 15), 1) * 15
    U = cap * (maxsoc - minsoc) / 100
    xr = cap * RESERVE
    if (
        invoer.start != t0
        or invoer.interval_s != slot_s
        or len(sl) != n
        or len(spv) != n
        or n < 4
        or U <= 0.1
        or kw is None
    ):
        return "onbekend"
    e0 = min(cap * (soc - minsoc) / 100, U)
    bs = max(int(rond(bmin * 60 / slot_s)), 1)
    nb = (n + bs - 1) // bs
    hnow = min(max(int((blokf - t0) // (bs * slot_s)), 0), nb - 1)
    lo = min(e0, 0) - rust * ((n - kw - 1 + rest) * slot_s / 3600)
    step = (U - lo) / 20

    hp: list[float] = []
    hk: list[float] = []
    hl: list[float] = []
    pvh: list[float] = []
    dtb: list[float] = []
    hd: list[float] = []  # met grenzen: dekbare vraag per blok
    hz: list[float] = []  # laadbaar zonne-overschot
    hm: list[float] = []  # ontlaadmarge
    for b in range(nb):
        a = b * bs
        z = min(a + bs, n)
        w = ip = ep = l_ = pv = 0
        sd = sz = sm = 0.0
        for q in range(a, z):
            wq = 0 if q < kw else (rest if q == kw else 1)
            w = w + wq
            ip = ip + imp[q] * wq
            ep = ep + exl[q] * wq
            l_ = l_ + sl[q] * wq
            pv = pv + spv[q] * wq
            if g is not None and wq > 0:
                Lq, pq = sl[q] * wq, spv[q] * wq
                d_, z_, m_ = _grenzen(
                    g, Lq - min(Lq, pq), pq - min(Lq, pq), wq * slot_s / 3600, q == kw
                )
                sd, sz, sm = sd + d_, sz + z_, sm + m_
        hd.append(sd)
        hz.append(sz)
        hm.append(sm)
        if w > 0:
            hp.append(ip / w)
            hk.append(ep / w)
        else:
            hp.append(sum(imp[a:z]) / (z - a))
            hk.append(sum(exl[a:z]) / (z - a))
        hl.append(l_)
        pvh.append(pv)
        dtb.append(w * slot_s / 3600)

    fut = hp[hnow:]
    vT = max(eta_o * (sum(fut) / len(fut)) - wear * eta_o, 0) * 0.9

    def plek(e2: float) -> tuple[float, int]:
        """Plaats van een stand in het rooster: (fractie, ondergrens)."""
        fi = min(max((e2 - lo) / step, 0), 20)
        return fi, min(int(fi), 19)

    # Terugrekening. De volgorde van de bewerkingen volgt v0.5 precies.
    VV: list[list[float]] = [[(lo + i * step) * vT for i in range(21)]]
    for t in range(nb - 1, hnow - 1, -1):
        p, k, Lh, pvx = hp[t], hk[t], hl[t], pvh[t]
        cL = plN * dtb[t]
        cO = poN * dtb[t] / eta_o
        ed = rust * dtb[t]
        dr = min(Lh, pvx)
        R = Lh - dr
        sur = pvx - dr
        D, Z, M = (R, sur, 0) if g is None else (min(hd[t], R), min(hz[t], sur), hm[t])
        Vn = VV[0]
        Vc: list[float] = []
        for ei in range(21):
            en = lo + ei * step
            oN = min(D / eta_o, max(en, 0), cO)
            mN = M if oN > 0 else 0
            sN = min(Z, (U - en + oN) / eta_l, cL)
            fi = min(max((en - oN - mN / eta_o + sN * eta_l - ed - lo) / step, 0), 20)
            ii = min(int(fi), 19)
            best = (
                -(R - oN * eta_o) * p
                + (sur - sN) * k
                - wear * oN * eta_o
                + mN * k
                + Vn[ii] * (1 - (fi - ii))
                + Vn[ii + 1] * (fi - ii)
            )
            sH = min(Z, (U - en) / eta_l, cL)
            fi = min(max((en + sH * eta_l - ed - lo) / step, 0), 20)
            ii = min(int(fi), 19)
            q = (
                -R * p
                + (sur - sH) * k
                + Vn[ii] * (1 - (fi - ii))
                + Vn[ii + 1] * (fi - ii)
            )
            if q > best:
                best = q
            fi = min(max((en - oN - mN / eta_o - ed - lo) / step, 0), 20)
            ii = min(int(fi), 19)
            q = (
                -(R - oN * eta_o) * p
                + sur * k
                - wear * oN * eta_o
                + mN * k
                + Vn[ii] * (1 - (fi - ii))
                + Vn[ii + 1] * (fi - ii)
            )
            if q > best:
                best = q
            tC = min(pmax * dtb[t], (U - en) / eta_l)
            fC = min(sur, tC)
            fi = min(max((en + tC * eta_l - ed - lo) / step, 0), 20)
            ii = min(int(fi), 19)
            q = (
                -(tC - fC) * p
                - R * p
                + (sur - fC) * k
                - marge * tC * eta_l
                + Vn[ii] * (1 - (fi - ii))
                + Vn[ii + 1] * (fi - ii)
            )
            if tC * eta_l > ed + 0.02 and q > best:
                best = q
            if en > xr + 0.02:
                oX = min(pout * dtb[t] / eta_o, en - xr)
                dX = oX * eta_o
                tl = min(R, dX)
                fi = min(max((en - oX - ed - lo) / step, 0), 20)
                ii = min(int(fi), 19)
                q = (
                    -(R - tl) * p
                    + (dX - tl + sur) * k
                    - wear * dX
                    + Vn[ii] * (1 - (fi - ii))
                    + Vn[ii + 1] * (fi - ii)
                )
                if q > best:
                    best = q
            Vc.append(best)
        VV = [Vc, *VV]

    # Vooruit: per blok de beste actie vanaf de huidige stand.
    out: list[str] = []
    en_nu = e0
    for t in range(nb):
        if t < hnow:
            out.append("." * bs)
            continue
        p, k, Lh, pvx = hp[t], hk[t], hl[t], pvh[t]
        cL = plN * dtb[t]
        cO = poN * dtb[t] / eta_o
        ed = rust * dtb[t]
        dr = min(Lh, pvx)
        R = Lh - dr
        sur = pvx - dr
        D, Z, M = (R, sur, 0) if g is None else (min(hd[t], R), min(hz[t], sur), hm[t])
        Vn = VV[t - hnow + 1]
        en = en_nu
        oN = min(D / eta_o, max(en, 0), cO)
        mN = M if oN > 0 else 0
        sN = min(Z, (U - en + oN) / eta_l, cL)
        e2N = en - oN - mN / eta_o + sN * eta_l - ed
        fi, ii = plek(e2N)
        qN = (
            -(R - oN * eta_o) * p
            + (sur - sN) * k
            - wear * oN * eta_o
            + mN * k
            + Vn[ii] * (1 - (fi - ii))
            + Vn[ii + 1] * (fi - ii)
        )
        sH = min(Z, (U - en) / eta_l, cL)
        e2H = en + sH * eta_l - ed
        fi, ii = plek(e2H)
        qH = -R * p + (sur - sH) * k + Vn[ii] * (1 - (fi - ii)) + Vn[ii + 1] * (fi - ii)
        e2O = en - oN - mN / eta_o - ed
        fi, ii = plek(e2O)
        qO = (
            -(R - oN * eta_o) * p
            + sur * k
            - wear * oN * eta_o
            + mN * k
            + Vn[ii] * (1 - (fi - ii))
            + Vn[ii + 1] * (fi - ii)
        )
        tC = min(pmax * dtb[t], (U - en) / eta_l)
        fC = min(sur, tC)
        e2C = en + tC * eta_l - ed
        fi, ii = plek(e2C)
        qC = (
            (
                -(tC - fC) * p
                - R * p
                + (sur - fC) * k
                - marge * tC * eta_l
                + Vn[ii] * (1 - (fi - ii))
                + Vn[ii + 1] * (fi - ii)
            )
            if tC * eta_l > ed + 0.02
            else -999
        )
        oX = min(pout * dtb[t] / eta_o, max(en - xr, 0))
        dX = oX * eta_o
        tl = min(R, dX)
        e2X = en - oX - ed
        fi, ii = plek(e2X)
        qX = (
            (
                -(R - tl) * p
                + (dX - tl + sur) * k
                - wear * dX
                + Vn[ii] * (1 - (fi - ii))
                + Vn[ii + 1] * (fi - ii)
            )
            if en > xr + 0.02
            else -999
        )
        bm, bq, be = "N", qN, e2N
        if qH > bq + 0.0006:
            bm, bq, be = "H", qH, e2H
        if qO > bq + 0.0006:
            bm, bq, be = "O", qO, e2O
        if qC > bq + 0.0002:
            bm, bq, be = "C", qC, e2C
        if qX > bq + 0.0005:
            bm, bq, be = "X", qX, e2X
        # Gelijkspel Nul op de meter / bewaren: bewaren als stroom nu goedkoper
        # is dan de marginale waarde van een kWh in de batterij later.
        if bm == "N" and en > 0.02 and qH >= qN - 0.0006:
            i0 = min(int(max(e2H - lo, 0) / step), 19)
            mv = (Vn[i0 + 1] - Vn[i0]) / step
            if (p - wear) * eta_o < mv:
                bm, bq, be = "H", qH, e2H
        out.append(bm * bs)
        en_nu = max(be, -cap * minsoc / 100)

    # Losse blokken gladstrijken (alleen bij blokken van 30 minuten of korter).
    actief = MODUS_LETTER.get(vorige_modus or "")
    kort = bs * slot_s <= 1800
    if kort and hnow + 1 < nb and actief in ("N", "H", "O"):
        rb, mb = out[hnow + 1][0], out[hnow][0]
        if rb == actief and mb != actief and mb in ("N", "H", "O"):
            out[hnow] = actief * bs
    for t in range(hnow + 1, nb - 1) if kort else ():
        lb, rb, mb = out[t - 1][0], out[t + 1][0], out[t][0]
        if lb == rb and mb != lb and mb in ("N", "H", "O") and lb in ("N", "H", "O"):
            out[t] = lb * bs
    return "".join(out)[:n]


def reeks_nu(
    plan: str | None, kw: int | None, vm: Vermogens, vorige: str | None
) -> str:
    """'Laden', 'Ontladen' of 'Geen': hoort het huidige interval bij een reeks?

    Een reeks is minstens twee intervallen C of X achter elkaar. Voorbije
    intervallen staan als '.' in het plan, daarom telt ook de vorige waarde.
    """
    p = plan if isinstance(plan, str) else "unavailable"
    if vm.reeks is None:
        return "Geen"
    if kw is None or p in ("unknown", "unavailable", "onbekend", ""):
        return "Geen"
    ch = p[kw] if kw < len(p) else "."
    nx = p[kw + 1] if kw + 1 < len(p) else "."
    pv = p[kw - 1] if kw > 0 else "."
    lbl = {"C": "Laden", "X": "Ontladen"}
    if ch in lbl and (nx == ch or pv == ch or vorige == lbl[ch]):
        return lbl[ch]
    return "Geen"


def simuleren(
    plan: str | None,
    prijzen: Prijzen,
    invoer: Invoer,
    bat: Batterij,
    inst: Planinstellingen,
    vm: Vermogens,
    rest: float,
    reeks: str,
    g: Regelgrenzen | None = None,
) -> Simulatie | None:
    """Verwacht verloop van de batterij als het plan wordt gevolgd."""
    n = len(prijzen.importprijs)
    dp = plan if isinstance(plan, str) else ""
    zn = invoer.zon[:n]
    vb = invoer.verbruik[:n]
    kw = prijzen.kwartier_nu
    if not (
        n >= 4
        and len(dp) == n
        and len(zn) == n
        and len(vb) == n
        and invoer.start == prijzen.start
        and invoer.interval_s == prijzen.interval_s
    ):
        return None
    dt = prijzen.interval_s / 3600
    ed = inst.eigen_verbruik / 1000 * dt
    eta_l = inst.rend_laden / 100
    eta_o = inst.rend_ontladen / 100
    pmax = vm.laad / 1000
    pout = vm.ontlaad / 1000
    cap = bat.capaciteit
    minsoc, maxsoc, soc = bat.min_soc, bat.max_soc, bat.soc
    U = cap * (maxsoc - minsoc) / 100
    xr = cap * RESERVE
    e0 = min(cap * (soc - minsoc) / 100, U)
    pms = pmax * dt
    pos = pout * dt
    pmsR = vm.laad_in_reeks / 1000 * dt
    posR = vm.ontlaad_in_reeks / 1000 * dt
    pmsN = (vm.nom_laad / 1000 * dt) if vm.nom_laad is not None else pms
    posN = (vm.nom_ontlaad / 1000 * dt) if vm.nom_ontlaad is not None else pos
    en_nu = e0
    rk: list[bool] = []
    socs: list[float | None] = []
    gcs: list[float] = []
    scs: list[float] = []
    uds: list[float] = []
    xds: list[float] = []
    for t in range(n):
        m = dp[t]
        if m == "." or (kw is not None and t < kw):
            rk.append(False)
            socs.append(None)
            gcs.append(0)
            scs.append(0)
            uds.append(0)
            xds.append(0)
            continue
        f = rest if t == kw else 1
        Lh = vb[t] * f
        pvx = zn[t] * f
        dr = min(Lh, pvx)
        R = Lh - dr
        sur = pvx - dr
        D, Z, M = (R, sur, 0) if g is None else _grenzen(g, R, sur, f * dt, t == kw)
        en = en_nu
        inr = vm.reeks is not None and (
            (t > 0 and dp[t - 1] == m)
            or (t + 1 < n and dp[t + 1] == m)
            or (
                (t == 0 or dp[t - 1] == ".")
                and reeks == ("Laden" if m == "C" else "Ontladen")
            )
        )
        if m == "H":
            sH = min(Z, (U - en) / eta_l, pmsN * f)
            e2, gc, sc, ud, xd = en + sH * eta_l, 0, sH, 0, 0
        elif m == "C":
            tC = min((pmsR if inr else pms) * f, (U - en) / eta_l)
            fC = min(sur, tC)
            e2, gc, sc, ud, xd = en + tC * eta_l, tC - fC, fC, 0, 0
        elif m == "O":
            oO = min(D / eta_o, max(en, 0), posN * f / eta_o)
            mO = M if oO > 0 else 0
            e2, gc, sc, ud, xd = en - oO - mO / eta_o, 0, 0, oO * eta_o, mO
        elif m == "X":
            oX = min((posR if inr else pos) * f / eta_o, max(en - xr, 0))
            dX = oX * eta_o
            tl = min(R, dX)
            e2, gc, sc, ud, xd = en - oX, 0, 0, tl, dX - tl
        else:
            oN = min(D / eta_o, max(en, 0), posN * f / eta_o)
            mN = M if oN > 0 else 0
            sN = min(Z, (U - en + oN) / eta_l, pmsN * f)
            e2 = en - oN - mN / eta_o + sN * eta_l
            gc, sc, ud, xd = 0, sN, oN * eta_o, mN
        rk.append(bool(inr) and m in ("C", "X"))
        en_nu = min(max(e2 - ed * f, -cap * minsoc / 100), U)
        socs.append(rond(minsoc + en_nu / cap * 100, 3))
        gcs.append(rond(gc, 5))
        scs.append(rond(sc, 5))
        uds.append(rond(ud, 5))
        xds.append(rond(xd, 5))
    return Simulatie(
        soc_start=rond(minsoc + e0 / cap * 100, 3),
        reeks=rk,
        soc=socs,
        laden_net=gcs,
        laden_zon=scs,
        ontladen_huis=uds,
        ontladen_net=xds,
    )


def _laden_na_vol(plan: str, sim: Simulatie, bat: Batterij, vol: bool) -> int | None:
    """Het eerste kwartier snel laden na vol en boven de herlaadgrens.

    Dit kijkt naar het verwachte verloop, niet naar de tussenstand van de
    planner: die rekent een los kwartier met het lagere reeksvermogen en denkt
    daardoor soms dat er nog een kwartier nodig is.
    """
    soc = sim.soc_start
    for t, na in enumerate(sim.soc):
        if na is None:
            continue
        vol = is_vol_geweest(vol, soc, bat.max_soc)
        if plan[t] == "C" and vol:
            return t
        soc = na
    return None


def gewenste_modus(plan: str | None, prijzen: Prijzen, bat: Batterij) -> str:
    """De modus die nu bij het plan hoort (sensor Gewenste modus van v0.5)."""
    p = plan if isinstance(plan, str) else "unavailable"
    n = len(prijzen.importprijs)
    kw = prijzen.kwartier_nu
    if p in ("unknown", "unavailable", "onbekend", "") or len(p) != n:
        return "onbekend"
    ch = p[kw] if (kw is not None and kw < len(p)) else "."
    if ch == "C":
        return "Alleen slim opladen" if bat.soc >= bat.max_soc - 0.5 else "Snel opladen"
    if ch == "X":
        if bat.soc > bat.min_soc + RESERVE * 100:
            return "Snel ontladen"
        return "Nul op de meter"
    if ch == "H":
        return "Alleen slim opladen"
    if ch == "O":
        return "Alleen slim ontladen"
    return "Nul op de meter"


def bereken(
    prijzen: Prijzen | None,
    invoer: Invoer | None,
    bat: Batterij | None,
    inst: Planinstellingen | None,
    vm: Vermogens | None,
    nu: float,
    vorige_modus: str | None,
    vorige_reeks: str | None,
    g: Regelgrenzen | None = None,
    vol_geweest: bool | None = None,
) -> Planuitkomst:
    """Het hele planner-blok: planblok, plan, reeks, simulatie, gewenste modus.

    Ontbreekt iets, dan is het plan None (sensor niet beschikbaar), net als in
    v0.5: geen stille terugvalwaarden.

    `vol_geweest`: na vol geen snel laden tot de batterij onder de herlaadgrens
    zit; die kwartieren worden Alleen laden, dus zon mag altijd. None = zonder
    die regel (v0.5).
    """
    blok = (
        begin_planblok(prijzen, inst.planblok_min)
        if prijzen is not None and inst is not None
        else None
    )
    plan: str | None = None
    sim: Simulatie | None = None
    reeks = "Geen"
    if (
        prijzen is not None
        and invoer is not None
        and bat is not None
        and inst is not None
        and vm is not None
        and blok is not None
    ):
        rest = rest_van_interval(prijzen, nu)
        plan = plan_maken(prijzen, invoer, bat, inst, vm, blok, rest, vorige_modus, g)
        while True:
            reeks = reeks_nu(plan, prijzen.kwartier_nu, vm, vorige_reeks)
            sim = simuleren(plan, prijzen, invoer, bat, inst, vm, rest, reeks, g)
            if vol_geweest is None or sim is None:
                break
            t = _laden_na_vol(plan, sim, bat, vol_geweest)
            if t is None:
                break
            plan = plan[:t] + "H" + plan[t + 1 :]
    elif vm is not None and prijzen is not None:
        reeks = reeks_nu(None, prijzen.kwartier_nu, vm, vorige_reeks)
    modus = gewenste_modus(plan, prijzen, bat) if prijzen and bat else None
    return Planuitkomst(
        planblok=blok, plan=plan, reeks=reeks, simulatie=sim, gewenste_modus=modus
    )


__all__ = [
    "RESERVE",
    "Batterij",
    "Planinstellingen",
    "Planuitkomst",
    "Regelgrenzen",
    "Simulatie",
    "Vermogens",
    "bereken",
    "is_vol_geweest",
]
