"""Sensors exposing EVN CSKH daily and monthly consumption."""
from __future__ import annotations

import datetime as dt

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EvnCoordinator, entry_contracts
from .billing import calc_household_bill
from .const import CONF_VAT_PERCENT, DEFAULT_VAT_PERCENT, DOMAIN

_WEEKDAYS_VI = (
    "Thứ Hai",
    "Thứ Ba",
    "Thứ Tư",
    "Thứ Năm",
    "Thứ Sáu",
    "Thứ Bảy",
    "Chủ Nhật",
)


def _current_month() -> int:
    return dt.date.today().month


def _previous_month_number() -> int:
    return dt.date.today().month - 1 or 12


def _latest_invoice(data: dict) -> dict | None:
    invoices = data.get("invoices") or []
    if not invoices:
        return None
    return max(
        invoices,
        key=lambda inv: (
            str(inv.get("issued") or ""),
            int(inv.get("year") or 0),
            int(inv.get("month") or 0),
        ),
    )


def _payment_status_label(code: str | None) -> str | None:
    if not code:
        return None
    if code == "DATT":
        return "Đã thanh toán"
    return code


def _parse_dmy_date(value: str | None) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.datetime.strptime(value, "%d/%m/%Y").date()
    except ValueError:
        return None


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities) -> None:
    coordinator: EvnCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = []
    for ma_khang in entry_contracts(entry):
        entities.extend([
            EvnTodaySensor(coordinator, entry, ma_khang),
            EvnMonthTotalSensor(coordinator, entry, ma_khang),
            EvnMonthCostSensor(coordinator, entry, ma_khang),
            EvnPrevMonthCostSensor(coordinator, entry, ma_khang),
            EvnMonthlySeriesSensor(coordinator, entry, ma_khang),
            EvnInvoiceMonthSensor(coordinator, entry, ma_khang),
            EvnInvoicePaymentStatusSensor(coordinator, entry, ma_khang),
            EvnInvoicePaidAtSensor(coordinator, entry, ma_khang),
            EvnInvoicePaymentChannelSensor(coordinator, entry, ma_khang),
            EvnLastPollSensor(coordinator, entry, ma_khang),
        ])
    async_add_entities(entities)


