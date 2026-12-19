"""Sensors exposing EVN CSKH daily and monthly consumption."""
from __future__ import annotations

import datetime as dt

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EvnCoordinator
from .const import DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities) -> None:
    coordinator: EvnCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [
        EvnTodaySensor(coordinator, entry),
        EvnMonthTotalSensor(coordinator, entry),
        EvnMonthlySeriesSensor(coordinator, entry),
    ]
    async_add_entities(entities)


class EvnBaseSensor(CoordinatorEntity[EvnCoordinator], SensorEntity):
    _attr_native_unit_of_measurement = "kWh"
    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: EvnCoordinator, entry) -> None:
        super().__init__(coordinator)
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": f"EVN CSKH {coordinator.client.ma_khang}",
            "manufacturer": "EVN",
        }


class EvnTodaySensor(EvnBaseSensor):
    _attr_name = "Điện năng hôm nay"
    _attr_icon = "mdi:flash"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}_today"

    @property
    def _latest_day(self):
        daily = self.coordinator.data.get("daily", {})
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
        return {"date": date, "daily": self.coordinator.data.get("daily", {})}


class EvnMonthTotalSensor(EvnBaseSensor):
    _attr_name = "Điện năng tháng này"
    _attr_icon = "mdi:calendar-month"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}_month"

    @property
    def native_value(self):
        daily = self.coordinator.data.get("daily", {})
        # daily keys are dd/mm/yyyy within the current month already
        return round(sum(daily.values()), 2) if daily else None


class EvnMonthlySeriesSensor(EvnBaseSensor):
    _attr_name = "Điện năng theo tháng"
    _attr_icon = "mdi:chart-bar"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}_monthly"

    @property
    def _latest_month(self):
        monthly = self.coordinator.data.get("monthly", {})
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
        return {
            "month": month,
            "monthly": {str(k): v for k, v in self.coordinator.data.get("monthly", {}).items()},
            "meter_point": self.coordinator.data.get("meter_point"),
        }
