#!/usr/bin/env python3
"""Live checks against Home Assistant and the EVN CSKH add-on.

Reads credentials from .secrets/hass.txt. Prints only pass/fail counts.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRETS = ROOT / ".secrets" / "hass.txt"
INVOICE_MONTH = re.compile(r"^\d{1,2}/\d{4}$")
SENSOR_SUFFIXES = (
    "latest_day",
    "month_energy",
    "estimated_cost",
    "prev_month_energy",
    "prev_month_cost",
    "invoice_month",
    "payment_status",
    "paid_at",
    "payment_channel",
    "last_poll",
)


class CheckError(Exception):
    pass


def load_hass_secrets() -> tuple[str, str, str]:
    if not SECRETS.is_file():
        raise CheckError("missing .secrets/hass.txt")
    url = ""
    user = ""
    password = ""
    for raw in SECRETS.read_text().splitlines():
        line = raw.strip()
        if line.startswith("http://") or line.startswith("https://"):
            url = line.rstrip("/")
        elif " / " in line and not line.startswith("ssh "):
            user, password = line.split(" / ", 1)
    if not url or not user or not password:
        raise CheckError("could not parse Home Assistant URL or login from .secrets/hass.txt")
    return url, user, password


def request_json(method: str, url: str, data=None, token: str | None = None, form: bool = False):
    headers = {}
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            raw = response.read().decode()
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as err:
        raise CheckError(f"{method} {urllib.parse.urlparse(url).path} failed: HTTP {err.code}") from err
    except urllib.error.URLError as err:
        raise CheckError(f"{method} {urllib.parse.urlparse(url).netloc} unreachable") from err


def login(ha_url: str, user: str, password: str) -> str:
    _, flow = request_json(
        "POST",
        ha_url + "/auth/login_flow",
        {"client_id": ha_url + "/", "handler": ["homeassistant", None], "redirect_uri": ha_url + "/"},
    )
    _, step = request_json(
        "POST",
        ha_url + "/auth/login_flow/" + flow["flow_id"],
        {"client_id": ha_url + "/", "username": user, "password": password},
    )
    if step.get("type") != "create_entry":
        raise CheckError("Home Assistant login failed")
    _, token = request_json(
        "POST",
        ha_url + "/auth/token",
        {"grant_type": "authorization_code", "code": step["result"], "client_id": ha_url + "/"},
        form=True,
    )
    access = token.get("access_token")
    if not access:
        raise CheckError("Home Assistant token missing")
    return access


def addon_url(ha_url: str) -> str:
    parsed = urllib.parse.urlparse(ha_url)
    host = parsed.hostname or "127.0.0.1"
    scheme = parsed.scheme or "http"
    return f"{scheme}://{host}:8100/api/data"


def check(name: str, ok: bool, detail: str = "") -> None:
    status = "PASS" if ok else "FAIL"
    suffix = f" ({detail})" if detail else ""
    print(f"{status} {name}{suffix}")
    if not ok:
        raise CheckError(name)


def main() -> int:
    try:
        ha_url, user, password = load_hass_secrets()
        token = login(ha_url, user, password)
        request_json("GET", ha_url + "/api/", token=token)
        _, states = request_json("GET", ha_url + "/api/states", token=token)
        by_id = {item["entity_id"]: item for item in states}

        invoice_months = [
            item for item in states if item["entity_id"].startswith("sensor.evn_cskh_") and item["entity_id"].endswith("_invoice_month")
        ]
        check("evn invoice_month sensors", len(invoice_months) >= 1, f"count={len(invoice_months)}")

        contracts = []
        for item in invoice_months:
            slug = item["entity_id"][len("sensor.evn_cskh_") : -len("_invoice_month")]
            contracts.append(slug)
            check(
                "invoice month format",
                bool(INVOICE_MONTH.match(str(item.get("state") or ""))),
            )
            for suffix in SENSOR_SUFFIXES:
                entity_id = f"sensor.evn_cskh_{slug}_{suffix}"
                state = by_id.get(entity_id, {}).get("state")
                check(f"sensor {suffix} available", state not in (None, "unavailable", "unknown"))
            check(
                "refresh button",
                f"button.evn_cskh_{slug}_refresh" in by_id,
            )
            check(
                "cycle start number",
                f"number.evn_cskh_{slug}_cycle_start" in by_id,
            )
            check(
                "cycle end number",
                f"number.evn_cskh_{slug}_cycle_end" in by_id,
            )
            payment = by_id.get(f"sensor.evn_cskh_{slug}_payment_status", {})
            check(
                "payment sensor has invoice_id",
                bool((payment.get("attributes") or {}).get("invoice_id")),
            )

        automation = next(
            (
                item
                for item in states
                if item["entity_id"].startswith("automation.")
                and item.get("attributes", {}).get("id") == "evn_unpaid_invoice_notify"
            ),
            None,
        )
        check("unpaid invoice automation on", bool(automation) and automation.get("state") == "on")
        check("helper invoice 1", "input_text.evn_last_notified_invoice_1" in by_id)
        check("helper invoice 2", "input_text.evn_last_notified_invoice_2" in by_id)

        _, addon = request_json("GET", addon_url(ha_url))
        check("addon error empty", addon.get("error") in (None, ""))
        addon_contracts = addon.get("contracts") or {}
        check("addon contracts", len(addon_contracts) >= 1, f"count={len(addon_contracts)}")
        check("addon daily data", isinstance(addon.get("daily"), dict) and bool(addon.get("daily")))
        print(f"PASS live checks contracts={len(contracts)}")
        return 0
    except CheckError as err:
        print(f"FAIL {err}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
