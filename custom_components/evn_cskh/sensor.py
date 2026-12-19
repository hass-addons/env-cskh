"""Sensors exposing EVN CSKH daily and monthly consumption."""
from __future__ import annotations

import datetime as dt

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EvnCoordinator, entry_contracts
from .const import DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities) -> None:
    coordinator: EvnCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = []
    for ma_khang in entry_contracts(entry):
        entities.extend([
            EvnTodaySensor(coordinator, entry, ma_khang),
            EvnMonthTotalSensor(coordinator, entry, ma_khang),
            EvnMonthlySeriesSensor(coordinator, entry, ma_khang),
        ])
    async_add_entities(entities)


class EvnBaseSensor(CoordinatorEntity[EvnCoordinator], SensorEntity):
    _attr_native_unit_of_measurement = "kWh"
    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: EvnCoordinator, entry, ma_khang: str) -> None:
        super().__init__(coordinator)
        self._ma_khang = ma_khang
        self._entry = entry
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
        }
        self._id_suffix = "" if self._is_default else f"_{ma_khang}"

    def _contract_data(self) -> dict:
        contracts = self.coordinator.data.get("contracts", {})
        if self._ma_khang in contracts:
            return contracts[self._ma_khang]
        return self.coordinator.data


class EvnTodaySensor(EvnBaseSensor):
    _attr_name = "Điện năng hôm nay"
    _attr_icon = "mdi:flash"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_today"

    @property
    def _latest_day(self):
        daily = self._contract_data().get("daily", {})
        if not daily:
            return None, None
        today = dt.date.today().strftime("%d/%m/%Y")
        if today in daily:
            return today, daily[today]
        # Data is usually published one day late; fall back to latest date.
        latest = max(daily, key=lambda s: dt.datetime.strptime(s, "%d/%m/%Y"))
        return latest, daily[latest]

    @property
    def native_value(self):
        return self._latest_day[1]

    @property
    def extra_state_attributes(self):
        date, _ = self._latest_day
        data = self._contract_data()
        return {
            "date": date,
            "daily": data.get("daily", {}),
            "daily_history": data.get("daily_history", {}),
            "weekly": data.get("weekly", {}),
        }


class EvnMonthTotalSensor(EvnBaseSensor):
    _attr_name = "Điện năng tháng này"
    _attr_icon = "mdi:calendar-month"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_month"

    @property
    def native_value(self):
        daily = self._contract_data().get("daily", {})
        return round(sum(daily.values()), 2) if daily else None


class EvnMonthlySeriesSensor(EvnBaseSensor):
    _attr_name = "Điện năng theo tháng"
    _attr_icon = "mdi:chart-bar"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_monthly"

    @property
    def _latest_month(self):
        monthly = self._contract_data().get("monthly", {})
        if not monthly:
            return None, None
        current = dt.date.today().month
        if current in monthly:
            return current, monthly[current]
        latest = max(monthly)
        return latest, monthly[latest]

    @property
    def native_value(self):
        return self._latest_month[1]

    @property
    def extra_state_attributes(self):
        month, _ = self._latest_month
        data = self._contract_data()
        return {
            "month": month,
            "monthly": {str(k): v for k, v in data.get("monthly", {}).items()},
            "monthly_series": data.get("monthly_series", {}),
            "meter_point": data.get("meter_point"),
            "customer": self._ma_khang,
        }
