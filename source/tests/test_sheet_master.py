"""The working sheet is the master: staff can type customers in Excel, with or without the CRM."""
import datetime as dt

from openpyxl import load_workbook
from openpyxl.styles import PatternFill

from kvdocs import generate
from kvdocs.store import WorkingSheet
from tests.conftest import FakePdf, customer, import_file, set_eb, write_export
from tests.test_checks_generate import status

K1, K2 = "1000000000001", "1000000000002"


def sheet(cfg):
    return WorkingSheet(cfg.states["kerala"].data_dir, [f.id for f in cfg.fields], cfg.states["kerala"].sheet_path())


def type_row(cfg, values: dict):
    """Like a person typing a new row in Excel, using the column headings."""
    ws_file = sheet(cfg)
    ws_file.create_blank()
    wb = load_workbook(ws_file.path)
    ws = wb.worksheets[0]
    heads = [c.value for c in ws[1]]
    n = ws.max_row + 1
    for label, v in values.items():
        ws.cell(row=n, column=heads.index(label) + 1, value=v)
    wb.save(ws_file.path)
    return n


MANUAL = {"Consumer number": int(K2), "Customer name": "Manual Test", "Circle": "Testcircle",
          "Customer address": "12 Fake Street, Testpuram", "Address where the system is installed": "12 Fake Street, Testpuram",
          "Contact number": 9000000001, "Installed capacity (kW)": 3, "Phase": "Single", "Panel make": "Adani",
          "Panel type": "Mono PERC", "Watts per panel (Wp)": 540, "Number of panels": 6,
          "Panel serial numbers": ", ".join(f"AS26MAN{i:03d}" for i in range(6)),
          "Inverter make": "FakeInv", "Inverter capacity": "3 kW",
          "Inverter serial numbers (e.g. SN1 - 2kw, SN2 - 1kw)": "INVMAN1 - 3kw",
          "Installation completed on": dt.datetime(2026, 10, 1), "Solar meter number & make": "MTR1 Fake"}


def test_blank_sheet_has_readable_headings(cfg):
    sheet(cfg).create_blank()
    heads = [c.value for c in load_workbook(sheet(cfg).path).worksheets[0][1]]
    assert heads[0] == "Consumer number" and "Customer email" in heads and "Section (EB)" in heads
    assert not {"EB note", "GPS note", "Last changed", "EB PDF file"} & set(heads)    # kept in the tool's notes


def test_bookkeeping_kept_outside_the_sheet(cfg):
    type_row(cfg, MANUAL)
    s = sheet(cfg)
    rows = s.load()
    rows[K2].update(eb_status="confirmed", eb_note="checked by staff")
    s.save(rows)
    assert sheet(cfg).load()[K2]["eb_status"] == "confirmed"
    heads = [c.value for c in load_workbook(s.path).worksheets[0][1]]
    assert "EB status" not in heads and s.notes_path.exists()


def test_customer_typed_by_hand_gets_documents(cfg):
    type_row(cfg, MANUAL)
    set_eb(cfg, "kerala", K2)
    row = sheet(cfg).load()[K2]
    assert row["capacity_kw"] == "3" and row["completion_date"] == "01-10-2026" and row["phone"] == "9000000001"
    res = generate.run_batch(cfg, "kerala", [K2], ["wcr", "net_meter_agreement"], pdf_maker=FakePdf())[0]
    assert res.ok, res.problems


def test_crm_import_keeps_hand_rows_and_formatting(cfg, profile, tmp_path):
    n = type_row(cfg, MANUAL)
    wb = load_workbook(sheet(cfg).path)
    wb.worksheets[0].cell(row=n, column=2).fill = PatternFill("solid", fgColor="FFFF00")
    wb.worksheets[0].cell(row=1, column=60, value="Staff remarks")
    wb.worksheets[0].cell(row=n, column=60, value="call before visit")
    wb.save(sheet(cfg).path)
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1)]))
    rows = sheet(cfg).load()
    assert set(rows) == {K1, K2} and rows[K2]["Staff remarks"] == "call before visit"
    ws = load_workbook(sheet(cfg).path).worksheets[0]
    assert ws.cell(row=n, column=2).fill.fgColor.rgb.endswith("FFFF00")


def test_edit_saved_in_excel_meanwhile_is_not_undone(cfg):
    n = type_row(cfg, MANUAL)
    s = sheet(cfg)
    rows = s.load()                                       # tool reads (e.g. Start begins)
    wb = load_workbook(s.path)                            # staff fix the phone in Excel and save
    heads = [c.value for c in wb.worksheets[0][1]]
    wb.worksheets[0].cell(row=n, column=heads.index("Contact number") + 1, value="9111111111")
    wb.save(s.path)
    rows[K2]["section"] = "Fromtool"                      # tool saves what it changed
    s.save(rows)
    after = sheet(cfg).load()[K2]
    assert after["phone"] == "9111111111" and after["section"] == "Fromtool"


def test_eb_values_typed_by_hand_without_eb_folder(cfg):
    from kvdocs import eb
    type_row(cfg, MANUAL)
    st = cfg.states["kerala"]
    st.eb_pdf_dir = None
    set_eb(cfg, "kerala", K2)
    eb.sync(cfg, st)
    assert sheet(cfg).load()[K2]["eb_status"] == "from sheet" and "EB" not in status(cfg, K2)


def test_same_consumer_twice_on_sheet_stops(cfg):
    type_row(cfg, MANUAL)
    type_row(cfg, {**MANUAL, "Customer name": "Someone Else"})
    set_eb(cfg, "kerala", K2)
    assert "on two rows of the working sheet" in status(cfg, K2)


def test_consumer_number_lost_digits_is_reported(cfg):
    type_row(cfg, {**MANUAL, "Consumer number": "1.00000E+12"})
    assert any("scientific notation" in r.get("_sheet_problem", "") for r in sheet(cfg).load().values())
