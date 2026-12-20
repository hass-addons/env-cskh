"""Config flow for EVN CSKH."""
from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .const import (
    CONF_CONTRACTS,
    CONF_CYCLE_CONTRACT,
    CONF_CYCLE_END_DAY,
    CONF_CYCLE_OVERRIDES,
    CONF_CYCLE_START_DAY,
    CONF_PASSWORD,
    CONF_PHONE,
    CONF_VAT_PERCENT,
    DEFAULT_VAT_PERCENT,
    DOMAIN,
)
from . import ordered_contracts
from .evn_client import EvnCskhClient, parse_cycle_day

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

    async def async_step_reconfigure(self, user_input=None):
        errors: dict[str, str] = {}
        fetched_now = False
        if not self._customers:
            entry = self._get_reconfigure_entry()
            client = EvnCskhClient(entry.data[CONF_PHONE], entry.data[CONF_PASSWORD])
            try:
                await self.hass.async_add_executor_job(client.login)
                customers = await self.hass.async_add_executor_job(client.fetch_customers)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("EVN reconfigure login failed: %s", err)
                errors["base"] = "cannot_connect"
            else:
                self._client = client
                self._customers = customers or [
                    {"maKhang": ma_khang, "tenKhang": ""}
                    for ma_khang in _entry_contracts(entry)
                ]
                fetched_now = True
        if errors or not self._customers:
            return self.async_show_form(
                step_id="reconfigure",
                data_schema=vol.Schema({}),
                errors=errors or {"base": "cannot_connect"},
            )
        if fetched_now:
            user_input = None
        return await self.async_step_reconfigure_contracts(user_input)

    async def async_step_reconfigure_contracts(self, user_input=None):
        entry = self._get_reconfigure_entry()
        previous = _entry_contracts(entry)
        options = {
            c["maKhang"]: f"{c['maKhang']} - {c.get('tenKhang') or ''}"
            for c in self._customers
            if c.get("maKhang")
        }
        default = [ma_khang for ma_khang in previous if ma_khang in options]
        schema = vol.Schema({
            vol.Required(CONF_CONTRACTS, default=default): cv.multi_select(options),
        })
        errors: dict[str, str] = {}
        if user_input is not None:
            selected = list(user_input[CONF_CONTRACTS])
            if not selected:
                errors["base"] = "no_contract_selected"
            elif previous and previous[0] not in selected:
                errors["base"] = "default_contract_required"
            else:
                ordered = ordered_contracts(previous, selected)
                names = dict(entry.data.get("contract_names") or {})
                names.update({k: options.get(k, k) for k in ordered})
                return self.async_update_reload_and_abort(
                    entry,
                    title=f"EVN CSKH {', '.join(ordered)}",
                    data_updates={
                        CONF_CONTRACTS: ordered,
                        "contract_names": {k: names.get(k, k) for k in ordered},
                    },
                )
        return self.async_show_form(
            step_id="reconfigure_contracts",
            data_schema=schema,
            errors=errors,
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


def _day_selector() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(min=1, max=31, step=1, mode=NumberSelectorMode.BOX)
    )


def _entry_contracts(entry) -> list[str]:
    contracts = entry.data.get(CONF_CONTRACTS)
    if contracts:
        return list(contracts)
    client_default = entry.data.get("ma_khang")
    if client_default:
        return [client_default]
    return [entry.unique_id.split("-", 1)[-1]] if entry.unique_id else []


class EvnCskhOptionsFlow(config_entries.OptionsFlowWithReload):
    def _current_vat(self) -> float:
        return float(self.config_entry.options.get(
            CONF_VAT_PERCENT,
            self.config_entry.data.get(CONF_VAT_PERCENT, DEFAULT_VAT_PERCENT),
        ))

    def _current_overrides(self) -> dict:
        raw = self.config_entry.options.get(CONF_CYCLE_OVERRIDES)
        if raw is None:
            raw = self.config_entry.data.get(CONF_CYCLE_OVERRIDES) or {}
        return dict(raw) if isinstance(raw, dict) else {}

    def _override_summary(self) -> str:
        overrides = self._current_overrides()
        parts = []
        for ma_khang in _entry_contracts(self.config_entry):
            current = overrides.get(ma_khang) or {}
            start = parse_cycle_day(current.get(CONF_CYCLE_START_DAY) if isinstance(current, dict) else None)
            end = parse_cycle_day(current.get(CONF_CYCLE_END_DAY) if isinstance(current, dict) else None)
            if start is None or end is None:
                parts.append(f"{ma_khang}: EVN")
            else:
                parts.append(f"{ma_khang}: {start}–{end}")
        return "; ".join(parts)

    def _options_schema(self) -> vol.Schema:
        names = self.config_entry.data.get("contract_names") or {}
        options = [
            SelectOptionDict(value=ma_khang, label=names.get(ma_khang) or ma_khang)
            for ma_khang in _entry_contracts(self.config_entry)
        ]
        schema = vol.Schema({
            vol.Required(CONF_VAT_PERCENT, default=self._current_vat()): vol.All(
                vol.Coerce(float), vol.Range(min=0, max=100)
            ),
            vol.Optional(CONF_CYCLE_CONTRACT): SelectSelector(
                SelectSelectorConfig(options=options)
            ),
            vol.Optional(CONF_CYCLE_START_DAY): _day_selector(),
            vol.Optional(CONF_CYCLE_END_DAY): _day_selector(),
        })
        return self.add_suggested_values_to_schema(schema, {
            CONF_VAT_PERCENT: self._current_vat(),
        })

    async def async_step_init(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            overrides = self._current_overrides()
            ma_khang = user_input.get(CONF_CYCLE_CONTRACT)
            start = parse_cycle_day(user_input.get(CONF_CYCLE_START_DAY))
            end = parse_cycle_day(user_input.get(CONF_CYCLE_END_DAY))
            if ma_khang:
                if (start is None) != (end is None):
                    errors["base"] = "cycle_days_incomplete"
                elif start is None and end is None:
                    overrides.pop(ma_khang, None)
                else:
                    overrides[ma_khang] = {
                        CONF_CYCLE_START_DAY: start,
                        CONF_CYCLE_END_DAY: end,
                    }
            elif start is not None or end is not None:
                errors["base"] = "cycle_contract_required"
            if not errors:
                return self.async_create_entry(data={
                    CONF_VAT_PERCENT: float(user_input[CONF_VAT_PERCENT]),
                    CONF_CYCLE_OVERRIDES: overrides,
                })
        return self.async_show_form(
            step_id="init",
            data_schema=self._options_schema(),
            errors=errors,
            description_placeholders={"overrides": self._override_summary()},
        )
