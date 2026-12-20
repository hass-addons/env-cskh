"""Async-free (urllib) client for EVN CSKH daily/monthly electricity consumption.

Flow (captured from EVN CSKH Android app v1.1.261217):
1. POST https://cskh.evn.com.vn/cskh/v1/auth/login
   body {"username": phone, "password": password, "deviceInfo": {...}}
   -> accessToken (15 min JWT), refreshToken (uuid), data.maKhang / data.maDviqly
2. POST /cskh/v1/auth/refresh (cookie XCSKH-Secure-PREF=<refreshToken>)
   body {"refreshToken", "maKhachhang", "donviquanly"} -> new tokens
3. GET /cskh/v1/user/me -> list of contracts (maKhang) for this account
4. GET /cskh/v1/user/switch/{maKhang} -> regional accessToken
5. GET https://apicskhevn.npc.com.vn/api/evn/customers/diemdo -> MA_DDO
6. POST https://apicskhevn.npc.com.vn/api/evn/tracuu/diennangngay
   body {"MA_DVIQLY","MA_DDO","TU_NGAY":"dd/mm/yyyy","DEN_NGAY":"dd/mm/yyyy"}
7. POST https://apicskhevn.npc.com.vn/api/evn/tracuu/diennangthang
   body {"MA_DVIQLY","MA_DDO","MA_KHANG","TU_THANG_NAM":"mm/yyyy","DEN_THANG_NAM":"mm/yyyy"}
8. POST https://apicskhevn.npc.com.vn/api/evn/tracuu/chisothang
   body {"MA_DVIQLY","MA_DDO","MA_KHANG","TU_THANG_NAM":"mm/yyyy","DEN_THANG_NAM":"mm/yyyy"}
   -> billing cycle dates NGAY_DKY / NGAY_CKY (varies per contract)
9. POST https://apicskhevn.npc.com.vn/api/evn/tracuu/hoadon
   body {"MA_DVIQLY","MA_DDO","MA_KHANG","TU_THANG_NAM":"mm/yyyy","DEN_THANG_NAM":"mm/yyyy"}
   -> recent invoices with TONG_TIEN / SO_TIEN / TIEN_GTGT (API currently returns the latest 3)
"""

from __future__ import annotations

import calendar
import datetime as dt
import json
import urllib.error
import urllib.request

EVN_BASE = "https://cskh.evn.com.vn/cskh/v1"
NPC_BASE = "https://apicskhevn.npc.com.vn/api/evn"

COMMON_HEADERS = {
    "accept": "application/json, text/plain, */*",
    "x-client-type": "APP",
    "x-client-channel": "APP",
    "x-app-version": "1.1.261217",
    "content-type": "application/json;charset=UTF-8",
    "user-agent": "okhttp/4.9.2",
}

DEFAULT_DEVICE_ID = "701a240fa9100166"
DEFAULT_DEVICE_TYPE = "Android/OnePlus 13R"


class EvnCskhError(Exception):
    """Base error for EVN CSKH client."""


class EvnAuthError(EvnCskhError):
    """Authentication / token error."""


