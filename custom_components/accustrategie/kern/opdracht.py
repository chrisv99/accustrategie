"""Van gewenste modus naar een opdracht voor Accupilot.

  Nul op de meter       -> Nul op de meter
  Alleen slim opladen   -> Alleen laden
  Alleen slim ontladen  -> Alleen ontladen
  Snel opladen          -> Snel laden, of Handmatig +reeksvermogen in een reeks
  Snel ontladen         -> Snel ontladen, of Handmatig -reeksvermogen in een reeks

Een los kwartier gebruikt het snelle vermogen van Accupilot. Is het
planvermogen lager, dan gaat dat mee als `vermogen` (Accupilot neemt dan het
laagste). In een reeks gaat de opdracht via Handmatig met het reeksvermogen.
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
            w = int(min(vm.laad, vm.reeks))
            return Opdracht("Handmatig", w, f"reeks laden met {w} W")
        w = int(vm.laad)
        return Opdracht(
            modus, w if w < snel_laadvermogen else None, "los kwartier snel laden"
        )
    if modus == "Snel ontladen":
        if reeks == "Ontladen" and vm.reeks is not None:
            w = int(min(vm.ontlaad, vm.reeks))
            return Opdracht("Handmatig", -w, f"reeks ontladen met {w} W")
        w = int(vm.ontlaad)
        return Opdracht(
            modus,
            -w if w < snel_ontlaadvermogen else None,
            "los kwartier snel ontladen",
        )
    return Opdracht(modus, None, f"plan: {gewenste_modus}")
