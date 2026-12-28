"""Tamil Nadu as its own state (27 Nov 2026): TNEB service PDF text, own sheet columns,
Tiruppur / other-district Biparty choice, long date, dashboard counts customers."""
import datetime as dt

import pytest

from kvdocs import checks, dashboard, tn_eb, values as V
from kvdocs.config import AppConfig, condition_holds, sheet_field_ids

# Shape of the TNEB "SERVICE DETAILS" text as pypdf reads it (fake person and numbers).
TNEB_TEXT = """CONSUMER NAME:A.SAMPLE KUMAR CONSUMER NUMBER: 030000000123
 REGION  03-Coimbatore PHASE  1  SLAB RATE
 CIRCLE  435-Metro  SANCTIONED LOAD 3 KW  FromUnit ToUnit Rate (Rs.)
 SECTION 023-KAVUNDAPALAYAM TEMPORARILY REDUCEDLOAD
 DISTRIBUTION 001-SAMPLE NAGAR METER NUMBER  12345678
 AADHAR Updated  TARIFF CODE  LA1A / DOMESTIC
"""


def test_tneb_service_details_values():
    v = tn_eb.parse(TNEB_TEXT)
    assert v["consumer_no"] == "030000000123"
    assert v["eb_name"] == "A.SAMPLE KUMAR"
    assert (v["section_code"], v["section"]) == ("023", "KAVUNDAPALAYAM")
    assert (v["phase"], v["supply_voltage"]) == ("Single", "Single Phase")
    assert v["tariff_category"] == "LA1A"
    assert v["connected_load_w"] == "3000"


def test_tneb_eleven_digit_number_and_scanned_pdf():
    assert tn_eb.parse(TNEB_TEXT.replace("030000000123", "03000000123"))["consumer_no"] == "03000000123"
    with pytest.raises(V.Unclear):
        tn_eb.parse("   ")
    with pytest.raises(V.Unclear, match="tariff code"):
        tn_eb.parse(TNEB_TEXT.replace("TARIFF CODE", "TARIF"))


def test_not_in_condition_needs_a_value():
    tiruppur = {"field": "district", "not_in": ["Tiruppur", "Tirupur"]}
    assert condition_holds(tiruppur, {"district": "Salem"})
    assert not condition_holds(tiruppur, {"district": "TIRUPPUR"})
    assert not condition_holds(tiruppur, {"district": ""})       # empty is not "another district"


def test_long_date():
    assert checks.long_date(dt.date(2026, 11, 24)) == "24th Nov 2026"
    assert [checks.long_date(dt.date(2026, 1, d)) for d in (1, 2, 3, 11, 12, 13, 21, 22, 23, 31)] == [
        "1st Jan 2026", "2nd Jan 2026", "3rd Jan 2026", "11th Jan 2026", "12th Jan 2026", "13th Jan 2026",
        "21st Jan 2026", "22nd Jan 2026", "23rd Jan 2026", "31st Jan 2026"]


def test_state_own_fields_are_not_added_to_other_states(tmp_path):
    import json, shutil
    from pathlib import Path
    here = Path(__file__).resolve()
    src = next((p / "config" for p in (here.parents[1], here.parents[2])
                if (p / "config" / "states" / "tamil_nadu" / "fields.json").is_file()), None)
    if src is None:
        pytest.skip("company config not next to the source")
    root = tmp_path / "app"
    (root / "config" / "states").mkdir(parents=True)
    shutil.copy(src / "fields.json", root / "config" / "fields.json")
    for sid in ("kerala", "tamil_nadu"):
        d = root / "config" / "states" / sid
        d.mkdir()
        shutil.copy(src / "states" / sid / "state.json", d / "state.json")
        if (src / "states" / sid / "fields.json").is_file():
            shutil.copy(src / "states" / sid / "fields.json", d / "fields.json")
    app = {"states": ["kerala", "tamil_nadu"],
           "paths": {s: {"data_dir": f"data/{s}", "output_dir": f"output/{s}"} for s in ("kerala", "tamil_nadu")}}
    (root / "config" / "app.json").write_text(json.dumps(app), encoding="utf-8")
    cfg = AppConfig(root)
    ke, tn = cfg.states["kerala"], cfg.states["tamil_nadu"]
    assert "district" not in sheet_field_ids(cfg, ke) and "district" in sheet_field_ids(cfg, tn)
    assert set(sheet_field_ids(cfg, ke)) == {f.id for f in cfg.common_fields}
    assert (tn.eb_reader, tn.post_bill) == ("tneb", None)
    assert (ke.eb_reader, ke.post_bill) == ("kseb", "kseb")


