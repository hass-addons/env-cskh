"""Sensors exposing EVN CSKH daily and monthly consumption."""
from __future__ import annotations

import datetime as dt

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EvnCoordinator, entry_contracts
from .billing import calc_household_bill
from .const import CONF_VAT_PERCENT, DEFAULT_VAT_PERCENT, DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities) -> None:
    coordinator: EvnCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = []
    for ma_khang in entry_contracts(entry):
        entities.extend([
            EvnTodaySensor(coordinator, entry, ma_khang),
            EvnMonthTotalSensor(coordinator, entry, ma_khang),
            EvnMonthCostSensor(coordinator, entry, ma_khang),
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
    _attr_name = "Điện năng hôm qua"
    _attr_icon = "mdi:flash"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_today"

    @property
    def _latest_day(self):
        data = self._contract_data()
        daily = data.get("daily_history") or data.get("daily") or {}
        if not daily:
            return None, None
        yesterday = (dt.date.today() - dt.timedelta(days=1)).strftime("%d/%m/%Y")
        if yesterday in daily:
            return yesterday, daily[yesterday]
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

    @property
    def extra_state_attributes(self):
        data = self._contract_data()
        return {
            "cycle_start": data.get("cycle_start"),
            "cycle_end": data.get("cycle_end"),
            "daily": data.get("daily", {}),
        }


class EvnMonthCostSensor(EvnBaseSensor):
    _attr_name = "Tiền điện tháng này"
    _attr_icon = "mdi:cash"
    _attr_native_unit_of_measurement = "VND"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 0

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_month_cost"

    def _vat_percent(self) -> float:
        entry = self.coordinator.entry
        if CONF_VAT_PERCENT in entry.options:
            return float(entry.options[CONF_VAT_PERCENT])
        return float(entry.data.get(CONF_VAT_PERCENT, DEFAULT_VAT_PERCENT))

    def _bill(self) -> dict | None:
        daily = self._contract_data().get("daily", {})
        if not daily:
            return None
        return calc_household_bill(sum(daily.values()), vat_percent=self._vat_percent())

    @property
    def native_value(self):
        bill = self._bill()
        return None if bill is None else bill["total"]

    @property
    def extra_state_attributes(self):
        bill = self._bill()
        if not bill:
            return {}
        return {
            "kwh": bill["kwh"],
            "pretax": bill["pretax"],
            "vat_percent": bill["vat_percent"],
            "vat_amount": bill["vat_amount"],
            "tiers": bill["tiers"],
        }


class EvnMonthlySeriesSensor(EvnBaseSensor):
    _attr_name = "Điện năng tháng trước"
    _attr_icon = "mdi:chart-bar"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_monthly"

    @property
    def _previous_month(self):
        monthly = self._contract_data().get("monthly", {})
        previous = dt.date.today().month - 1 or 12
        if previous in monthly:
            return previous, monthly[previous]
        return previous, None

    @property
    def native_value(self):
        return self._previous_month[1]

    @property
    def extra_state_attributes(self):
        month, _ = self._previous_month
        data = self._contract_data()
        return {
            "month": month,
            "monthly": {str(k): v for k, v in data.get("monthly", {}).items()},
            "monthly_series": data.get("monthly_series", {}),
            "cycle_series": data.get("cycle_series", {}),
            "meter_point": data.get("meter_point"),
            "customer": self._ma_khang,
        }
