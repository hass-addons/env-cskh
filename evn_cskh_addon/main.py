"""EVN CSKH add-on: polls daily/monthly consumption and serves JSON + MQTT discovery."""
from __future__ import annotations

import json
import os
import threading
import time
import calendar
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

from billing import DEFAULT_VAT_PERCENT, calc_household_bill
from client import EvnCskhClient, billing_cycle_from_days, parse_cycle_day

OPTIONS_PATH = "/data/options.json"


def _parse_dmy(value: str) -> date:
    return datetime.strptime(value, "%d/%m/%Y").date()


def _cycle_series(index_rows: list[dict], monthly: dict, daily: dict, cycle_start: date, cycle_end: date) -> dict:
    """kWh per billing cycle keyed by cycle end dd/mm/yyyy; include active cycle."""
    cycles: dict[tuple[int, int], dict] = {}
    for row in index_rows:
        try:
            key = (int(row.get("NAM") or 0), int(row.get("THANG") or 0))
            start = _parse_dmy(row["NGAY_DKY"])
            end = _parse_dmy(row["NGAY_CKY"])
            value = float(row.get("DIEN_TTHU") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        cycle = cycles.setdefault(key, {"start": start, "end": end, "kwh": 0.0})
        cycle["start"] = min(cycle["start"], start)
        cycle["end"] = max(cycle["end"], end)
        cycle["kwh"] += value
    if not cycles and monthly:
        for month, value in monthly.items():
            try:
                month = int(month)
                day = min(cycle_end.day, calendar.monthrange(cycle_end.year, month)[1])
                cycles[(cycle_end.year, month)] = {
                    "start": cycle_start,
                    "end": date(cycle_end.year, month, day),
                    "kwh": float(value),
                }
            except (TypeError, ValueError):
                continue
    series = {cycle["end"].strftime("%d/%m/%Y"): round(cycle["kwh"], 2) for cycle in cycles.values()}
    active_key = cycle_end.strftime("%d/%m/%Y")
    if active_key not in series and daily:
        series[active_key] = round(sum(float(v) for v in daily.values()), 2)
    return dict(sorted(series.items(), key=lambda kv: _parse_dmy(kv[0])))


def _cycle_override_for(options: dict, ma_khang: str) -> tuple[int, int] | None:
    for item in options.get("cycle_overrides") or []:
        if not isinstance(item, dict) or item.get("ma_khang") != ma_khang:
            continue
        start = parse_cycle_day(item.get("cycle_start_day"))
        end = parse_cycle_day(item.get("cycle_end_day"))
        if start is not None and end is not None:
            return start, end
    return None


def _cycle_series_from_days(daily_history: dict, start_day: int, end_day: int) -> dict:
    series: dict[str, float] = {}
    for raw_day, raw_val in daily_history.items():
        try:
            day = _parse_dmy(raw_day)
            value = float(raw_val)
        except (TypeError, ValueError):
            continue
        _start, cycle_end = billing_cycle_from_days(day, start_day, end_day)
        key = cycle_end.strftime("%d/%m/%Y")
        series[key] = series.get(key, 0.0) + value
    return {
        key: round(value, 2)
        for key, value in sorted(series.items(), key=lambda kv: _parse_dmy(kv[0]))
    }


def _fetch_contract(client: EvnCskhClient, ma_khang: str, options: dict, today: date) -> dict:
    client.switch_customer(ma_khang)
    if not client.ma_ddo:
        client.fetch_meter_point()
    override = _cycle_override_for(options, ma_khang)
    if override:
        cycle_start, cycle_end = billing_cycle_from_days(today, override[0], override[1])
        daily_rows = client.fetch_daily(start=today - timedelta(days=366), end=today)
    else:
        cycle_start, cycle_end = client.current_billing_cycle(today)
        daily_rows = client.fetch_daily(start=cycle_start, end=min(cycle_end, today))
    monthly_rows = client.fetch_monthly()
    index_rows = client.fetch_meter_index()
    daily_history = {d["NGAY"]: d["DIEN_TTHU"] for d in daily_rows if "NGAY" in d}
    daily_map = {
        day: value
        for day, value in daily_history.items()
        if cycle_start <= _parse_dmy(day) <= min(cycle_end, today)
    }
    monthly_map = {str(d["THANG"]): d["DIEN_TTHU"] for d in monthly_rows if "THANG" in d}
    month_kwh = round(sum(float(v) for v in daily_map.values()), 2) if daily_map else 0
    vat_percent = float(options.get("vat_percent", DEFAULT_VAT_PERCENT))
    if override:
        cycle_series = _cycle_series_from_days(daily_history, override[0], override[1])
    else:
        cycle_series = _cycle_series(index_rows, monthly_map, daily_map, cycle_start, cycle_end)
    return {
        "daily": daily_map,
        "monthly": monthly_map,
        "cycle_series": cycle_series,
        "cycle_start": cycle_start.strftime("%d/%m/%Y"),
        "cycle_end": cycle_end.strftime("%d/%m/%Y"),
        "customer": ma_khang,
        "meter_point": client.ma_ddo,
        "month_kwh": month_kwh,
        "bill": calc_household_bill(month_kwh, vat_percent=vat_percent),
    }


def load_options() -> dict:
    with open(OPTIONS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


class State:
    def __init__(self) -> None:
        self.data: dict = {
            "daily": {},
            "monthly": {},
            "cycle_start": None,
            "cycle_end": None,
            "customer": None,
            "meter_point": None,
        }
        self.error: str | None = None
        self.updated_at: float | None = None


STATE = State()


def poll_loop(options: dict) -> None:
    client = EvnCskhClient(options["phone"], options["password"])
    while True:
        try:
            if client.regional_token is None:
                if not client.refresh():
                    client.login()
                    client.switch_customer()
            today = date.today()
            try:
                customers = client.fetch_customers()
            except Exception:
                client.login()
                customers = client.fetch_customers()
            contracts: dict[str, dict] = {}
            default_ma = client.default_ma_khang or client.ma_khang
            targets = [c["maKhang"] for c in customers if c.get("maKhang")] or ([default_ma] if default_ma else [])
            for ma_khang in targets:
                try:
                    contracts[ma_khang] = _fetch_contract(client, ma_khang, options, today)
                except Exception:
                    client.login()
                    contracts[ma_khang] = _fetch_contract(client, ma_khang, options, today)
            if default_ma:
                client.switch_customer(default_ma)
            current = contracts.get(default_ma) or (next(iter(contracts.values())) if contracts else {})
            STATE.data = {
                **current,
                "contracts": contracts,
            }
            STATE.error = None
            STATE.updated_at = time.time()
        except Exception as err:  # noqa: BLE001
            STATE.error = str(err)
        time.sleep(max(60, int(options.get("scan_interval_minutes", 60)) * 60))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path not in ("/", "/api/data"):
            self.send_response(404)
            self.end_headers()
            return
        payload = json.dumps({
            **STATE.data,
            "error": STATE.error,
            "updated_at": STATE.updated_at,
        }, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, fmt: str, *args) -> None:
        print(fmt % args, flush=True)


def main() -> None:
    options = load_options()
    threading.Thread(target=poll_loop, args=(options,), daemon=True).start()
    server = HTTPServer(("0.0.0.0", 8099), Handler)
    print("EVN CSKH add-on listening on :8099", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
