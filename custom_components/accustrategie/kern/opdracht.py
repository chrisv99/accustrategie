"""Van gewenste modus naar een opdracht voor Accupilot.

  Nul op de meter       -> Nul op de meter
  Alleen slim opladen   -> Alleen laden
  Alleen slim ontladen  -> Alleen ontladen
  Snel opladen          -> Snel laden
  Snel ontladen         -> Snel ontladen

Het planvermogen gaat mee als `vermogen`; Accupilot neemt het laagste van dat
en zijn eigen snelle vermogen. Een los kwartier op vol vermogen gaat zonder. In
een reeks geldt het reeksvermogen; laden en ontladen hebben elk hun eigen.
"""

from __future__ import annotations

from dataclasses import dataclass

from .planner import Vermogens

NAAR_ACCUPILOT = {
    "Nul op de meter": "Nul op de meter",
    "Alleen slim opladen": "Alleen laden",
    "Alleen slim ontladen": "Alleen ontladen",
    "Snel opladen": "Snel laden",
    "Snel ontladen": "Snel ontladen",
}


@dataclass(frozen=True)
class Opdracht:
    """Een opdracht voor accupilot.geef_opdracht (zonder duur)."""

    modus: str
    vermogen: int | None
    reden: str
    in_reeks: bool = False


def effectief(
    vm: Vermogens, reeks: str, lopend: Opdracht | None, laden: bool
) -> tuple[int, str]:
    """Het vermogen dat nu geldt voor laden of ontladen, en waarom.

    Een lopende opdracht gaat voor: die staat het hele kwartier vast, ook als
    een instelling of het plan intussen wijzigt. Alleen een lager maximum van
    de batterij werkt meteen door.
    """
    richting = 1 if laden else -1
    if lopend is not None:
        w = (lopend.vermogen or 0) * richting
        in_reeks = lopend.in_reeks and w > 0
        if w > 0:
            grens = vm.nom_laad if laden else vm.nom_ontlaad
            w = w if grens is None else int(min(w, grens))
            return w, "Reeks" if in_reeks else "Los kwartier"
    else:
        in_reeks = reeks == ("Laden" if laden else "Ontladen")
    if in_reeks:
        return int(vm.laad_in_reeks if laden else vm.ontlaad_in_reeks), "Reeks"
    return int(vm.laad if laden else vm.ontlaad), "Los kwartier"


def opdracht_voor(
    gewenste_modus: str | None,
    reeks: str,
    vm: Vermogens,
    snel_laadvermogen: float,
    snel_ontlaadvermogen: float,
) -> Opdracht | None:
    """De opdracht die bij de gewenste modus hoort; None = niets te sturen.

    `snel_laadvermogen` en `snel_ontlaadvermogen` zijn de instellingen van
    Accupilot; `vm` zijn de vermogens waarmee de planner rekende.
    """
    modus = NAAR_ACCUPILOT.get(gewenste_modus or "")
    if modus is None:
        return None
    if modus == "Snel laden":
        if reeks == "Laden" and vm.reeks is not None:
            w = int(vm.laad_in_reeks)
            return Opdracht(modus, w, f"reeks laden met {w} W", True)
        w = int(vm.laad)
        return Opdracht(
            modus, w if w < snel_laadvermogen else None, "los kwartier snel laden"
        )
    if modus == "Snel ontladen":
        if reeks == "Ontladen" and vm.reeks is not None:
            w = int(vm.ontlaad_in_reeks)
            return Opdracht(modus, -w, f"reeks ontladen met {w} W", True)
        w = int(vm.ontlaad)
        return Opdracht(
            modus,
            -w if w < snel_ontlaadvermogen else None,
            "los kwartier snel ontladen",
        )
    return Opdracht(modus, None, f"plan: {gewenste_modus}")
