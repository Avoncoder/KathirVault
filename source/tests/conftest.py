"""Test helpers. Fake customers only."""
import datetime as dt
import json
import shutil
from pathlib import Path

import pytest
from openpyxl import Workbook

from kvdocs import importer
from kvdocs.config import APP_ROOT, AppConfig
from kvdocs.mapping import Profile

# A made-up CRM layout with a title row above the headers.
HEADERS = ["Cust ID", "Consumer No", "Customer Name", "State", "Address Line", "City", "Mobile",
           "System kW", "Phase", "Panel Brand", "Panel Type", "Panel Wp", "Panel Serials",
           "Inverter Brand", "Inverter kW", "Inverter SN", "Installed On", "Tariff",
           "Voltage", "Load W", "Meter No", "Circle", "Email", "Alt Mobile", "Bank", "Account",
           "IFSC", "Inverter Phase", "Plant Type", "No of Panels", "Payment Mode"]

PROFILE_COLUMNS = {
    "consumer_no": ["Consumer No"], "customer_name": ["Customer Name"], "state": ["State"],
    "address": ["Address Line", "City"], "premises_address": ["Address Line", "City"],
    "phone": ["Mobile"], "capacity_kw": ["System kW"], "phase": ["Phase"],
    "module_make": ["Panel Brand"], "module_type": ["Panel Type"], "module_watts": ["Panel Wp"],
    "module_serials": ["Panel Serials"], "inverter_make": ["Inverter Brand"],
    "inverter_capacity": ["Inverter kW"], "inverter_serial": ["Inverter SN"],
    "completion_date": ["Installed On"], "meter_no_make": ["Meter No"], "circle": ["Circle"],
    "email": ["Email"], "alt_phone": ["Alt Mobile"], "bank_name": ["Bank"], "bank_account": ["Account"],
    "bank_ifsc": ["IFSC"], "inverter_phase": ["Inverter Phase"], "plant_type": ["Plant Type"],
    "module_count": ["No of Panels"], "payment_mode": ["Payment Mode"],
}

FAKE_LAT = "10.015900"


def fake_fetch(query):
    """Pretend online lookup: knows only the fake town, not the fake street."""
    if query.startswith("Testpuram"):
        return [{"lat": FAKE_LAT, "lon": "76.341900"}]
    return []


@pytest.fixture(autouse=True)
def no_internet(monkeypatch):
    from kvdocs import geo
    monkeypatch.setattr(geo, "fetch", fake_fetch)
    monkeypatch.setattr(geo.Geocoder, "PAUSE", 0)


def customer(cno, name="Test Customer", state="Kerala", n_panels=6, watts=540, kw=3, prefix="AS26TEST",
             **over):
    serials = ", ".join(f"{prefix}{cno[-4:]}{i:03d}" for i in range(n_panels))
    rec = {"Cust ID": f"C-{cno[-4:]}", "Consumer No": int(cno) if cno.isdigit() and cno[0] != "0" else cno,
           "Customer Name": name, "State": state, "Address Line": "12 Fake Street", "City": "Testpuram",
           "Mobile": "9000000001", "System kW": kw, "Phase": "Single", "Panel Brand": "Adani",
           "Panel Type": "Mono PERC", "Panel Wp": watts, "Panel Serials": serials,
           "Inverter Brand": "FakeInv", "Inverter kW": "3 kW", "Inverter SN": f"INV{cno[-6:]} - 3kw",
           "Installed On": dt.datetime(2026, 10, 1), "Tariff": "LT-1A", "Voltage": "230 V",
           "Load W": 4000, "Meter No": "MTR123 FakeMeter", "Circle": "Testcircle",
           "Email": "test@example.com", "Alt Mobile": None, "Bank": None, "Account": None, "IFSC": None,
           "Inverter Phase": "Single", "Plant Type": "Ongrid", "No of Panels": n_panels, "Payment Mode": "Cash"}
    rec.update(over)
    return rec


def write_export(path: Path, records, headers=HEADERS, title=True):
    wb = Workbook()
    ws = wb.active
    ws.title = "Export"
    if title:
        ws.append(["Customer export (fake data)"])
    ws.append(headers)
    for r in records:
        ws.append([r.get(h) for h in headers])
    wb.save(path)
    return path


@pytest.fixture
def cfg(tmp_path):
    """A complete copy of the tool's config in a temp folder; data goes there too."""
    shutil.copytree(APP_ROOT / "config", tmp_path / "config",
                    ignore=shutil.ignore_patterns("mappings", "sld", "datasheet", "bis"))
    for lib in ("datasheet", "bis"):                               # real files stay out; tests add fake ones
        (tmp_path / "config" / "states" / "kerala" / lib).mkdir()
    sld_dir = tmp_path / "config" / "states" / "kerala" / "sld"   # small fake SLD set, not the real 19 MB
    sld_dir.mkdir()
    add_sld(sld_dir, "3 KW 6 PANELS 3KW INVERTER 1 PHASE.pdf")     # fits the default fake customer
    # Never touch the real sheet or folders: every path chosen in the tool is reset to the temp copy.
    app_file = tmp_path / "config" / "app.json"
    app = json.loads(app_file.read_text(encoding="utf-8"))
    for sid in app["paths"]:
        app["paths"][sid] = {"data_dir": f"data/{sid}", "output_dir": f"output/{sid}"}
    for k in ("signature_dir", "unassigned_file", "mapping_dir"):
        if k in app and Path(app[k]).is_absolute():
            app.pop(k)
    app_file.write_text(json.dumps(app), encoding="utf-8")
    c = AppConfig(tmp_path)
    for st in c.states.values():                                   # last guard: stop if anything points outside
        for p in (st.data_dir, st.output_dir, st.sheet_path(), st.eb_pdf_dir, st.invoice_pdf_dir, st.geotag_dir):
            assert p is None or str(tmp_path) in str(p), f"test would touch a real path: {p}"
    return c


def add_sld(folder, *names):
    """Fake SLD PDFs: only the name matters to the tool; content differs per name."""
    for n in names:
        (Path(folder) / n).write_bytes(b"%PDF-1.4 fake SLD " + n.encode())


@pytest.fixture
def profile():
    return Profile(name="FakeCRM", columns=dict(PROFILE_COLUMNS), known_headers=list(HEADERS),
                   sheet="Export", header_row=2)


def import_file(cfg, profile, path, accept_all=True):
    raw = importer.read_raw(path, "Export")
    _, rows = importer.table(raw, profile.header_row)
    plan = importer.plan_import(cfg, profile, rows, Path(path).name)
    accepted = {c.key for c in plan.changes} if accept_all else set()
    importer.apply_import(cfg, plan, accepted)
    return plan


EB_VALUES = {"section": "Testsection", "tariff_category": "LT-1A",
             "supply_voltage": "Single Phase", "phase": "Single", "connected_load_w": "4000"}


def set_eb(cfg, state_id, cno, **over):
    """Stands in for the EB PDF reader (step 2)."""
    from kvdocs.store import WorkingSheet
    ws = WorkingSheet(cfg.states[state_id].data_dir, [f.id for f in cfg.fields], cfg.states[state_id].sheet_path())
    rows = ws.load()
    rows[cno].update({**EB_VALUES, **over})
    ws.save(rows)


class FakePdf:
    def __init__(self, fail_on=None):
        self.fail_on = fail_on
        self.calls = 0

    def convert(self, docx, pdf):
        self.calls += 1
        if self.fail_on and self.calls == self.fail_on:
            raise RuntimeError("simulated Word failure")
        Path(pdf).write_bytes(b"%PDF-1.4 fake")
        return "fake"

    def close(self):
        pass