def test_dashboard_counts_customers_not_documents():
    today = dt.date(2026, 11, 27)
    made = {"111": {"wcr": [{"created_at": "2026-11-27 10:00"}], "quotation": [{"created_at": "2026-11-27 10:01"}],
                    "geotag": [{"created_at": "2026-11-26 09:00"}]},
            "222": {"wcr": [{"created_at": "2026-11-26 12:00"}]}}
    s = dashboard.summary({}, {}, made, [], [], today=today)
    assert s["made_week"] == 2                       # two customers (not four documents)
    per = dict(s["per_day"])
    assert per[today] == 1 and per[today - dt.timedelta(days=1)] == 2


@pytest.mark.parametrize("address, district, pin, want", [
    ("D NO C19, TANK STREET, COIMBATORE, Tamil Nadu 641035", "Coimbatore", "641035", "D NO C19, TANK STREET"),
    ("C M PALAYAM,COIMBATORE-641035", "Coimbatore", "641035", "C M PALAYAM"),
    ("5/88, PATTUTHURAI PO, Salem, Tamil Nadu, 636 112, India", "Salem", "636112", "5/88, PATTUTHURAI PO"),
    ("No 1, Test Street, Test Nagar", "Salem", "641001", "No 1, Test Street, Test Nagar"),     # nothing repeated
    ("12, Salem Main Road, Erode - 638001", "Salem", "638001", "12, Salem Main Road, Erode"),  # Erode is not the district
    ("Salem", "Salem", "636112", "Salem"),                                                     # never emptied
])
def test_address_without_repeated_district_and_pin(address, district, pin, want):
    assert checks.clean_address(address, district, pin) == (want, "")


def test_pin_left_inside_the_address_is_reported():
    a, note = checks.clean_address("Plot 641035, Gandhi Road, Coimbatore", "Coimbatore", "641035")
    assert a == "Plot 641035, Gandhi Road" and "still has the PIN 641035" in note


def test_kerala_address_untouched():
    from types import SimpleNamespace
    from kvdocs.config import Field
    cfg = SimpleNamespace(fields=[Field("address", "Customer address")], app={})
    ctx, _ = checks.build_context({"address": "SAMPLE HOUSE, KOCHI - 682001"}, cfg)      # no district / PIN columns
    assert ctx["address"] == "SAMPLE HOUSE, KOCHI - 682001"
    ctx, _ = checks.build_context({"address": "SAMPLE HOUSE, SALEM - 636001", "district": "Salem", "pincode": "636001"}, cfg)
    assert ctx["address"] == "SAMPLE HOUSE"

def test_tamil_nadu_does_not_read_or_keep_supply_voltage_and_load(tmp_path):
    """No TN document prints them: not in the TN sheet, not read from the service PDF (Kerala still reads all five)."""
    import json, shutil
    from pathlib import Path
    from kvdocs import eb
    here = Path(__file__).resolve()
    src = next((p / "config" for p in (here.parents[1], here.parents[2])
                if (p / "config" / "states" / "tamil_nadu" / "fields.json").is_file()), None)
    if src is None:
        pytest.skip("company config not next to the source")
    root = tmp_path / "app"
    shutil.copytree(src / "states", root / "config" / "states", ignore=shutil.ignore_patterns("bis", "sld", "datasheet"))
    shutil.copy(src / "fields.json", root / "config" / "fields.json")
    for sid in ("kerala", "tamil_nadu"):
        for d in ("bis", "sld", "datasheet"):
            (root / "config" / "states" / sid / d).mkdir(exist_ok=True)
    (root / "config" / "app.json").write_text(json.dumps({"states": ["kerala", "tamil_nadu"], "paths": {
        s: {"data_dir": f"data/{s}", "output_dir": f"output/{s}"} for s in ("kerala", "tamil_nadu")}}), encoding="utf-8")
    cfg = AppConfig(root)
    tn, ke = cfg.states["tamil_nadu"], cfg.states["kerala"]
    assert eb.read_fields(tn) == ["section", "tariff_category", "phase"]
    assert eb.read_fields(ke) == ["section", "tariff_category", "supply_voltage", "phase", "connected_load_w"]
    assert "supply_voltage" not in tn.field_ids and "connected_load_w" not in tn.field_ids
    assert "supply_voltage" in ke.field_ids
    from kvdocs.config import open_sheet
    sh = open_sheet(cfg, tn)
    sh.save({"031000000001": {"consumer_no": "031000000001", "customer_name": "T", "district": "Salem"}})
    rows = sh.load()
    rows["031000000001"].update(eb.tn_eb.parse(TNEB_TEXT.replace("030000000123", "031000000001")) if hasattr(eb, "tn_eb") else {})
    from kvdocs import tn_eb
    rows["031000000001"].update({k: v for k, v in tn_eb.parse(TNEB_TEXT).items() if k in eb.read_fields(tn)})
    sh.save(rows)
    from openpyxl import load_workbook
    heads = [c.value for c in next(load_workbook(tn.sheet_path(), read_only=True).worksheets[0].iter_rows(max_row=1))]
    assert "Supply voltage" not in heads and "Connected load (W)" not in heads


