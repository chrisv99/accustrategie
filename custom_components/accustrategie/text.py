"""Verbruiksprofiel en apparaatprofiel: 24 waarden in W, zelf te wijzigen."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AccustrategieEntry, Coordinator
from .entity import Vast
from .kern.hulp import is_getal
from .kern.meten import MAX_PROFIEL_W


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AccustrategieEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    co = entry.runtime_data
    async_add_entities(
        [
            Profiel(co, "profiel", "Verbruiksprofiel per uur"),
            Profiel(co, "apparaat_profiel", "Apparaatprofiel per uur"),
        ]
    )


class Profiel(Vast, TextEntity):
    """24 waarden in W, gescheiden door komma's. Leeg = opnieuw leren."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_max = 255

    def __init__(self, coordinator: Coordinator, key: str, naam: str) -> None:
        super().__init__(coordinator, key, naam, "mdi:chart-timeline-variant")

    @property
    def native_value(self) -> str:
        w = getattr(self.coordinator.gegevens, self.key)
        return ",".join(str(x) for x in w) if w else ""

    async def async_set_value(self, value: str) -> None:
        nieuw = None
        if value.strip():
            delen = [x.strip() for x in value.split(",")]
            if len(delen) != 24 or not all(
                is_getal(x) and 0 <= float(x) <= MAX_PROFIEL_W for x in delen
            ):
                raise ServiceValidationError(
                    "Vul 24 getallen in (W per uur, van 0 tot 10000), "
                    "gescheiden door komma's"
                )
            nieuw = [round(float(x), 1) for x in delen]
        self.coordinator.gegevens.zet_profiel(self.key, nieuw)
        await self._bewaar_en_reken()
