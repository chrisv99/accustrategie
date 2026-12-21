"""Schakelaars: strategie actief, zonbonus, uurprijzen en het apparaat."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SCHAKELAARS, Schakelaar
from .coordinator import AccustrategieEntry, Coordinator
from .entity import Vast


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AccustrategieEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(Knop(entry.runtime_data, s) for s in SCHAKELAARS)


class Knop(Vast, SwitchEntity):
    """Een aan/uit-instelling. Strategie actief werkt direct."""

    def __init__(self, coordinator: Coordinator, s: Schakelaar) -> None:
        super().__init__(coordinator, s.key, s.naam, s.icon)

    @property
    def is_on(self) -> bool:
        return self.coordinator.gegevens.schakelaars[self.key]

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._zet(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._zet(False)

    async def _zet(self, aan: bool) -> None:
        self.coordinator.gegevens.schakelaars[self.key] = aan
        await self._bewaar_en_reken()
