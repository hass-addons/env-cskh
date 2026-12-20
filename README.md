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
- Mỗi hợp đồng có chu kỳ tính tiền riêng (ví dụ `PA00EXAMPLE1`: 27 tháng trước → 26 tháng này), xác định từ `POST /tracuu/chisothang` (`NGAY_DKY`/`NGAY_CKY`). Có thể override ngày bắt đầu/kết thúc (1–31) theo từng hợp đồng; để trống thì vẫn dùng chu kỳ EVN.
- Mỗi hợp đồng có 10 sensor. Entity id dùng tiếng Anh và mã hợp đồng, ví dụ `sensor.evn_cskh_pa00example2_latest_day`:
  - Ngày mới nhất API trả về, title dạng `Điện năng ngày dd/mm - Thứ ...` (ví dụ `Điện năng ngày 19/12 - Thứ Bảy`). EVN thường công bố chậm, đôi khi sau 0:00 vẫn chỉ có số của ngày kia. Attribute `date` là ngày của số đó, `daily` là các ngày trong chu kỳ hiện tại, `daily_history` ~12 tuần, `weekly` tổng kWh theo tuần — tuần bắt đầu thứ Hai.
  - `Điện năng tháng <n>` với `n` là tháng hiện tại, ví dụ `Điện năng tháng 12` (kWh, tổng các ngày trong chu kỳ tính tiền hiện tại; attribute `cycle_start`, `cycle_end`, `daily` là các ngày của chu kỳ).
  - `Tiền điện tháng <n> (dự kiến)` với `n` là tháng hiện tại, ví dụ `Tiền điện tháng 12 (dự kiến)` (VND, biểu giá sinh hoạt 5 bậc QĐ 2892/QĐ-BCT, 1 hộ, định mức tháng đủ; làm tròn kWh như EVN; đã gồm VAT; tính theo chu kỳ tính tiền hiện tại). Entity id dạng `sensor.evn_cskh_<mã hợp đồng>_estimated_cost`.
  - `Điện năng tháng <n>` với `n` là tháng trước, ví dụ `Điện năng tháng 11` (kWh tháng trước theo API EVN; attribute `monthly` chứa số liệu cả năm, `monthly_series` dạng `MM/YYYY`, `cycle_series` dạng `dd/mm/yyyy` (ngày kết thúc chu kỳ)).
  - `Tiền điện tháng <n>` với `n` là tháng trước, ví dụ `Tiền điện tháng 11` (VND, `TONG_TIEN` trên hóa đơn EVN của tháng trước; attribute `kwh`, `pretax`, `vat_amount`, `cycle_start`/`cycle_end`, `payment_status`. Lấy từ `POST /tracuu/hoadon`).
  - `Hóa đơn tháng`, `Trạng thái thanh toán`, `Ngày thanh toán`, `Kênh thanh toán` lấy từ hóa đơn mới nhất (`NGAY_PHANH`). `Hóa đơn tháng` hiện dạng `11/2026`. `DATT` hiện thành `Đã thanh toán`. Sensor trạng thái có thêm attribute hạn thanh toán, ngày phát hành, kỳ, kWh, tiền nợ, mã hóa đơn. Các sensor này nằm ở mục Diagnostic trên trang device để không xen giữa nhóm điện năng/tiền điện.
  - `Lần poll gần nhất` (`sensor.evn_cskh_<mã hợp đồng>_last_poll`) là datetime lần poll API thành công gần nhất. Hai hợp đồng dùng chung một lần poll nên hiện cùng thời điểm.
  - Trên trang device của từng hợp đồng có 2 ô cấu hình: `Ngày bắt đầu chu kỳ` và `Ngày kết thúc chu kỳ` (1–31). Đặt `0` để dùng lại chu kỳ EVN.
  - Button `Refresh` (`button.evn_cskh_<mã hợp đồng>_refresh`) poll API ngay, không chờ chu kỳ 60 phút. Coordinator lấy dữ liệu tất cả hợp đồng trong một lần, nên Refresh một hợp đồng cũng làm mới các hợp đồng còn lại.

