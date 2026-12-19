"""Home Assistant integration for EVN CSKH electricity consumption."""
from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_PASSWORD, CONF_PHONE, DEFAULT_SCAN_INTERVAL_MINUTES, DOMAIN

_LOGGER = logging.getLogger(__name__)

# The client is bundled inside custom_components/evn_cskh/evn_client.py
from .evn_client import EvnCskhClient

PLATFORMS = ["sensor"]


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
    """Fetch daily + monthly consumption once per interval."""

    def __init__(self, hass: HomeAssistant, client: EvnCskhClient, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(minutes=DEFAULT_SCAN_INTERVAL_MINUTES),
        )
        self.client = client
        self.entry = entry

    async def _async_update_data(self) -> dict:
        try:
            data = await self.hass.async_add_executor_job(self._fetch_sync)
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(str(err)) from err
        return data

    def _fetch_sync(self) -> dict:
        if self.client.regional_token is None:
            if not self.client.refresh():
                self.client.login()
        try:
            daily = self.client.fetch_daily()
        except Exception:
            # Token may have expired: re-login once and retry.
            self.client.login()
            self.client.switch_customer()
            daily = self.client.fetch_daily()
        monthly = self.client.fetch_monthly()
        return {
            "daily": {d["NGAY"]: d["DIEN_TTHU"] for d in daily if "NGAY" in d},
            "monthly": {int(d["THANG"]): d["DIEN_TTHU"] for d in monthly if "THANG" in d},
            "meter_point": self.client.ma_ddo,
            "customer": self.client.ma_khang,
        }
