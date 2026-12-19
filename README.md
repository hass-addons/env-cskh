# EVN CSKH cho Home Assistant

Theo dõi điện năng tiêu thụ ngày/tháng từ EVN CSKH (EVN HANOI/NPC/CPC...) trong Home Assistant.

Repo gồm:
- `custom_components/evn_cskh/` — custom integration (config flow + sensor) cho Home Assistant.
- `evn_cskh/` — thư viện Python độc lập (chỉ dùng stdlib, không dependency ngoài).
- `evn_cskh_addon/` — Home Assistant add-on (Docker, HTTP JSON API tại `/api/data`).
- `repository.yaml` — khai báo add-on repository cho Supervisor.

## Tính năng

- Đăng nhập bằng SĐT/mật khẩu EVN CSKH, tự refresh token (JWT 15 phút).
- Liệt kê và chọn nhiều hợp đồng (`maKhang`) trên cùng tài khoản qua `GET /user/me`.
- Mỗi hợp đồng có 3 sensor:
  - `Điện năng hôm nay` (kWh, fallback ngày gần nhất nếu EVN chưa công bố hôm nay; attribute `daily` là tháng hiện tại, `daily_history` ~12 tuần, `weekly` tổng kWh theo tuần — tuần bắt đầu thứ Hai).
  - `Điện năng tháng này` (kWh, tổng các ngày trong tháng).
  - `Tiền điện tháng này` (VND, biểu giá sinh hoạt 5 bậc QĐ 2892/QĐ-BCT, 1 hộ, định mức tháng đủ; làm tròn kWh như EVN; đã gồm VAT).
  - `Điện năng tháng trước` (kWh tháng trước theo API EVN; attribute `monthly` chứa số liệu cả năm, `monthly_series` dạng `MM/YYYY` dùng cho biểu đồ).

Biểu đồ Lovelace (cần [apexcharts-card](https://github.com/RomRider/apexcharts-card)): dùng `data_generator` đọc attribute `weekly` / `monthly_series`.
- Add-on poll dữ liệu theo chu kỳ và serve JSON tại `http://<HA>:8100/api/data`.

## Cài đặt custom integration

1. Copy `custom_components/evn_cskh` vào `<HA config>/custom_components/evn_cskh`.
2. Restart Home Assistant.
3. Vào **Settings → Devices & services → Add integration → EVN CSKH**.
4. Nhập SĐT + mật khẩu app EVN CSKH, chọn hợp đồng cần theo dõi.
5. Tuỳ chọn: **Configure** trên integration để đổi `%` VAT (mặc định 8).

## Cài đặt add-on

1. Vào **Settings → Add-ons → Add-on store → ⋮ → Repositories**.
2. Thêm URL: `https://github.com/hass-addons/env-cskh`.
3. Cài **EVN CSKH Monitor**, điền `phone`, `password`, `scan_interval_minutes`, `vat_percent` (mặc định 8).
4. Start add-on. API: `GET http://<HA>:8100/api/data`.

Ví dụ response `/api/data`:

```json
{
  "daily": {"18/12/2026": 29.89, "17/12/2026": 25.43},
  "monthly": {"1": 614, "11": 509},
  "customer": "PA00EXAMPLE",
  "meter_point": "PA00EXAMPLE001",
  "month_kwh": 385.66,
  "bill": {"kwh": 386, "vat_percent": 8, "pretax": 957284, "vat_amount": 76583, "total": 1033867},
  "error": null,
  "updated_at": 1797679046.84
}
```

## API EVN CSKH đã dùng

Base trung tâm: `https://cskh.evn.com.vn/cskh/v1`

| Method | Path | Mục đích |
|---|---|---|
| POST | `/auth/login` | Đăng nhập, nhận `accessToken`, `refreshToken`, `maKhang`, `maDviqly` |
| POST | `/auth/refresh` | Refresh token; bắt buộc header `x-deviceid` và cookie `XCSKH-Secure-PREF=<refreshToken>` |
| GET | `/user/me` | Danh sách hợp đồng của tài khoản |
| GET | `/user/switch/{maKhang}` | Lấy regional token cho hợp đồng |

Base khu vực (ví dụ NPC): `https://apicskhevn.npc.com.vn/api/evn`

| Method | Path | Mục đích |
|---|---|---|
| GET | `/customers/diemdo` | Lấy `MA_DDO` (điểm đo) |
| POST | `/tracuu/diennangngay` | Điện năng theo ngày (`TU_NGAY`, `DEN_NGAY`: `dd/mm/yyyy`) |
| POST | `/tracuu/diennangthang` | Điện năng theo tháng (`TU_THANG_NAM`, `DEN_THANG_NAM`: `mm/yyyy`) |

## Dùng thư viện Python

```python
from evn_cskh.client import EvnCskhClient

client = EvnCskhClient("0900000000", "password")
client.login()
for customer in client.fetch_customers():
    client.switch_customer(customer["maKhang"])
    daily = client.fetch_daily()
    monthly = client.fetch_monthly()
    print(customer["maKhang"], len(daily), len(monthly))
```

## Phát triển

- Không cần cài dependency ngoài cho integration/add-on (dùng stdlib + HA core).
- Kiểm tra cú pháp: `python3 -m py_compile custom_components/evn_cskh/*.py evn_cskh/*.py evn_cskh_addon/*.py`.
