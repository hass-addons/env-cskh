"""Button entities to refresh EVN CSKH data per contract."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EvnCoordinator, entry_contracts
from .const import DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities) -> None:
    coordinator: EvnCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [
        EvnRefreshButton(coordinator, entry, ma_khang)
        for ma_khang in entry_contracts(entry)
    ]
    async_add_entities(entities)


class EvnRefreshButton(CoordinatorEntity[EvnCoordinator], ButtonEntity):
    _attr_has_entity_name = True
    _attr_name = "Refresh"
    _attr_icon = "mdi:refresh"

    def __init__(self, coordinator: EvnCoordinator, entry, ma_khang: str) -> None:
        super().__init__(coordinator)
        self._ma_khang = ma_khang
        self._is_default = ma_khang == getattr(coordinator, "_default_contract", ma_khang)
        label = ma_khang
        names = entry.data.get("contract_names") or {}
        if names.get(ma_khang):
            parts = names[ma_khang].split(" - ")
            if len(parts) >= 2:
                label = f"{ma_khang} - {parts[1]}"
        device_key = entry.entry_id if self._is_default else f"{entry.entry_id}_{ma_khang}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device_key)},
            "name": f"EVN CSKH {label}",
            "manufacturer": "EVN",
            "model": "EVN CSKH",
        }
        self._id_suffix = "" if self._is_default else f"_{ma_khang}"
        self.entity_id = f"button.{DOMAIN}_{ma_khang.lower()}_refresh"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_refresh"

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()
