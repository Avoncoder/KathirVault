"""EB PDF reader. Fake KSEB-style bills only."""
import fitz  # PyMuPDF: only used here to write fake PDFs; the tool reads with pypdf
import pytest

from kvdocs import eb
from kvdocs import values as V
from kvdocs.store import WorkingSheet
from tests.conftest import customer, import_file, write_export
from tests.test_checks_generate import status

K1, K2 = "1000000000001", "1000000000002"

BILL = """KERALA STATE ELECTRICITY BOARD LIMITED
DEMAND CUM DISCONNECTION NOTICE
Section        [9001]-Electrical Section Testsection    Phone# 0000-0000000    Customer Care 1912
Consumer# {cno} Reg. Mob# 900xxxx001  Regular CC Bill(PostPaid)
Name & Mailing Address
{name}
12 FAKE STREET, TESTPURAM P.O
For redressing complaints/grievance approach the concerned CGRF
Bill# 9001260000001    Bill Area A01/01    DTR TEST
Billing Period    7/2026[Bi-Monthly]    Tariff/Phase LT-1/{phase} Pole# T-1
Contract Demand (Nil) VA [75% : 0KV, 130% : 0KV] Connected Load {load} Watts    Security Deposit Rs.100.00
Meter# FAKE000001
"""


def bill(cno=K1, name="ANIL KUMAR TEST", phase="Single", load="6325"):
    return BILL.format(cno=cno, name=name, phase=phase, load=load)


def write_pdf(path, text):
    doc = fitz.open()
    page = doc.new_page()
    if text:
        page.insert_text((30, 40), text, fontsize=7)
    doc.save(str(path))
    return path


def test_parse_reads_exactly_what_is_printed():
    v = eb.parse(bill(phase="Three"))
    assert v == {"consumer_no": K1, "section_code": "9001", "section": "Testsection",
                 "eb_name": "ANIL KUMAR TEST", "eb_address": "12 FAKE STREET, TESTPURAM P.O",
                 "tariff_category": "LT-1", "supply_voltage": "Three Phase", "phase": "Three",
                 "connected_load_w": "6325"}


def test_parse_reports_what_is_missing():
    with pytest.raises(V.Unclear, match="connected load"):
        eb.parse(bill().replace("Connected Load 6325 Watts", ""))
    with pytest.raises(V.Unclear, match="scanned"):
        eb.parse("   ")


@pytest.fixture
def eb_setup(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, "Anil Kumar Test"),
                                                                 customer(K2, "Beena Test")]))
    folder = tmp_path / "eb"
    folder.mkdir()
    st = cfg.states["kerala"]
    st.eb_pdf_dir = folder
    return cfg, st, folder


def row(cfg, cno):
    return WorkingSheet(cfg.states["kerala"].data_dir, [f.id for f in cfg.fields], cfg.states["kerala"].sheet_path()).load()[cno]


def test_pdf_found_by_consumer_number_inside_not_file_name(eb_setup):
    cfg, st, folder = eb_setup
    write_pdf(folder / "some random name.pdf", bill())
    eb.sync(cfg, st)
    r = row(cfg, K1)
    assert (r["circle"], r["section"], r["tariff_category"], r["supply_voltage"], r["phase"], r["connected_load_w"]) == \
        ("Testcircle", "Testsection", "LT-1", "Single Phase", "Single", "6325")
    assert r["eb_status"] == "read" and r["eb_file"] == "some random name.pdf"
    assert status(cfg, K1) == "OK"
    assert "no EB PDF found" in status(cfg, K2)


def test_name_on_bill_differs_needs_confirmation(eb_setup):
    cfg, st, folder = eb_setup
    write_pdf(folder / "a.pdf", bill(name="SOMEONE ELSE"))
    eb.sync(cfg, st)
    assert "name on EB PDF is 'SOMEONE ELSE'" in status(cfg, K1)
    eb.confirm(cfg, st, K1, {k: row(cfg, K1)[k] for k in ["section", "tariff_category",
                                                           "supply_voltage", "connected_load_w"]})
    assert status(cfg, K1) == "OK"
    write_pdf(folder / "b.pdf", bill(name="SOMEONE ELSE", load="1"))   # confirmed rows are left alone
    eb.sync(cfg, st)
    assert row(cfg, K1)["connected_load_w"] == "6325"


def test_circle_comes_from_crm(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, "Anil Kumar Test", Circle=None)]))
    folder = tmp_path / "eb"
    folder.mkdir()
    st = cfg.states["kerala"]
    st.eb_pdf_dir = folder
    write_pdf(folder / "a.pdf", bill())
    eb.sync(cfg, st)
    assert row(cfg, K1)["section"] == "Testsection" and row(cfg, K1)["circle"] == ""
    assert "circle/section missing" in status(cfg, K1)


