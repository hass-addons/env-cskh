# EVN CSKH Monitor

Polls daily/monthly electricity usage from EVN CSKH and serves JSON on port 8100.

## Configuration

| Option | Description |
| --- | --- |
| `phone` | EVN CSKH app phone number |
| `password` | EVN CSKH app password |
| `scan_interval_minutes` | Poll interval, 5–1440 minutes (default 60) |
| `vat_percent` | VAT percent used for estimated bills (default 8) |
| `cycle_overrides` | Optional per-contract cycle days. Each item has `ma_khang`, `cycle_start_day`, `cycle_end_day` (1–31) |

The app logs in with the phone/password and polls every contract returned by EVN. There is no contract picker in the app UI.

## Usage

1. Start the app.
2. Open `http://<HA>:8100/api/data`.

`contracts` contains the same fields for each `maKhang`. Top-level fields remain the default contract from login.