def test_biparty_does_not_need_eb_pdf_or_serials(tmp_path):
    """TN Biparty Agreement uses inverter_capacity and is not blocked by missing EB PDF (tariff, phase, section, circle)."""
    import json, shutil
    from pathlib import Path
    here = Path(__file__).resolve()
    src = next((p / "config" for p in (here.parents[1], here.parents[2])
                if (p / "config" / "states" / "tamil_nadu" / "catalog.json").is_file()), None)
    if src is None:
        pytest.skip("company config not next to the source")
    root = tmp_path / "app"
    shutil.copytree(src / "states", root / "config" / "states", ignore=shutil.ignore_patterns("bis", "sld", "datasheet"))
    shutil.copy(src / "fields.json", root / "config" / "fields.json")
    for sid in ("kerala", "tamil_nadu"):
        for d in ("bis", "sld", "datasheet"):
            (root / "config" / "states" / sid / d).mkdir(exist_ok=True)
    (root / "config" / "app.json").write_text(json.dumps({"states": ["kerala", "tamil_nadu"], "paths": {
        s: {"data_dir": f"data/{s}", "output_dir": f"output/{s}"} for s in ("kerala", "tamil_nadu")}}), encoding="utf-8")
    cfg = AppConfig(root)
    tn = cfg.states["tamil_nadu"]
    row = {
        "consumer_no": "031000000001", "customer_name": "Test Customer", "address": "12 Gandhi Rd",
        "district": "Salem", "pincode": "636001", "capacity_kw": "3",
        "module_make": "Adani", "module_type": "Topcon", "module_model": "AS-540",
        "module_watts": "540", "module_efficiency": "21.5",
        "inverter_make": "Deye", "inverter_capacity": "3", "inverter_model": "SUN-3K",
        "system_cost": "180000", "eb_status": "no EB PDF",
    }
    docs = [tn.doc("biparty"), tn.doc("wcr"), tn.doc("net_meter")]
    index = checks.SerialIndex({row["consumer_no"]: row}, tn)
    tn.require_eb_pdf = True
    ev = checks.evaluate(row, tn, cfg, index, docs)
    assert ev["base"] == []
    assert ev["docs"]["biparty"] == []
    assert checks.NO_EB_PDF in ev["docs"]["wcr"]
    assert checks.NO_EB_PDF in ev["docs"]["net_meter"]
    assert not checks.needs_eb_pdf(tn.doc("biparty"), tn, cfg)
    assert checks.needs_eb_pdf(tn.doc("wcr"), tn, cfg)
    assert checks.needs_eb_pdf(tn.doc("net_meter"), tn, cfg)

    # When require_eb_pdf is False, missing EB PDF does not add NO_EB_PDF to wcr/net_meter
    tn.require_eb_pdf = False
    ev_opt = checks.evaluate(row, tn, cfg, index, docs)
    assert checks.NO_EB_PDF not in ev_opt["docs"]["wcr"]
    assert checks.NO_EB_PDF not in ev_opt["docs"]["net_meter"]


def test_sheet_auto_detects_header_row_below_group_titles(tmp_path):
    """WorkingSheet finds Consumer number on any header row (e.g. row 2 under group titles) and preserves row 1."""
    from openpyxl import Workbook, load_workbook
    from kvdocs.store import WorkingSheet
    p = tmp_path / "tn.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append([None, None, "BI -PARTY Agreement"])
    ws.append(["Consumer number", "Customer name", "District", "Section (EB)"])
    ws.append(["054030151372", "N.S.ARUNACHALAM", "Sivaganga", "KARAIKUDI"])
    wb.save(p)

    sh = WorkingSheet(tmp_path, ["consumer_no", "customer_name", "district"], path=p)
    assert sh.missing_columns() == []
    rows = sh.load()
    assert list(rows.keys()) == ["054030151372"]
    assert rows["054030151372"]["customer_name"] == "N.S.ARUNACHALAM"

    rows["887876876876"] = {"consumer_no": "887876876876", "customer_name": "mani", "district": "Salem"}
    sh.save(rows)
    reloaded = WorkingSheet(tmp_path, ["consumer_no", "customer_name", "district"], path=p).load()
    assert set(reloaded.keys()) == {"054030151372", "887876876876"}
    ws2 = load_workbook(p, read_only=True).worksheets[0]
    first_row = list(ws2.iter_rows(max_row=1, values_only=True))[0]
    assert first_row[2] == "BI -PARTY Agreement"
