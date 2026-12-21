"""Basis voor alle entiteiten."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, NAAM, VERSIE
from .coordinator import Coordinator


class AccustrategieEntity(CoordinatorEntity[Coordinator]):
    """Eén apparaat 'Accustrategie' met al zijn entiteiten."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: Coordinator, key: str, naam: str, icon: str
    ) -> None:
        super().__init__(coordinator)
        self.key = key
        self._attr_unique_id = f"{DOMAIN}_{key}"
        self._attr_name = naam
        self._attr_icon = icon
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, DOMAIN)},
            name=NAAM,
            entry_type=DeviceEntryType.SERVICE,
            sw_version=VERSIE,
        )


class Vast(AccustrategieEntity):
    """Instellingen blijven beschikbaar, ook als een berekening mislukt."""

    @property
    def available(self) -> bool:
        return True

    async def _bewaar_en_reken(self) -> None:
        self.coordinator.opslag.bewaren()
        self.async_write_ha_state()
        await self.coordinator.async_refresh()
