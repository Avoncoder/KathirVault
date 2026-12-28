"""Second sheet tab (30 Nov 2026): customers who need only the Warranty Card sit on their own tab,
a separate list on the Customers page, never mixed with the main sheet. Fake customers only."""
import json
import shutil
from pathlib import Path

import pytest
from openpyxl import load_workbook

from kvdocs import checks
from kvdocs.config import AppConfig, open_sheet, tab_columns


def _company_config():
    here = Path(__file__).resolve()
    for p in (here.parents[1], here.parents[2]):
        if (p / "config" / "states" / "kerala" / "catalog.json").is_file():
            return p / "config"
    pytest.skip("company config not next to the source")


@pytest.fixture()
def app(tmp_path):
    src = _company_config()
    root = tmp_path / "app"
    shutil.copytree(src / "states", root / "config" / "states", ignore=shutil.ignore_patterns("bis", "sld", "datasheet"))
    shutil.copy(src / "fields.json", root / "config" / "fields.json")
    for sid in ("kerala", "tamil_nadu"):         # libraries are not needed here
        for d in ("bis", "sld", "datasheet"):
            (root / "config" / "states" / sid / d).mkdir(exist_ok=True)
    (root / "config" / "app.json").write_text(json.dumps({
        "states": ["kerala", "tamil_nadu"],
        "paths": {s: {"data_dir": f"data/{s}", "output_dir": f"output/{s}"} for s in ("kerala", "tamil_nadu")}}),
        encoding="utf-8")
    return root


def kerala(root):
    cfg = AppConfig(root)
    return cfg, cfg.states["kerala"]


MAIN = {"consumer_no": "1140000000001", "customer_name": "MAIN ONE", "circle": "Testcircle", "capacity_kw": "3"}
TAB = {"consumer_no": "1140000000002", "customer_name": "CARD ONLY", "capacity_kw": "3", "_tab": "Warranty Card"}


def test_tab_headings_come_from_state_json(app):
    cfg, st = kerala(app)
    assert st.second_tab["name"] == "Warranty Card"
    cols = tab_columns(st)
    assert "inverter_serial" in cols and "commissioning_date" in cols and "invoice_no" in cols
    assert "bank_ifsc" not in cols and "consumer_no" not in cols


def test_two_lists_are_saved_to_their_own_tab(app):
    cfg, st = kerala(app)
    sheet = open_sheet(cfg, st)
    sheet.save({MAIN["consumer_no"]: dict(MAIN), TAB["consumer_no"]: dict(TAB)})
    wb = load_workbook(st.sheet_path())
    assert len(wb.sheetnames) == 2 and wb.sheetnames[1] == "Warranty Card"
    main = [str(c.value) for c in wb.worksheets[0]["A"] if c.value]
    tab = [str(c.value) for c in wb["Warranty Card"]["A"] if c.value]
    assert "1140000000001" in main and "1140000000002" not in main
    assert tab[1:] == ["1140000000002"]
    header = [c.value for c in wb["Warranty Card"][1]]
    assert header[0] == "Consumer number" and "Invoice date" in header and "Bank IFSC code" not in header
    rows = open_sheet(cfg, st).load()
    assert not rows["1140000000001"].get("_tab") and rows["1140000000002"]["_tab"] == "Warranty Card"


def test_changing_the_tab_does_not_touch_the_main_tab(app):
    cfg, st = kerala(app)
    open_sheet(cfg, st).save({MAIN["consumer_no"]: dict(MAIN), TAB["consumer_no"]: dict(TAB)})
    wb = load_workbook(st.sheet_path())
    before = [[c.value for c in r] for r in wb.worksheets[0].iter_rows()]
    sheet = open_sheet(cfg, st)
    rows = sheet.load()
    rows["1140000000002"]["invoice_no"] = "KA/100"
    sheet.save(rows)
    wb = load_workbook(st.sheet_path())
    assert [[c.value for c in r] for r in wb.worksheets[0].iter_rows()] == before
    hdr = [c.value for c in wb["Warranty Card"][1]]
    row = [c.value for c in wb["Warranty Card"][2]]
    assert row[hdr.index("KathirVault invoice number")] == "KA/100"


