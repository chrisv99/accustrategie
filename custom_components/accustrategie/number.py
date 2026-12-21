"""Instellingen als getal, met de grenzen en stappen van v0.5."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import INSTELLINGEN, Instelling
from .coordinator import AccustrategieEntry, Coordinator
from .entity import Vast


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AccustrategieEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(Getal(entry.runtime_data, i) for i in INSTELLINGEN)


class Getal(Vast, NumberEntity):
    """Een instelling. Onbekend = nog niet ingesteld, geen aangenomen waarde."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: Coordinator, i: Instelling) -> None:
        super().__init__(coordinator, i.key, i.naam, i.icon)
        self._attr_native_min_value = i.laag
        self._attr_native_max_value = i.hoog
        self._attr_native_step = i.stap
        self._attr_native_unit_of_measurement = i.eenheid
        self._attr_mode = NumberMode.SLIDER if i.schuif else NumberMode.BOX

    @property
    def native_value(self) -> float | None:
        return self.coordinator.gegevens.instellingen[self.key]

    async def async_set_native_value(self, value: float) -> None:
        self.coordinator.gegevens.instellingen[self.key] = value
        await self._bewaar_en_reken()