class EvnCskhClient:
    """EVN CSKH API client (central auth + regional consumption APIs)."""

    def __init__(
        self,
        phone: str,
        password: str,
        device_id: str = DEFAULT_DEVICE_ID,
        device_type: str = DEFAULT_DEVICE_TYPE,
    ) -> None:
        self.phone = phone
        self.password = password
        self.device_id = device_id
        self.device_type = device_type
        self.access_token: str | None = None
        self.refresh_token: str | None = None
        self.regional_token: str | None = None
        self.ma_khang: str | None = None
        self.ma_dviqly: str | None = None
        self.ma_ddo: str | None = None
        # Contract selected at login (used for token refresh).
        self.default_ma_khang: str | None = None
        self.default_ma_dviqly: str | None = None
        # Billing cycle anchor (day of month the cycle ends) per contract, cached per day.
        self._billing_end_day: int | None = None
        self._billing_day_key: tuple[str, dt.date] | None = None

    def _request(
        self,
        method: str,
        url: str,
        body: dict | None = None,
        token: str | None = None,
        extra_headers: dict | None = None,
    ) -> tuple[int, object]:
        headers = dict(COMMON_HEADERS)
        if token:
            headers["authorization"] = f"Bearer {token}"
        if extra_headers:
            headers.update(extra_headers)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                text = resp.read().decode("utf-8")
                status = resp.status
        except urllib.error.HTTPError as err:
            text = err.read().decode("utf-8", errors="replace")
            status = err.code
        try:
            return status, json.loads(text)
        except json.JSONDecodeError:
            return status, text

    def login(self) -> None:
        status, payload = self._request("POST", f"{EVN_BASE}/auth/login", {
            "username": self.phone,
            "password": self.password,
            "deviceInfo": {
                "deviceId": self.device_id,
                "deviceType": self.device_type,
                "clientType": "APP",
            },
        })
        if status != 200 or not isinstance(payload, dict) or not payload.get("success"):
            raise EvnAuthError(f"Login failed ({status}): {payload}")
        data = payload["data"]
        self.access_token = data["accessToken"]
        self.refresh_token = data.get("refreshToken")
        info = data.get("data") or {}
        self.ma_khang = info.get("maKhang")
        self.ma_dviqly = info.get("maDviqly")
        if not self.ma_khang or not self.ma_dviqly:
            raise EvnAuthError("Login response missing maKhang/maDviqly")
        self.default_ma_khang = self.ma_khang
        self.default_ma_dviqly = self.ma_dviqly
        self.regional_token = None
        self.ma_ddo = None

    def refresh(self) -> bool:
        if (not self.refresh_token or not self.default_ma_khang
                or not self.default_ma_dviqly):
            return False
        status, payload = self._request(
            "POST",
            f"{EVN_BASE}/auth/refresh",
            {
                "refreshToken": self.refresh_token,
                "maKhachhang": self.default_ma_khang,
                "donviquanly": self.default_ma_dviqly,
            },
            extra_headers={"cookie": f"XCSKH-Secure-PREF={self.refresh_token}"},
        )
        if status != 200 or not isinstance(payload, dict) or not payload.get("success"):
            return False
        data = payload.get("data") or {}
        if not data.get("accessToken"):
            return False
        self.access_token = data["accessToken"]
        self.refresh_token = data.get("refreshToken") or self.refresh_token
        return True

    def ensure_session(self) -> None:
        if not self.access_token and not self.refresh():
            self.login()

    def fetch_customers(self) -> list[dict]:
        """List all contracts (maKhang) linked to this account."""
        self.ensure_session()
        status, payload = self._request("GET", f"{EVN_BASE}/user/me",
                                        token=self.access_token)
        if status == 401 and self.refresh():
            status, payload = self._request("GET", f"{EVN_BASE}/user/me",
                                            token=self.access_token)
        if status != 200 or not isinstance(payload, dict) or not payload.get("success"):
            raise EvnCskhError(f"user/me failed ({status}): {payload}")
        return payload.get("data") or []

    def switch_customer(self, ma_khang: str | None = None) -> str:
        self.ensure_session()
        target = ma_khang or self.ma_khang
        status, payload = self._request("GET", f"{EVN_BASE}/user/switch/{target}",
                                        token=self.access_token)
        if status != 200 or not isinstance(payload, dict) or not payload.get("success"):
            raise EvnAuthError(f"Switch customer failed ({status}): {payload}")
        token = (payload.get("data") or {}).get("accessToken")
        if not token:
            raise EvnAuthError("Switch response missing accessToken")
        if target != self.ma_khang:
            self.ma_khang = target
            self.ma_ddo = None
        self.regional_token = token
        return token

    def fetch_meter_point(self) -> dict:
        if not self.regional_token:
            self.switch_customer()
        status, payload = self._request("GET", f"{NPC_BASE}/customers/diemdo",
                                        token=self.regional_token)
        if status != 200 or not isinstance(payload, dict) or not payload.get("success"):
            raise EvnCskhError(f"diemdo failed ({status}): {payload}")
        items = payload.get("data") or []
        if not items:
            raise EvnCskhError("No measurement point found")
        item = items[0]
        self.ma_ddo = item.get("MA_DDO")
        self.ma_dviqly = item.get("MA_DVIQLY") or self.ma_dviqly
        self.ma_khang = item.get("MA_KHANG") or self.ma_khang
        return item

    def _post_npc(self, path: str, body: dict) -> list[dict]:
        if not self.regional_token:
            self.switch_customer()
        status, payload = self._request("POST", f"{NPC_BASE}/{path}", body,
                                        token=self.regional_token)
        if status == 401:
            # Regional token expired -> re-switch once.
            self.switch_customer()
            status, payload = self._request("POST", f"{NPC_BASE}/{path}", body,
                                            token=self.regional_token)
        if status != 200 or not isinstance(payload, dict) or not payload.get("success"):
            raise EvnCskhError(f"{path} failed ({status}): {payload}")
        return payload.get("data") or []

    def fetch_daily(self, start: dt.date | None = None, end: dt.date | None = None) -> list[dict]:
        """Daily consumption between start and end (inclusive), default current month."""
        if not self.ma_ddo:
            self.fetch_meter_point()
        today = dt.date.today()
        start = start or today.replace(day=1)
        end = end or today
        return self._post_npc("tracuu/diennangngay", {
            "MA_DVIQLY": self.ma_dviqly,
            "MA_DDO": self.ma_ddo,
            "TU_NGAY": start.strftime("%d/%m/%Y"),
            "DEN_NGAY": end.strftime("%d/%m/%Y"),
        })

    def fetch_monthly(self, year: int | None = None) -> list[dict]:
        """Monthly consumption for the whole year."""
        if not self.ma_ddo:
            self.fetch_meter_point()
        year = year or dt.date.today().year
        return self._post_npc("tracuu/diennangthang", {
            "MA_DVIQLY": self.ma_dviqly,
            "MA_DDO": self.ma_ddo,
            "MA_KHANG": self.ma_khang,
            "TU_THANG_NAM": f"01/{year}",
            "DEN_THANG_NAM": f"12/{year}",
        })

    def fetch_meter_index(self, year: int | None = None) -> list[dict]:
        """Monthly meter index records with billing cycle dates (NGAY_DKY, NGAY_CKY)."""
        if not self.ma_ddo:
            self.fetch_meter_point()
        year = year or dt.date.today().year
        return self._post_npc("tracuu/chisothang", {
            "MA_DVIQLY": self.ma_dviqly,
            "MA_DDO": self.ma_ddo,
            "MA_KHANG": self.ma_khang,
            "TU_THANG_NAM": f"01/{year}",
            "DEN_THANG_NAM": f"12/{year}",
        })

    def fetch_invoices(self, year: int | None = None) -> list[dict]:
        """Recent monthly invoices. EVN currently returns the latest 3 records."""
        if not self.ma_ddo:
            self.fetch_meter_point()
        year = year or dt.date.today().year
        return self._post_npc("tracuu/hoadon", {
            "MA_DVIQLY": self.ma_dviqly,
            "MA_DDO": self.ma_ddo,
            "MA_KHANG": self.ma_khang,
            "TU_THANG_NAM": f"01/{year}",
            "DEN_THANG_NAM": f"12/{year}",
        })

    def current_billing_cycle(self, today: dt.date | None = None) -> tuple[dt.date, dt.date]:
        """Return (start, end) of the current billing cycle for the active contract.

        Billing cycle dates come from `tracuu/chisothang` (NGAY_DKY, NGAY_CKY) and
        differ per contract, e.g. 27th previous month -> 26th this month. When the
        current month has no index yet, the cycle is inferred from the latest
        available record's anchor day (`end.day`).
        """
        today = today or dt.date.today()
        if not self.ma_ddo:
            self.fetch_meter_point()
        cache_ok = self._billing_day_key == (self.ma_khang, today)
        if not cache_ok:
            self._billing_end_day = None
            records = self.fetch_meter_index(today.year)
            if not records:
                # Fall back to previous year if January/early-year data is missing.
                records = self.fetch_meter_index(today.year - 1)
            end_day = None
            ordered = sorted(
                records,
                key=lambda r: (
                    int(r.get("NAM") or 0),
                    int(r.get("THANG") or 0),
                    dt.datetime.strptime(r["NGAY_DKY"], "%d/%m/%Y")
                    if r.get("NGAY_DKY") else dt.datetime.min,
                    1 if r.get("LOAI_CHISO") == "DDK" else 0,
                ),
                reverse=True,
            )
            for rec in ordered:
                ngay_cky = rec.get("NGAY_CKY")
                if not ngay_cky:
                    continue
                try:
                    end_day = dt.datetime.strptime(ngay_cky, "%d/%m/%Y").day
                except ValueError:
                    continue
                break
            if end_day is not None:
                self._billing_end_day = end_day
                self._billing_day_key = (self.ma_khang, today)
        if self._billing_end_day is None:
            # No index data at all: fall back to calendar month.
            start = today.replace(day=1)
            last = calendar.monthrange(today.year, today.month)[1]
            return start, today.replace(day=last)
        return billing_cycle_for(today, self._billing_end_day)


