"""EVN CSKH add-on: polls daily/monthly consumption and serves JSON + MQTT discovery."""
from __future__ import annotations

import json
import os
import threading
import time
import calendar
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

from billing import DEFAULT_VAT_PERCENT, calc_household_bill
from client import EvnCskhClient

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
                if not client.ma_ddo:
                    client.fetch_meter_point()
                cycle_start, cycle_end = client.current_billing_cycle(today)
                daily = client.fetch_daily(start=cycle_start, end=min(cycle_end, today))
            except Exception:
                client.login()
                client.switch_customer()
                if not client.ma_ddo:
                    client.fetch_meter_point()
                cycle_start, cycle_end = client.current_billing_cycle(today)
                daily = client.fetch_daily(start=cycle_start, end=min(cycle_end, today))
            monthly = client.fetch_monthly()
            index_rows = client.fetch_meter_index()
            daily_map = {d["NGAY"]: d["DIEN_TTHU"] for d in daily if "NGAY" in d}
            monthly_map = {str(d["THANG"]): d["DIEN_TTHU"] for d in monthly if "THANG" in d}
            month_kwh = round(sum(daily_map.values()), 2) if daily_map else 0
            vat_percent = float(options.get("vat_percent", DEFAULT_VAT_PERCENT))
            STATE.data = {
                "daily": daily_map,
                "monthly": monthly_map,
                "cycle_series": _cycle_series(index_rows, monthly_map, daily_map, cycle_start, cycle_end),
                "cycle_start": cycle_start.strftime("%d/%m/%Y"),
                "cycle_end": cycle_end.strftime("%d/%m/%Y"),
                "customer": client.ma_khang,
                "meter_point": client.ma_ddo,
                "month_kwh": month_kwh,
                "bill": calc_household_bill(month_kwh, vat_percent=vat_percent),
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