def test_older_sheet_gets_the_tab_and_keeps_its_rows(app):
    cfg, st = kerala(app)
    plain = open_sheet(cfg, st)
    plain.tab, plain.tab_columns = None, []          # a sheet made before this feature
    plain.save({MAIN["consumer_no"]: dict(MAIN)})
    assert len(load_workbook(st.sheet_path()).sheetnames) == 1
    open_sheet(cfg, st).ensure_tab()
    wb = load_workbook(st.sheet_path())
    assert len(wb.sheetnames) == 2 and wb.sheetnames[1] == "Warranty Card"
    assert open_sheet(cfg, st).load()["1140000000001"]["customer_name"] == "MAIN ONE"


def test_same_number_on_both_tabs_is_stopped_not_guessed(app):
    cfg, st = kerala(app)
    sheet = open_sheet(cfg, st)
    sheet.save({MAIN["consumer_no"]: dict(MAIN)})
    wb = load_workbook(st.sheet_path())
    ws = wb["Warranty Card"]
    ws.append([MAIN["consumer_no"], "SAME NUMBER"])
    wb.save(st.sheet_path())
    rows = open_sheet(cfg, st).load()
    assert "main sheet and on the Warranty Card tab" in rows[MAIN["consumer_no"]]["_sheet_problem"]
    assert rows[MAIN["consumer_no"]]["customer_name"] == "MAIN ONE"


def test_a_tab_customer_only_gets_the_warranty_card(app):
    cfg, st = kerala(app)
    row = {**TAB, "payment_mode": "Loan"}
    ev = checks.evaluate(row, st, cfg, checks.SerialIndex({}, st), st.catalog)
    for d in st.catalog:
        if d.id == "warranty_card":
            assert ev["docs"][d.id] is not None
        else:
            assert ev["docs"][d.id] is None, d.id          # not offered, never "needs attention"
    assert "no EB PDF" not in " ".join(ev["base"])        # no EB PDF is read or needed for the tab
    main = checks.evaluate(dict(MAIN), st, cfg, checks.SerialIndex({}, st), st.catalog)
    assert main["docs"]["wcr"] is not None


def test_customers_page_keeps_the_two_lists_apart(app):
    from kvdocs.webapi import Api
    cfg, st = kerala(app)
    open_sheet(cfg, st).save({MAIN["consumer_no"]: dict(MAIN), TAB["consumer_no"]: dict(TAB)})
    api = Api(app)
    main = api.customers("kerala", [], "All", "", "main")
    tab = api.customers("kerala", ["warranty_card"], "All", "", "warranty")
    assert [r["cno"] for r in main["rows"]] == ["1140000000001"]
    assert [r["cno"] for r in tab["rows"]] == ["1140000000002"]
    assert main["counts"] == tab["counts"] == {"main": 1, "warranty": 1}
    assert tab["tab"] == "warranty" and tab["tab_name"] == "Warranty Card" and tab["tab_doc_ready"]
    dash = api.dashboard("kerala", [])
    assert dash["ready"] <= 1                               # the tab's customer is not on the dashboard


def test_tamil_nadu_has_the_tab_and_its_warranty_card(app):
    from kvdocs.webapi import Api
    cfg = AppConfig(app)
    tn = cfg.states["tamil_nadu"]
    assert tn.second_tab["name"] == "Warranty Card"
    cols = tab_columns(tn)
    assert "district" in cols and "pincode" in cols and "commissioning_date" in cols
    c = Api(app).customers("tamil_nadu", [], "All", "", "warranty")
    assert c["tab"] == "warranty" and c["tab_doc_ready"]

def test_import_never_changes_the_tab(cfg, profile, tmp_path):
    from kvdocs import importer
    from tests.conftest import customer, import_file, write_export
    st = cfg.states["kerala"]
    k1 = "1149990000011"
    sheet = open_sheet(cfg, st)
    sheet.save({k1: {"consumer_no": k1, "customer_name": "CARD ONLY", "_tab": "Warranty Card"}})
    path = write_export(tmp_path / "x.xlsx", [customer(k1, "CARD ONLY CRM", Mobile="9111111111")])
    raw = importer.read_raw(path, "Export")
    _, rows = importer.table(raw, profile.header_row)
    plan = importer.plan_import(cfg, profile, rows, "x.xlsx")
    assert any("Warranty Card tab" in p and k1 in p for p in plan.problems)
    assert not plan.new and not plan.changes
    after = open_sheet(cfg, st).load()[k1]
    assert after["customer_name"] == "CARD ONLY" and after["_tab"] == "Warranty Card"