"""Number entities to override billing cycle days per contract."""
from __future__ import annotations

from datetime import datetime

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EvnCoordinator, cycle_override_for, entry_contracts, set_cycle_override
from .const import DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities) -> None:
    coordinator: EvnCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = []
    for ma_khang in entry_contracts(entry):
        entities.extend([
            EvnCycleDayNumber(coordinator, entry, ma_khang, "start"),
            EvnCycleDayNumber(coordinator, entry, ma_khang, "end"),
        ])
    async_add_entities(entities)


class EvnCycleDayNumber(CoordinatorEntity[EvnCoordinator], NumberEntity):
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0
    _attr_native_max_value = 31
    _attr_native_step = 1
    _attr_native_unit_of_measurement = None

    def __init__(
        self,
        coordinator: EvnCoordinator,
        entry,
        ma_khang: str,
        which: str,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._ma_khang = ma_khang
        self._which = which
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
        if which == "start":
            self._attr_name = "Ngày bắt đầu chu kỳ"
            self._attr_icon = "mdi:calendar-start"
            object_key = "cycle_start"
        else:
            self._attr_name = "Ngày kết thúc chu kỳ"
            self._attr_icon = "mdi:calendar-end"
            object_key = "cycle_end"
        self.entity_id = f"number.{DOMAIN}_{ma_khang.lower()}_{object_key}"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_cycle_{self._which}_day"

    def _contract_data(self) -> dict:
        contracts = self.coordinator.data.get("contracts", {}) if self.coordinator.data else {}
        if self._ma_khang in contracts:
            return contracts[self._ma_khang]
        return self.coordinator.data or {}

    def _effective_days(self) -> tuple[int, int]:
        override = cycle_override_for(self._entry, self._ma_khang)
        if override:
            return override
        data = self._contract_data()
        try:
            start = datetime.strptime(data["cycle_start"], "%d/%m/%Y").day
            end = datetime.strptime(data["cycle_end"], "%d/%m/%Y").day
            return start, end
        except (KeyError, TypeError, ValueError):
            return 0, 0

    @property
    def native_value(self) -> float:
        start, end = self._effective_days()
        return float(start if self._which == "start" else end)

    @property
    def extra_state_attributes(self) -> dict:
        override = cycle_override_for(self._entry, self._ma_khang)
        return {"source": "override" if override else "evn"}

    async def async_set_native_value(self, value: float) -> None:
        day = int(value)
        if day == 0:
            set_cycle_override(self.hass, self._entry, self._ma_khang, None, None)
        else:
            start, end = self._effective_days()
            if self._which == "start":
                start = day
            else:
                end = day
            if start < 1 or end < 1:
                return
            set_cycle_override(self.hass, self._entry, self._ma_khang, start, end)
        await self.coordinator.async_request_refresh()