def billing_cycle_for(today: dt.date, end_day: int) -> tuple[dt.date, dt.date]:
    """Return (start, end) of the billing cycle containing `today`.

    A cycle ends on day `end_day` of a month (clamped to that month's length),
    so a cycle ending on the 26th runs 27th previous month -> 26th this month.
    """
    def clamp(year: int, month: int) -> dt.date:
        return dt.date(year, month, min(end_day, calendar.monthrange(year, month)[1]))

    if today.day <= min(end_day, calendar.monthrange(today.year, today.month)[1]):
        end = clamp(today.year, today.month)
        prev_year, prev_month = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        start = clamp(prev_year, prev_month) + dt.timedelta(days=1)
    else:
        next_year, next_month = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
        end = clamp(next_year, next_month)
        start = clamp(today.year, today.month) + dt.timedelta(days=1)
    return start, end


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    month += delta
    while month < 1:
        month += 12
        year -= 1
    while month > 12:
        month -= 12
        year += 1
    return year, month


def _clamp_day(year: int, month: int, day: int) -> dt.date:
    return dt.date(year, month, min(int(day), calendar.monthrange(year, month)[1]))


def parse_cycle_day(value) -> int | None:
    """Return a day of month 1-31, or None when the override is empty."""
    if value in (None, "", 0, 0.0):
        return None
    try:
        day = int(float(value))
    except (TypeError, ValueError):
        return None
    if 1 <= day <= 31:
        return day
    return None


def billing_cycle_from_days(today: dt.date, start_day: int, end_day: int) -> tuple[dt.date, dt.date]:
    """Return (start, end) of the cycle containing `today` for start/end days of month.

    When start_day > end_day the cycle wraps across months (30th -> 29th).
    When start_day <= end_day the cycle stays in one month (1st -> 31st).
    Days are clamped to the length of the month.
    """
    start_day = int(start_day)
    end_day = int(end_day)
    this_start = _clamp_day(today.year, today.month, start_day)
    this_end = _clamp_day(today.year, today.month, end_day)
    if start_day > end_day:
        if today <= this_end:
            prev_year, prev_month = _shift_month(today.year, today.month, -1)
            return _clamp_day(prev_year, prev_month, start_day), this_end
        next_year, next_month = _shift_month(today.year, today.month, 1)
        return this_start, _clamp_day(next_year, next_month, end_day)
    if today < this_start:
        prev_year, prev_month = _shift_month(today.year, today.month, -1)
        return (
            _clamp_day(prev_year, prev_month, start_day),
            _clamp_day(prev_year, prev_month, end_day),
        )
    return this_start, this_end