Biểu đồ Lovelace (cần [apexcharts-card](https://github.com/RomRider/apexcharts-card)):
- Biểu đồ ngày: đọc `daily_history` của sensor ngày mới nhất và chỉ vẽ 7 ngày gần nhất.
- Biểu đồ theo chu kỳ: đọc `cycle_series` của sensor điện năng tháng trước (giữ `weekly` / `monthly_series` cho biểu đồ tuần/tháng dương lịch).
- Add-on poll dữ liệu theo chu kỳ và serve JSON tại `http://<HA>:8100/api/data`.

## Cài đặt custom integration

1. Copy `custom_components/evn_cskh` vào `<HA config>/custom_components/evn_cskh`.
2. Restart Home Assistant.
3. Vào **Settings → Devices & services → Add integration → EVN CSKH**.
4. Nhập SĐT + mật khẩu app EVN CSKH, chọn hợp đồng cần theo dõi.
5. Tuỳ chọn: **Configure** trên integration để đổi `%` VAT (mặc định 8). Override chu kỳ ngay trên trang device của từng hợp đồng bằng 2 ô ngày bắt đầu/kết thúc (1–31); đặt `0` để dùng lại chu kỳ EVN. Cũng có thể chỉnh trong **Configure**.
6. Khi tài khoản EVN có hợp đồng mới: mở integration → **Reconfigure**, chọn thêm hợp đồng rồi lưu. Không xóa entry; entity và dashboard của hợp đồng cũ được giữ nguyên.

## Cài đặt add-on

1. Vào **Settings → Apps → Install app → ⋮ → Repositories**. Trên bản HA cũ mục này tên là **Add-ons / Add-on store**.
2. Thêm URL: `https://github.com/hass-addons/env-cskh`.
3. Cài **EVN CSKH Monitor**, điền `phone`, `password`, `scan_interval_minutes`, `vat_percent` (mặc định 8). Tuỳ chọn `cycle_overrides`: mỗi phần tử gồm `ma_khang`, `cycle_start_day`, `cycle_end_day` (1–31). Add-on tự lấy mọi hợp đồng của tài khoản; không có bước chọn hợp đồng.
4. Start add-on. API: `GET http://<HA>:8100/api/data`.

Ví dụ response `/api/data`:

```json
{
  "daily": {"18/12/2026": 29.89, "17/12/2026": 25.43},
  "monthly": {"1": 614, "11": 509},
  "cycle_series": {"29/01/2026": 614, "26/02/2026": 563, "29/12/2026": 419.82},
  "cycle_start": "30/11/2026",
  "cycle_end": "29/12/2026",
  "customer": "PA00EXAMPLE",
  "meter_point": "PA00EXAMPLE001",
  "month_kwh": 385.66,
  "bill": {"kwh": 386, "vat_percent": 8, "pretax": 957284, "vat_amount": 76583, "total": 1033867},
  "contracts": {},
  "error": null,
  "updated_at": 1797679046.84
}
```

`contracts` chứa cùng các trường trên cho từng `maKhang`. Các trường cấp trên cùng vẫn là hợp đồng mặc định lúc đăng nhập.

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
| POST | `/tracuu/chisothang` | Chỉ số công tơ theo tháng; trả `NGAY_DKY`/`NGAY_CKY` để xác định chu kỳ tính tiền (`TU_THANG_NAM`, `DEN_THANG_NAM`: `mm/yyyy`) |
| POST | `/tracuu/hoadon` | Hóa đơn tiền điện; hiện trả 3 hóa đơn gần nhất, gồm `TONG_TIEN`, `SO_TIEN`, `TIEN_GTGT`, `THANG`/`NAM`, `TTRANG_TTOAN`, `NGAY_TTOAN`, `KENH_THANH_TOAN` |

## Dùng thư viện Python

```python
from evn_cskh.client import EvnCskhClient

client = EvnCskhClient("0900000000", "password")
client.login()
for customer in client.fetch_customers():
    client.switch_customer(customer["maKhang"])
    cycle_start, cycle_end = client.current_billing_cycle()
    daily = client.fetch_daily(start=cycle_start)
    monthly = client.fetch_monthly()
    print(customer["maKhang"], cycle_start, cycle_end, len(daily), len(monthly))
```

## Phát triển

- Không cần cài dependency ngoài cho integration/add-on (dùng stdlib + HA core).
- Kiểm tra cú pháp: `python3 -m py_compile custom_components/evn_cskh/*.py evn_cskh/*.py evn_cskh_addon/*.py`.
- Trước mỗi lần commit, chạy toàn bộ test:

```bash
scripts/run_tests.sh
```

`scripts/run_tests.sh` chạy unit test offline trong `tests/`, rồi `scripts/check_live_ha.py`. Script live đọc `.secrets/hass.txt`, kiểm tra sensor EVN, add-on `/api/data` và automation hóa đơn chưa thanh toán. Nếu HA không tới được thì lệnh fail.
