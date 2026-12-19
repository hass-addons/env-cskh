"""Config flow for EVN CSKH."""
from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv

from .const import (
    CONF_CONTRACTS,
    CONF_PASSWORD,
    CONF_PHONE,
    CONF_VAT_PERCENT,
    DEFAULT_VAT_PERCENT,
    DOMAIN,
)
from .evn_client import EvnCskhClient

_LOGGER = logging.getLogger(__name__)

STEP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PHONE): str,
        vol.Required(CONF_PASSWORD): str,
    }
)


class EvnCskhConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2

    def __init__(self) -> None:
        self._client: EvnCskhClient | None = None
        self._customers: list[dict] = []

    async def async_step_user(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            client = EvnCskhClient(user_input[CONF_PHONE], user_input[CONF_PASSWORD])
            try:
                await self.hass.async_add_executor_job(client.login)
                customers = await self.hass.async_add_executor_job(client.fetch_customers)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("EVN login failed: %s", err)
                errors["base"] = "invalid_auth"
            else:
                self._client = client
                self._customers = customers or []
                self._phone = user_input[CONF_PHONE]
                self._password = user_input[CONF_PASSWORD]
                if not self._customers:
                    return self._create_entry(
                        user_input[CONF_PHONE], user_input[CONF_PASSWORD],
                        [client.ma_khang], {client.ma_khang: client.ma_khang},
                    )
                return await self.async_step_contracts()
        return self.async_show_form(step_id="user", data_schema=STEP_SCHEMA, errors=errors)

    async def async_step_contracts(self, user_input=None):
        options = {
            c["maKhang"]: f"{c['maKhang']} - {c.get('tenKhang') or ''}"
            for c in self._customers
        }
        if user_input is not None:
            selected = list(user_input[CONF_CONTRACTS])
            if not selected:
                return self.async_show_form(
                    step_id="contracts",
                    data_schema=vol.Schema({vol.Required(CONF_CONTRACTS): cv.multi_select(options)}),
                    errors={"base": "no_contract_selected"},
                )
            unique_id = f"{self._phone}-" + "-".join(sorted(selected))
            await self.async_set_unique_id(unique_id)
            self._abort_if_unique_id_configured()
            return self._create_entry(self._phone, self._password, selected, options)
        return self.async_show_form(
            step_id="contracts",
            data_schema=vol.Schema({
                vol.Required(CONF_CONTRACTS, default=list(options)): cv.multi_select(options),
            }),
        )

    def _create_entry(self, phone: str, password: str, contracts: list[str], names: dict[str, str]):
        data = {
            CONF_PHONE: phone,
            CONF_PASSWORD: password,
            CONF_CONTRACTS: contracts,
            "contract_names": {k: names.get(k, k) for k in contracts},
        }
        return self.async_create_entry(title=f"EVN CSKH {', '.join(contracts)}", data=data)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return EvnCskhOptionsFlow()


class EvnCskhOptionsFlow(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        current = self.config_entry.options.get(
            CONF_VAT_PERCENT,
            self.config_entry.data.get(CONF_VAT_PERCENT, DEFAULT_VAT_PERCENT),
        )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(CONF_VAT_PERCENT, default=current): vol.All(
                    vol.Coerce(float), vol.Range(min=0, max=100)
                ),
            }),
        )