def test_duplicate_pdfs(eb_setup):
    cfg, st, folder = eb_setup
    write_pdf(folder / "a.pdf", bill())
    write_pdf(folder / "a (1).pdf", bill())                     # same bill twice is fine
    write_pdf(folder / "c.pdf", bill(cno=K2, name="BEENA TEST"))
    write_pdf(folder / "d.pdf", bill(cno=K2, name="BEENA TEST", load="999"))
    eb.sync(cfg, st)
    assert status(cfg, K1) == "OK"
    assert "two EB PDFs with different values" in status(cfg, K2)


def set_cells(cfg, cno, **vals):
    ws = WorkingSheet(cfg.states["kerala"].data_dir, [f.id for f in cfg.fields], cfg.states["kerala"].sheet_path())
    rows = ws.load()
    rows[cno].update(vals)
    ws.save(rows)


def test_sheet_values_win_no_pdf_needed(eb_setup):
    cfg, st, folder = eb_setup
    set_cells(cfg, K2, section="Handsection", tariff_category="LT-1A", supply_voltage="Single Phase",
              phase="Single", connected_load_w="3000")
    eb.sync(cfg, st)                                     # K2 has no PDF at all
    assert status(cfg, K2) == "OK" and row(cfg, K2)["eb_status"] == "from sheet"


def test_pdf_fills_only_empty_cells(eb_setup):
    cfg, st, folder = eb_setup
    set_cells(cfg, K1, connected_load_w="5000")          # typed by hand
    write_pdf(folder / "a.pdf", bill())                  # PDF says 6325
    eb.sync(cfg, st)
    r = row(cfg, K1)
    assert r["connected_load_w"] == "5000" and r["section"] == "Testsection" and r["tariff_category"] == "LT-1"
    write_pdf(folder / "b.pdf", bill(load="1"))          # later PDFs never overwrite the sheet
    eb.sync(cfg, st)
    assert row(cfg, K1)["connected_load_w"] == "5000" and status(cfg, K1) == "OK"


def test_phase_comes_from_bill_not_crm(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, "Anil Kumar Test", Phase="Three")]))
    assert row(cfg, K1)["phase"] == ""                            # the CRM value is not taken
    folder = tmp_path / "eb"
    folder.mkdir()
    st = cfg.states["kerala"]
    st.eb_pdf_dir = folder
    write_pdf(folder / "a.pdf", bill(phase="Single"))
    eb.sync(cfg, st)
    assert (row(cfg, K1)["phase"], row(cfg, K1)["supply_voltage"]) == ("Single", "Single Phase")


def test_phase_and_supply_voltage_must_agree(eb_setup):
    cfg, st, folder = eb_setup
    set_cells(cfg, K2, section="S", tariff_category="LT-1A", supply_voltage="Three Phase",
              phase="Single", connected_load_w="3000")              # typed by hand, different
    eb.sync(cfg, st)
    assert "Phase is 'Single' but Supply voltage is 'Three Phase'" in status(cfg, K2)


def test_old_cached_reading_without_phase_is_read_again(eb_setup):
    import json
    cfg, st, folder = eb_setup
    write_pdf(folder / "a.pdf", bill())
    eb.scan_folder(st)
    cache_file = st.data_dir / "eb_cache.json"
    cache = json.loads(cache_file.read_text(encoding="utf-8"))
    for e in cache.values():
        e["values"].pop("phase")                                    # as saved by the older tool
    cache_file.write_text(json.dumps(cache), encoding="utf-8")
    eb.sync(cfg, st)
    assert row(cfg, K1)["phase"] == "Single"


def test_latitude_in_sheet_is_not_looked_up(eb_setup, monkeypatch):
    from kvdocs import generate, geo
    from tests.conftest import FakePdf
    cfg, st, folder = eb_setup
    write_pdf(folder / "a.pdf", bill())
    set_cells(cfg, K1, gps="10.5000")
    monkeypatch.setattr(geo, "fetch", lambda q: pytest.fail("looked up online"))
    res = generate.run_batch(cfg, "kerala", [K1], ["net_meter_agreement"], pdf_maker=FakePdf())[0]
    assert res.ok, res.problems and row(cfg, K1)["gps"] == "10.5000"


def test_scanned_pdf_is_listed_not_read(eb_setup):
    cfg, st, folder = eb_setup
    write_pdf(folder / "scan.pdf", "")
    unread = eb.sync(cfg, st)
    assert unread == ["scan.pdf: scanned PDF (no text), not read"]
    assert "no EB PDF found" in status(cfg, K1)


def test_start_uses_eb_values(eb_setup):
    from kvdocs import generate
    from tests.conftest import FakePdf
    cfg, st, folder = eb_setup
    write_pdf(folder / "a.pdf", bill())
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr", "net_meter_agreement"], pdf_maker=FakePdf())[0]
    assert res.ok, res.problems
