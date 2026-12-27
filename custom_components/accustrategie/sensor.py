"""Sensoren, met dezelfde toestand en attributen als de sensoren van v0.5."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import const as c
from .coordinator import AccustrategieEntry, Coordinator
from .entity import AccustrategieEntity
from .kern.opdracht import NAAR_ACCUPILOT, effectief
from .kern.werkelijk import Dag

DIAG = EntityCategory.DIAGNOSTIC
EUR_KWH = "€/kWh"


@dataclass(frozen=True, kw_only=True)
class Sensor(SensorEntityDescription):
    """Sensor met de functies voor toestand en attributen.

    Geeft `lees` None, dan is de sensor niet beschikbaar: geen terugvalwaarde.
    """

    lees: Callable[[Coordinator], Any]
    attributen: Callable[[Coordinator], dict[str, Any] | None] | None = None
    altijd: bool = False  # ook beschikbaar als de toestand None is


def _prijzen(co: Coordinator) -> dict[str, Any] | None:
    p = co.data.prijzen
    return p and {
        "start": p.start,
        "interval_s": p.interval_s,
        "eind_morgen": p.eind_morgen,
        "morgen_bekend": p.morgen_bekend,
        "import": p.importprijs,
        "export": p.exportprijs,
        "kwartier_nu": p.kwartier_nu,
        "import_nu": p.import_nu,
    }


def _plan(co: Coordinator) -> dict[str, Any] | None:
    """De gekozen modus per kwartier: een letter, of een punt als die er niet is."""
    p, plan = co.data.prijzen, co.data.uitkomst.plan
    if p is None or plan is None:
        return None
    g = co.gegevens.gekozen
    return {
        "gekozen": "".join(
            g.get(p.start + i * p.interval_s, ".") for i in range(len(plan))
        )
    }


def _invoer(co: Coordinator) -> dict[str, Any] | None:
    i = co.data.invoer
    return i and {
        "start": i.start,
        "interval_s": i.interval_s,
        "zon": i.zon,
        "verbruik": i.verbruik,
    }


def _simulatie(co: Coordinator) -> dict[str, Any] | None:
    s, p = co.data.uitkomst.simulatie, co.data.prijzen
    if s is None or p is None:
        return None
    return {
        "start": p.start,
        "interval_s": p.interval_s,
        "soc_start": s.soc_start,
        "reeks": s.reeks,
        "soc": s.soc,
        "laden_net": s.laden_net,
        "laden_zon": s.laden_zon,
        "ontladen_huis": s.ontladen_huis,
        "ontladen_net": s.ontladen_net,
    }


def _sturing(co: Coordinator) -> dict[str, Any]:
    o = co.sturing.lopend
    ap = co.accupilot
    return {
        "opdracht": o.modus if o else None,
        "vermogen": o.vermogen if o else None,
        "reden": o.reden if o else None,
        "laatst_verzonden": co.laatst_verzonden and co.laatst_verzonden.isoformat(),
        "laatste_fout": co.laatste_fout,
        "externe_opdrachten": ap.aan(c.AP_EXTERNE_OPDRACHTEN),
        "accupilot_sturing": ap.aan(c.AP_STURING),
        "eigen_modus": ap.tekst(c.AP_MODUS),
    }


def _vermogen_nu(laden: bool) -> Sensor:
    """Het laad- of ontlaadvermogen dat nu geldt: reeks of los kwartier."""

    def nu(co: Coordinator) -> tuple[int, str] | None:
        d = co.data
        return d.vm and effectief(d.vm, d.uitkomst.reeks, co.sturing.lopend, laden)

    wat = "laadvermogen" if laden else "ontlaadvermogen"
    return Sensor(
        key=f"{wat}_nu",
        name=f"{wat.capitalize()} nu",
        icon="mdi:battery-arrow-down" if laden else "mdi:battery-arrow-up",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        lees=lambda co: (x := nu(co)) and x[0],
        attributen=lambda co: (x := nu(co)) and {"geldt_voor": x[1]},
    )


def _meting(co: Coordinator) -> dict[str, Any] | None:
    m = co.gegevens.meting
    return m and {
        "standen": m.standen,
        "verschillen": m.verschillen,
        "zon": m.zon,
        "huis": m.huis,
    }


def _werkelijk(n: int) -> Sensor:
    """0 = vandaag, 1 = gisteren, tot en met 4."""

    def dag(co: Coordinator) -> Dag | None:
        w = co.gegevens.werkelijk
        return w.vandaag if n == 0 else w.dagen[n - 1]

    return Sensor(
        key="werkelijk_vandaag" if n == 0 else f"werkelijk_dag_{n}",
        name="Werkelijk vandaag" if n == 0 else f"Werkelijk dag {n}",
        icon="mdi:cash-clock" if n == 0 else "mdi:calendar-clock",
        lees=lambda co: (d := dag(co)) and d.datum,
        attributen=lambda co: (d := dag(co)) and {"tellers": d.tellers},
        altijd=True,
    )


SENSOREN = (
    Sensor(
        key="prijzen",
        name="Prijzen",
        icon="mdi:cash-multiple",
        native_unit_of_measurement=EUR_KWH,
        lees=lambda co: co.data.prijzen and co.data.prijzen.export_nu,
        attributen=_prijzen,
    ),
    Sensor(
        key="importprijs_nu",
        name="Importprijs nu",
        icon="mdi:transmission-tower-import",
        native_unit_of_measurement=EUR_KWH,
        state_class=SensorStateClass.MEASUREMENT,
        lees=lambda co: co.data.prijzen and co.data.prijzen.import_nu,
    ),
    Sensor(
        key="exportprijs_nu",
        name="Exportprijs nu",
        icon="mdi:transmission-tower-export",
        native_unit_of_measurement=EUR_KWH,
        state_class=SensorStateClass.MEASUREMENT,
        lees=lambda co: co.data.prijzen and co.data.prijzen.export_nu,
    ),
    Sensor(
        key="invoer",
        name="Invoer",
        icon="mdi:solar-power-variant",
        lees=lambda co: co.data.invoer and co.data.invoer.aantal,
        attributen=_invoer,
    ),
    Sensor(
        key="plan",
        name="Plan",
        icon="mdi:calendar-clock",
        lees=lambda co: co.data.uitkomst.plan,
        attributen=_plan,
    ),
    Sensor(
        key="planblok",
        name="Planblok",
        icon="mdi:timer-cog-outline",
        entity_category=DIAG,
        lees=lambda co: co.data.uitkomst.planblok,
    ),
    Sensor(
        key="simulatie",
        name="Simulatie",
        icon="mdi:battery-clock",
        native_unit_of_measurement=PERCENTAGE,
        lees=lambda co: co.data.uitkomst.simulatie and co.data.uitkomst.simulatie.staat,
        attributen=_simulatie,
    ),
    Sensor(
        key="gewenste_modus",
        name="Gewenste modus",
        icon="mdi:battery-sync",
        # In de namen van Accupilot; de letter in het plan is die van v0.5.
        lees=lambda co: NAAR_ACCUPILOT.get(
            co.data.uitkomst.gewenste_modus, co.data.uitkomst.gewenste_modus
        ),
    ),
    Sensor(
        key="huidige_modus",
        name="Huidige modus",
        icon="mdi:home-battery",
        lees=lambda co: co.huidige_modus,
    ),
    Sensor(
        key="reeks",
        name="Reeks",
        icon="mdi:speedometer-medium",
        lees=lambda co: co.data.uitkomst.reeks,
    ),
    _vermogen_nu(laden=True),
    _vermogen_nu(laden=False),
    Sensor(
        key="sturing",
        name="Sturing",
        icon="mdi:steering",
        lees=lambda co: co.status,
        attributen=_sturing,
    ),
    Sensor(
        key="controle",
        name="Controle",
        icon="mdi:clipboard-check-outline",
        entity_category=DIAG,
        lees=lambda co: len(co.fouten) + len(co.waarschuwingen),
        attributen=lambda co: {
            "fouten": co.fouten,
            "waarschuwingen": co.waarschuwingen,
            "in_orde": co.in_orde,
            "apparaat_naam": co.apparaat_naam,
            "apparaat_module": co.bron(c.CONF_APPARAAT_ENERGIE) is not None,
        },
    ),
    Sensor(
        key="kwartiermeting",
        name="Kwartiermeting",
        icon="mdi:meter-electric-outline",
        entity_category=DIAG,
        lees=lambda co: (
            (m := co.gegevens.meting) and dt_util.utc_from_timestamp(m.ts).isoformat()
        ),
        attributen=_meting,
        altijd=True,
    ),
    *(_werkelijk(n) for n in range(5)),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AccustrategieEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(StrategieSensor(entry.runtime_data, s) for s in SENSOREN)


class StrategieSensor(AccustrategieEntity, SensorEntity):
    """Eén sensor. De lijsten per kwartier gaan niet naar de database."""

    entity_description: Sensor
    _unrecorded_attributes = frozenset(
        {
            "import",
            "export",
            "zon",
            "verbruik",
            "reeks",
            "soc",
            "laden_net",
            "laden_zon",
            "ontladen_huis",
            "ontladen_net",
            "fouten",
            "waarschuwingen",
            "in_orde",
            "gekozen",
        }
    )

    def __init__(self, coordinator: Coordinator, s: Sensor) -> None:
        super().__init__(coordinator, s.key, str(s.name), str(s.icon))
        self.entity_description = s

    @property
    def available(self) -> bool:
        return super().available and (
            self.entity_description.altijd or self.native_value is not None
        )

    @property
    def native_value(self) -> Any:
        return self.entity_description.lees(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        f = self.entity_description.attributen
        return f(self.coordinator) if f else None
