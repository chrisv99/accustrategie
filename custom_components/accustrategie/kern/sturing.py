"""Wanneer welke opdracht naar Accupilot gaat: naadloos en zonder geflipper.

Accupilot vervangt een lopende opdracht direct door een nieuwe; alleen als een
opdracht afloopt of wordt gestopt, valt hij terug op de modus die de gebruiker
zelf koos. De regels hieronder zorgen dat dat alleen gebeurt als het moet.

1. Eén besluit per kwartier. Bij het begin van een kwartier kiest de sturing
   de opdracht en houdt die het hele kwartier vast. Een herberekening midden in
   het kwartier (nieuw percentage, nieuwe prijzen) verandert de opdracht niet;
   het nieuwe plan geldt vanaf het volgende kwartier.
2. Drie uitzonderingen, alleen in één richting:
   - snel laden of een laadreeks en de accu is vol: Alleen laden. Vol is het
     maximale percentage. Alleen bij een maximum van 100% wacht de sturing tot
     Accupilot 'Laadlimiet bereikt' meldt (SOC-limiet 1), zodat de accu af en
     toe echt helemaal vol laadt;
   - snel ontladen of een ontlaadreeks en de accu zit op de reserve:
     Nul op de meter;
   - het maximum van de batterij wordt lager dan de lopende opdracht: dezelfde
     opdracht met dat lagere vermogen.
   Vol en reserve blijven zo zolang het plan blijft laden of ontladen, ook in
   de volgende kwartieren. Zakt een volle accu meer dan 3 procent, dan mag laden weer.
3. Vernieuwen: elke 5 minuten dezelfde opdracht met een duur van 12 minuten,
   en direct bij een nieuwe opdracht. Zo loopt een opdracht nooit af, ook niet
   als een vernieuwing een keer mislukt.
4. Valt het plan even weg (herberekening, Nordpool nog niet bijgewerkt), dan
   blijft de laatste opdracht lopen zonder vernieuwing. Pas na 5 minuten zonder
   plan, of als het plan 16 minuten niet is bijgewerkt, stopt de sturing de
   opdracht: dan geldt de eigen modus van de gebruiker.
   De eerste minuut na middernacht kiest de sturing nog niet: prijzen en
   zonvoorspelling schuiven dan niet precies tegelijk een dag op. De lopende
   opdracht gaat door en regel 2 blijft gelden.
5. Externe opdrachten uit: niets sturen. Weer aan, Strategie actief aan of
   een herstart: direct de opdracht van het plan sturen.
6. Strategie actief uit: één keer stoppen, daarna niets meer.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .opdracht import Opdracht, opdracht_voor
from .planner import RESERVE, Vermogens

DUUR_MIN = 12
VERNIEUWEN_S = 300
PLAN_WEG_S = 300
PLAN_OUD_S = 960
VOL_LOS_PROCENT = 3


@dataclass(frozen=True)
class Stand:
    """Wat de sturing op één moment weet."""

    nu: float
    actief: bool  # Strategie actief
    externe_opdrachten: bool  # schakelaar in Accupilot
    letter: str | None  # planletter van het huidige kwartier; None = geen plan
    reeks: str  # 'Laden', 'Ontladen' of 'Geen'
    kwartier: int | None  # begin van het huidige kwartier (tijdstempel)
    plan_bijgewerkt: float | None  # wanneer het plan het laatst is berekend
    soc: float
    min_soc: float
    max_soc: float
    vm: Vermogens
    snel_laadvermogen: float
    snel_ontlaadvermogen: float
    # SOC-limiet van Accupilot: 0 normaal, 1 laadlimiet, 2 ontlaadlimiet;
    # None = onbekend (dan geldt alleen het percentage).
    soc_limiet: int | None = None
    dagwissel: bool = False  # eerste minuut na middernacht: nog niet kiezen


@dataclass(frozen=True)
class Actie:
    """Wat er nu naar Accupilot moet. `opdracht` None bij stoppen."""

    soort: str  # 'geef' of 'stop'
    opdracht: Opdracht | None = None
    duur_min: int = DUUR_MIN


class Sturing:
    """Houdt bij wat er gestuurd is en beslist wat er nu moet."""

    def __init__(self) -> None:
        self.lopend: Opdracht | None = None  # wat Accupilot nu van ons doet
        self._verzonden: float | None = None
        self._kwartier: int | None = None
        self._besluit: Opdracht | None = None
        self._vol = False
        self._reserve = False
        self._weg_sinds: float | None = None
        self._was_actief = False

    def mislukt(self) -> None:
        """Het versturen lukte niet: de volgende stap probeert het opnieuw."""
        self._verzonden = None

    def stap(self, s: Stand) -> Actie | None:
        if not s.actief:
            self._kwartier = self._besluit = None
            if self._was_actief:
                self._was_actief = False
                self.lopend = None
                return Actie("stop")
            return None
        self._was_actief = True
        if not s.externe_opdrachten:
            # Accupilot negeert ons nu; zodra het weer mag, direct sturen.
            self.lopend = self._besluit = self._kwartier = None
            return None

        weg = s.letter is None or s.kwartier is None or s.plan_bijgewerkt is None
        if weg:
            if self._weg_sinds is None:
                self._weg_sinds = s.nu
            if s.nu - self._weg_sinds >= PLAN_WEG_S:
                return self._stop()
            return None
        self._weg_sinds = None
        if s.nu - s.plan_bijgewerkt >= PLAN_OUD_S:
            return self._stop()

        if s.kwartier != self._kwartier and not s.dagwissel:
            self._kwartier = s.kwartier
            self._besluit = self._kies(s)
        else:
            self._besluit = self._veiligheid(s, self._besluit)
        if self._besluit is None:
            return None
        nieuw = self._besluit != self.lopend
        if nieuw or self._verzonden is None or s.nu - self._verzonden >= VERNIEUWEN_S:
            self.lopend = self._besluit
            self._verzonden = s.nu
            return Actie("geef", self._besluit)
        return None

    def _stop(self) -> Actie | None:
        self._kwartier = self._besluit = None
        if self.lopend is None:
            return None
        self.lopend = None
        self._verzonden = None
        return Actie("stop")

    # ── Keuze ──────────────────────────────────────────────────────────────

    def _kies(self, s: Stand) -> Opdracht | None:
        """De opdracht voor een nieuw kwartier, met vasthouden van vol/reserve."""
        if s.letter != "C":
            self._vol = False
        if s.letter != "X":
            self._reserve = False
        if self._vol and s.soc < s.max_soc - VOL_LOS_PROCENT:
            self._vol = False
        if s.letter == "C" and (self._vol or _vol(s)):
            self._vol = True
            gewenst = "Alleen slim opladen"
        elif s.letter == "X" and (self._reserve or s.soc <= s.min_soc + RESERVE * 100):
            self._reserve = True
            gewenst = "Nul op de meter"
        else:
            gewenst = {
                "C": "Snel opladen",
                "X": "Snel ontladen",
                "H": "Alleen slim opladen",
                "O": "Alleen slim ontladen",
            }.get(s.letter or "", "Nul op de meter")
        return opdracht_voor(
            gewenst, s.reeks, s.vm, s.snel_laadvermogen, s.snel_ontlaadvermogen
        )

    def _veiligheid(self, s: Stand, huidig: Opdracht | None) -> Opdracht | None:
        """Binnen een kwartier: alleen van laden naar vol, of ontladen naar reserve."""
        if huidig is None:
            return None
        laadt = huidig.modus == "Snel laden"
        ontlaadt = huidig.modus == "Snel ontladen"
        if laadt and _vol(s):
            self._vol = True
            return opdracht_voor("Alleen slim opladen", "Geen", s.vm, 0, 0)
        if ontlaadt and s.soc <= s.min_soc + RESERVE * 100:
            self._reserve = True
            return opdracht_voor("Nul op de meter", "Geen", s.vm, 0, 0)
        if laadt or ontlaadt:
            grens = s.vm.nom_laad if laadt else s.vm.nom_ontlaad
            snel = s.snel_laadvermogen if laadt else s.snel_ontlaadvermogen
            nu = snel if huidig.vermogen is None else abs(huidig.vermogen)
            if grens is not None and grens < nu:
                w = int(grens)
                return replace(
                    huidig,
                    vermogen=w if laadt else -w,
                    reden=f"{'laden' if laadt else 'ontladen'} met maximum van {w} W",
                )
        return huidig


def _vol(s: Stand) -> bool:
    """Is de accu vol? Op het maximum; bij 100% pas met de laadlimiet."""
    if s.soc_limiet == 1:
        return True
    if s.soc < s.max_soc - 0.5:
        return False
    return not (s.max_soc >= 100 and s.soc_limiet == 0)
