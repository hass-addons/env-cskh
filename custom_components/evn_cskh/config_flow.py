"""Config flow for EVN CSKH."""
from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant import config_entries

from .const import CONF_PASSWORD, CONF_PHONE, DOMAIN
from .evn_client import EvnCskhClient

_LOGGER = logging.getLogger(__name__)

STEP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PHONE): str,
        vol.Required(CONF_PASSWORD): str,
    }
)


class EvnCskhConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            client = EvnCskhClient(user_input[CONF_PHONE], user_input[CONF_PASSWORD])
            try:
                await self.hass.async_add_executor_job(client.login)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("EVN login failed: %s", err)
                errors["base"] = "invalid_auth"
            else:
                await self.async_set_unique_id(f"{user_input[CONF_PHONE]}-{client.ma_khang}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"EVN CSKH {client.ma_khang}", data=user_input
                )
        return self.async_show_form(step_id="user", data_schema=STEP_SCHEMA, errors=errors)