class EvnBaseSensor(CoordinatorEntity[EvnCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _attr_native_unit_of_measurement = "kWh"
    _attr_state_class = SensorStateClass.TOTAL
    _object_key = ""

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
            "model": "EVN CSKH",
        }
        self._id_suffix = "" if self._is_default else f"_{ma_khang}"
        self.entity_id = f"sensor.{DOMAIN}_{ma_khang.lower()}_{self._object_key}"

    def _contract_data(self) -> dict:
        contracts = self.coordinator.data.get("contracts", {})
        if self._ma_khang in contracts:
            return contracts[self._ma_khang]
        return self.coordinator.data


class EvnTodaySensor(EvnBaseSensor):
    _attr_icon = "mdi:flash"
    _object_key = "latest_day"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_today"

    @property
    def name(self) -> str:
        date, _ = self._latest_day
        if not date:
            return "Điện năng ngày gần nhất"
        day = dt.datetime.strptime(date, "%d/%m/%Y").date()
        return f"Điện năng ngày {day:%d/%m} - {_WEEKDAYS_VI[day.weekday()]}"

    @property
    def _latest_day(self):
        data = self._contract_data()
        daily = data.get("daily_history") or data.get("daily") or {}
        if not daily:
            return None, None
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
    _attr_icon = "mdi:calendar-month"
    _object_key = "month_energy"

    @property
    def name(self) -> str:
        return f"Điện năng tháng {_current_month()}"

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
    _attr_icon = "mdi:cash"
    _attr_native_unit_of_measurement = "VND"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 0
    _object_key = "estimated_cost"

    @property
    def name(self) -> str:
        return f"Tiền điện tháng {_current_month()} (dự kiến)"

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


class EvnPrevMonthCostSensor(EvnBaseSensor):
    _attr_icon = "mdi:cash-check"
    _attr_native_unit_of_measurement = "VND"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 0
    _object_key = "prev_month_cost"

    @property
    def name(self) -> str:
        return f"Tiền điện tháng {_previous_month_number()}"

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_prev_month_cost"

    def _previous_invoice(self) -> dict | None:
        today = dt.date.today()
        month = today.month - 1 or 12
        year = today.year if today.month > 1 else today.year - 1
        for invoice in self._contract_data().get("invoices") or []:
            if invoice.get("month") == month and invoice.get("year") == year:
                return invoice
        return None

    @property
    def native_value(self):
        invoice = self._previous_invoice()
        return None if invoice is None else invoice.get("total")

    @property
    def extra_state_attributes(self):
        invoice = self._previous_invoice()
        if not invoice:
            return {}
        return {
            "month": invoice.get("month"),
            "year": invoice.get("year"),
            "kwh": invoice.get("kwh"),
            "pretax": invoice.get("pretax"),
            "vat_amount": invoice.get("vat_amount"),
            "cycle_start": invoice.get("cycle_start"),
            "cycle_end": invoice.get("cycle_end"),
            "issued": invoice.get("issued"),
            "due": invoice.get("due"),
            "paid_at": invoice.get("paid_at"),
            "payment_status": invoice.get("payment_status"),
        }


class EvnMonthlySeriesSensor(EvnBaseSensor):
    _attr_icon = "mdi:chart-bar"
    _object_key = "prev_month_energy"

    @property
    def name(self) -> str:
        return f"Điện năng tháng {_previous_month_number()}"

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


class EvnInvoiceMonthSensor(EvnBaseSensor):
    _attr_name = "Hóa đơn tháng"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _object_key = "invoice_month"
    _attr_icon = "mdi:calendar-text"
    _attr_native_unit_of_measurement = None
    _attr_state_class = None

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_invoice_month"

    @property
    def native_value(self):
        invoice = _latest_invoice(self._contract_data())
        if not invoice:
            return None
        month = invoice.get("month")
        year = invoice.get("year")
        if month is None or year is None:
            return None
        return f"{int(month)}/{int(year)}"


class EvnInvoicePaymentStatusSensor(EvnBaseSensor):
    _attr_name = "Trạng thái thanh toán"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _object_key = "payment_status"
    _attr_icon = "mdi:cash-check"
    _attr_native_unit_of_measurement = None
    _attr_state_class = None

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_invoice_payment_status"

    @property
    def native_value(self):
        invoice = _latest_invoice(self._contract_data())
        if not invoice:
            return None
        return _payment_status_label(invoice.get("payment_status"))

    @property
    def extra_state_attributes(self):
        invoice = _latest_invoice(self._contract_data())
        if not invoice:
            return {}
        return {
            "month": invoice.get("month"),
            "year": invoice.get("year"),
            "kwh": invoice.get("kwh"),
            "total": invoice.get("total"),
            "cycle_start": invoice.get("cycle_start"),
            "cycle_end": invoice.get("cycle_end"),
            "issued": invoice.get("issued"),
            "due": invoice.get("due"),
            "paid_at": invoice.get("paid_at"),
            "payment_status": invoice.get("payment_status"),
            "payment_channel": invoice.get("payment_channel"),
            "payment_org": invoice.get("payment_org"),
            "invoice_id": invoice.get("invoice_id"),
            "period": invoice.get("period"),
            "debt": invoice.get("debt"),
            "vat_debt": invoice.get("vat_debt"),
            "total_debt": invoice.get("total_debt"),
        }


class EvnInvoicePaidAtSensor(EvnBaseSensor):
    _attr_name = "Ngày thanh toán"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _object_key = "paid_at"
    _attr_icon = "mdi:calendar-check"
    _attr_native_unit_of_measurement = None
    _attr_state_class = None
    _attr_device_class = SensorDeviceClass.DATE

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_invoice_paid_at"

    @property
    def native_value(self):
        invoice = _latest_invoice(self._contract_data())
        if not invoice:
            return None
        return _parse_dmy_date(invoice.get("paid_at"))


class EvnInvoicePaymentChannelSensor(EvnBaseSensor):
    _attr_name = "Kênh thanh toán"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _object_key = "payment_channel"
    _attr_icon = "mdi:credit-card-outline"
    _attr_native_unit_of_measurement = None
    _attr_state_class = None

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_invoice_payment_channel"

    @property
    def native_value(self):
        invoice = _latest_invoice(self._contract_data())
        if not invoice:
            return None
        return invoice.get("payment_channel")


class EvnLastPollSensor(EvnBaseSensor):
    _attr_name = "Lần poll gần nhất"
    _object_key = "last_poll"
    _attr_icon = "mdi:clock-outline"
    _attr_native_unit_of_measurement = None
    _attr_state_class = None
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def unique_id(self) -> str:
        return f"{self.coordinator.entry.entry_id}{self._id_suffix}_last_poll"

    @property
    def native_value(self):
        return self.coordinator.last_update_success_time
