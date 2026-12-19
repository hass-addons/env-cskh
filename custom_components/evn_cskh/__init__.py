"""Home Assistant integration for EVN CSKH electricity consumption."""
from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_CONTRACTS,
    CONF_PASSWORD,
    CONF_PHONE,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# The client is bundled inside custom_components/evn_cskh/evn_client.py
from .evn_client import EvnCskhClient

PLATFORMS = ["sensor"]


def entry_contracts(entry: ConfigEntry) -> list[str]:
    """Contracts configured for this entry (backward compatible with old entries)."""
    contracts = entry.data.get(CONF_CONTRACTS)
    if contracts:
        return list(contracts)
    client_default = entry.data.get("ma_khang")
    if client_default:
        return [client_default]
    return [entry.unique_id.split("-", 1)[-1]] if entry.unique_id else []


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate old entries to multi-contract format."""
    if entry.version > 1:
        return True
    if entry.version == 1 and CONF_CONTRACTS not in entry.data:
        client = EvnCskhClient(entry.data[CONF_PHONE], entry.data[CONF_PASSWORD])
        try:
            await hass.async_add_executor_job(client.login)
            customers = await hass.async_add_executor_job(client.fetch_customers)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("EVN migration: cannot fetch contracts: %s", err)
            customers = []
        contracts = [c["maKhang"] for c in customers if c.get("maKhang")] or entry_contracts(entry)
        names = {
            c["maKhang"]: f"{c['maKhang']} - {c.get('tenKhang') or ''}"
            for c in customers if c.get("maKhang")
        }
        hass.config_entries.async_update_entry(
            entry,
            data={
                **entry.data,
                CONF_CONTRACTS: contracts,
                "contract_names": names,
            },
            version=2,
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = EvnCskhClient(entry.data[CONF_PHONE], entry.data[CONF_PASSWORD])

    coordinator = EvnCoordinator(hass, client, entry)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


class EvnCoordinator(DataUpdateCoordinator):
    """Fetch daily + monthly consumption once per interval for every contract."""

    def __init__(self, hass: HomeAssistant, client: EvnCskhClient, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(minutes=DEFAULT_SCAN_INTERVAL_MINUTES),
        )
        self.client = client
        self.entry = entry
        self.contracts = entry_contracts(entry)
        self._default_contract = self.contracts[0] if self.contracts else None

    async def _async_update_data(self) -> dict:
        try:
            data = await self.hass.async_add_executor_job(self._fetch_sync)
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(str(err)) from err
        return data

    def _fetch_contract(self, ma_khang: str) -> dict:
        self.client.switch_customer(ma_khang)
        daily = self.client.fetch_daily()
        monthly = self.client.fetch_monthly()
        return {
            "daily": {d["NGAY"]: d["DIEN_TTHU"] for d in daily if "NGAY" in d},
            "monthly": {int(d["THANG"]): d["DIEN_TTHU"] for d in monthly if "THANG" in d},
            "meter_point": self.client.ma_ddo,
            "customer": ma_khang,
        }

    def _fetch_sync(self) -> dict:
        if self.client.regional_token is None:
            if not self.client.refresh():
                self.client.login()
        contracts: dict[str, dict] = {}
        for ma_khang in self.contracts:
            try:
                contracts[ma_khang] = self._fetch_contract(ma_khang)
            except Exception:
                # Central session may have expired: re-login once and retry.
                self.client.login()
                contracts[ma_khang] = self._fetch_contract(ma_khang)
        # Keep the default contract active for token refresh.
        if self._default_contract:
            self.client.switch_customer(self._default_contract)
        return {
            "contracts": contracts,
            "customer": self._default_contract,
            "meter_point": contracts.get(self._default_contract, {}).get("meter_point"),
            "daily": contracts.get(self._default_contract, {}).get("daily", {}),
            "monthly": contracts.get(self._default_contract, {}).get("monthly", {}),
        }
