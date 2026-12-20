"""Offline tests for EVN CSKH billing, cycles, invoices, and repo hygiene."""

from __future__ import annotations

import importlib.util
import json
import py_compile
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path

from ha_stubs import install_ha_stubs

ROOT = Path(__file__).resolve().parents[1]
CLIENT_PATHS = (
    ROOT / "custom_components/evn_cskh/evn_client.py",
    ROOT / "evn_cskh/client.py",
    ROOT / "evn_cskh_addon/client.py",
)
BILLING_PATHS = (
    ROOT / "custom_components/evn_cskh/billing.py",
    ROOT / "evn_cskh/billing.py",
    ROOT / "evn_cskh_addon/billing.py",
)
PYTHON_GLOBS = (
    "custom_components/evn_cskh/*.py",
    "evn_cskh/*.py",
    "evn_cskh_addon/*.py",
    "scripts/*.py",
    "tests/*.py",
)


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def load_integration():
    install_ha_stubs()
    custom = str(ROOT / "custom_components")
    if custom not in sys.path:
        sys.path.insert(0, custom)
    import evn_cskh
    import evn_cskh.sensor as sensor

    return evn_cskh, sensor


class CompileTests(unittest.TestCase):
    def test_python_files_compile(self):
        files = []
        for pattern in PYTHON_GLOBS:
            files.extend(sorted(ROOT.glob(pattern)))
        self.assertTrue(files)
        for path in files:
            py_compile.compile(str(path), doraise=True)


class BillingTests(unittest.TestCase):
    def test_household_bill_tiers_and_vat(self):
        for index, path in enumerate(BILLING_PATHS):
            billing = load_module(path, f"billing_{index}")
            zero = billing.calc_household_bill(0)
            self.assertEqual(zero["kwh"], 0)
            self.assertEqual(zero["total"], 0)

            first = billing.calc_household_bill(100)
            self.assertEqual(first["kwh"], 100)
            self.assertEqual(first["pretax"], 190100)
            self.assertEqual(first["vat_amount"], 15208)
            self.assertEqual(first["total"], 205308)

            rounded = billing.calc_household_bill(385.66)
            self.assertEqual(rounded["kwh"], 386)
            self.assertEqual(rounded["tiers"][0]["kwh"], 100)
            self.assertEqual(rounded["tiers"][1]["kwh"], 100)
            self.assertEqual(rounded["tiers"][2]["kwh"], 186)


class CycleTests(unittest.TestCase):
    def test_cycle_helpers_match_across_copies(self):
        modules = [load_module(path, f"client_{index}") for index, path in enumerate(CLIENT_PATHS)]
        today = date(2026, 12, 20)
        for module in modules:
            start, end = module.billing_cycle_for(today, 26)
            self.assertEqual((start, end), (date(2026, 11, 27), date(2026, 12, 26)))

            wrap = module.billing_cycle_from_days(today, 30, 29)
            self.assertEqual(wrap, (date(2026, 11, 30), date(2026, 12, 29)))

            calendar_month = module.billing_cycle_from_days(today, 1, 31)
            self.assertEqual(calendar_month, (date(2026, 12, 1), date(2026, 12, 31)))

            self.assertIsNone(module.parse_cycle_day(0))
            self.assertIsNone(module.parse_cycle_day(""))
            self.assertEqual(module.parse_cycle_day(31), 31)
            self.assertIsNone(module.parse_cycle_day(32))


class InvoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.integration, cls.sensor = load_integration()

    def test_latest_invoice_uses_issued_date(self):
        data = {
            "invoices": [
                {"month": 10, "year": 2026, "issued": "2026-11-02T00:00:00", "payment_status": "DATT"},
                {"month": 11, "year": 2026, "issued": "2026-12-02T00:00:00", "payment_status": "CTT"},
            ]
        }
        latest = self.sensor._latest_invoice(data)
        self.assertEqual(latest["month"], 11)
        self.assertEqual(self.sensor._payment_status_label("DATT"), "Đã thanh toán")
        self.assertEqual(self.sensor._payment_status_label("CTT"), "CTT")
        self.assertIsNone(self.sensor._payment_status_label(None))
        self.assertEqual(f"{int(latest['month'])}/{int(latest['year'])}", "11/2026")

    def test_ordered_contracts_keeps_default_first(self):
        previous = ["PA00DEFAULT", "PA00SECOND"]
        selected = ["PA00NEW", "PA00SECOND", "PA00DEFAULT"]
        self.assertEqual(
            self.integration.ordered_contracts(previous, selected),
            ["PA00DEFAULT", "PA00SECOND", "PA00NEW"],
        )
        self.assertEqual(
            self.integration.ordered_contracts(previous, ["PA00DEFAULT", "PA00NEW"]),
            ["PA00DEFAULT", "PA00NEW"],
        )

    def test_invoice_public_drops_customer_fields(self):
        public = self.integration._invoice_public(
            {
                "THANG": "11",
                "NAM": "2026",
                "TONG_TIEN": "1490136",
                "DIEN_TTHU": 509,
                "NGAY_PHANH": "2026-12-02T00:00:00",
                "TTRANG_TTOAN": "DATT",
                "ID_HDON": "INVTEST001",
                "TEN_KHANG": "Example Customer",
                "DIA_CHI": "Example Street",
            }
        )
        self.assertIsNotNone(public)
        self.assertEqual(public["month"], 11)
        self.assertEqual(public["year"], 2026)
        self.assertEqual(public["total"], 1490136)
        self.assertEqual(public["invoice_id"], "INVTEST001")
        self.assertNotIn("TEN_KHANG", public)
        self.assertNotIn("DIA_CHI", public)
        self.assertNotIn("Example Customer", public.values())


class TranslationTests(unittest.TestCase):
    def test_translation_files_are_valid_and_aligned(self):
        folder = ROOT / "custom_components/evn_cskh/translations"
        english = json.loads((folder / "en.json").read_text())
        vietnamese = json.loads((folder / "vi.json").read_text())
        self.assertEqual(set(english), set(vietnamese))
        self.assertEqual(
            set(english["config"]["step"]["user"]["data"]),
            set(vietnamese["config"]["step"]["user"]["data"]),
        )
        self.assertEqual(
            set(english["config"]["step"]["reconfigure_contracts"]["data"]),
            set(vietnamese["config"]["step"]["reconfigure_contracts"]["data"]),
        )
        self.assertIn("default_contract_required", english["config"]["error"])
        self.assertIn("default_contract_required", vietnamese["config"]["error"])
        self.assertIn("reconfigure_successful", english["config"]["abort"])
        self.assertIn("reconfigure_successful", vietnamese["config"]["abort"])


class AddonConfigTests(unittest.TestCase):
    def test_addon_schema_contains_cycle_overrides(self):
        text = (ROOT / "evn_cskh_addon/config.yaml").read_text()
        self.assertIn("cycle_overrides:", text)
        self.assertIn("cycle_start_day: int(1,31)", text)
        self.assertIn("cycle_end_day: int(1,31)", text)
        self.assertIn('version: "0.1.3"', text)


class HygieneTests(unittest.TestCase):
    def test_secrets_are_ignored_and_not_tracked(self):
        ignored = subprocess.run(
            ["git", "check-ignore", "-q", ".secrets/"],
            cwd=ROOT,
            check=False,
        )
        self.assertEqual(ignored.returncode, 0)
        tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True)
        self.assertNotIn(".secrets/", tracked)
        self.assertNotRegex(tracked, r"(^|\n)\.secrets/")

    def test_tracked_files_do_not_contain_local_secrets(self):
        secrets_dir = ROOT / ".secrets"
        if not secrets_dir.exists():
            self.skipTest("no local secrets to compare")
        needles = []
        for path in secrets_dir.rglob("*"):
            if not path.is_file():
                continue
            for raw in path.read_text(errors="ignore").splitlines():
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if " / " in line:
                    user, password = line.split(" / ", 1)
                    if password:
                        needles.append(password)
                    if user and user not in {"admin", "root"}:
                        needles.append(user)
                elif "=" in line and not line.startswith("http"):
                    needles.append(line.split("=", 1)[1].strip())
        needles = [item for item in needles if len(item) >= 6]
        tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines()
        leaked = []
        for relative in tracked:
            text = (ROOT / relative).read_text(errors="ignore")
            if any(needle in text for needle in needles):
                leaked.append(relative)
        self.assertEqual(leaked, [])


if __name__ == "__main__":
    unittest.main()
