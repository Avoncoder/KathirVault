import os
from pathlib import Path

import docx
import pytest

from kvdocs import checks, generate
from kvdocs.store import DocRecord, ExceptionList, WorkingSheet
from tests.conftest import FakePdf, customer, import_file, set_eb, write_export

K1, K2 = "1000000000001", "1000000000002"
DOCS = ["wcr", "net_meter_agreement"]


def status(cfg, cno):
    st = cfg.states["kerala"]
    rows = WorkingSheet(st.data_dir, [f.id for f in cfg.fields], st.sheet_path()).load()
    docs = [d for d in st.catalog if not d.error]       # greyed-out documents can't be ticked
    ev = checks.evaluate(rows[cno], st, cfg, checks.SerialIndex(rows, st), docs)
    return checks.status_text(ev, docs)


@pytest.fixture
def ready(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, "Anil Kumar Test")]))
    set_eb(cfg, "kerala", K1)
    return cfg


def test_catalog_entries_are_valid(cfg):
    assert [d.id for d in cfg.states["kerala"].catalog] == DOCS + ["testing_inverter", "tsun_test_report", "sales_invoice", "geotag",
                                                                 "sld", "datasheet", "bis", "spd_certificates",
                                                                 "annexures"]
    for d in cfg.states["kerala"].catalog:              # datasheet / BIS wait for the clean set of files
        assert not d.error or (d.kind == "library" and d.error.startswith("waiting for files")), (d.id, d.error)
    assert cfg.states["tamil_nadu"].catalog == []


def test_complete_customer_is_ok(ready):
    assert status(ready, K1) == "OK"


def test_missing_circle_section_blocks(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1)]))
    assert "circle/section missing" in status(cfg, K1)
    res = generate.run_batch(cfg, "kerala", [K1], DOCS, pdf_maker=FakePdf())
    assert res[0].problems and not res[0].created
    assert not cfg.states["kerala"].output_dir.exists() or not any(cfg.states["kerala"].output_dir.iterdir())
    assert ExceptionList(cfg.states["kerala"].data_dir).load()[0]["consumer_no"] == K1


def test_unknown_template_name_stops_instead_of_blank(ready, monkeypatch):
    real = checks.build_context
    def old_tool(row, cfg):                       # like a tool started before address_lines existed
        ctx, unclear = real(row, cfg)
        ctx.pop("address_lines")
        return ctx, unclear
    monkeypatch.setattr(checks, "build_context", old_tool)
    res = generate.run_batch(ready, "kerala", [K1], ["net_meter_agreement"], pdf_maker=FakePdf())[0]
    assert not res.created and "uses address_lines, which this tool does not know" in "; ".join(res.problems)


@pytest.mark.parametrize("address, lines", [
    ("SAMPLE HOUSE, SAMPLE VILLAGE, , KOTTAYAM - 686019,", "SAMPLE HOUSE, SAMPLE VILLAGE, ,\nKOTTAYAM - 686019,"),
    ("12 Fake Street, Testpuram, Kottayam 686001", "12 Fake Street, Testpuram,\nKottayam 686001"),
    ("12 Fake Street, Testpuram", "12 Fake Street, Testpuram"),        # no PIN: one line
    ("686001 Testpuram", "686001 Testpuram"),
])
def test_address_lines_break_before_pin(address, lines):
    assert checks.address_lines(address) == lines


def test_net_meter_agreement_has_no_shading(cfg):
    import docx
    from docx.oxml.ns import qn
    body = docx.Document(cfg.states["kerala"].doc("net_meter_agreement").template).element.body
    assert not list(body.iter(qn("w:shd"))) or all(
        "connected_load_w" not in "".join(t.text or "" for t in s.getparent().getparent().iter(qn("w:t")))
        for s in body.iter(qn("w:shd")))


@pytest.mark.parametrize("kw, panels, watts, ok", [
    (3, 5, 520, True), (3, 7, 540, True), (3, 4, 520, False), (3, 7, 625, False),   # 3 kW: 2.40 to 3.90 kW
    (5, 9, 530, True), (5, 10, 625, True), (5, 10, 575, True), (8, 14, 657, True), (9, 18, 545, True),
    (4, 5, 540, False),                                                           # 4 typed for 5 kW
])
def test_capacity_range_80_to_130_percent(cfg, profile, tmp_path, kw, panels, watts, ok):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx",
                                           [customer(K1, kw=kw, n_panels=panels, watts=watts)]))
    set_eb(cfg, "kerala", K1)
    assert ("capacity mismatch" not in status(cfg, K1)) == ok


@pytest.mark.parametrize("over, expect", [
    ({"System kW": 5}, "capacity mismatch"),
    ({"Panel Serials": "AS26X1, AS26X1, AS26X2, AS26X3, AS26X4, AS26X5"}, "repeated serial"),
    ({"Panel Wp": "five hundred"}, "unclear"),
    ({"Consumer No": "12345"}, "does not look like a Kerala consumer number"),
])
def test_obviously_wrong_data_is_caught(cfg, profile, tmp_path, over, expect):
    rec = customer(K1, **over)
    cno = str(rec["Consumer No"])
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [rec]))
    set_eb(cfg, "kerala", cno)
    assert expect in status(cfg, cno)


def test_eb_pdf_fields_missing(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1)]))
    set_eb(cfg, "kerala", K1, tariff_category="", connected_load_w="")
    assert "Net Meter Agreement Schedule: missing from EB PDF: Connected load (W)" in status(cfg, K1)


def test_crm_import_never_touches_eb_fields(cfg, profile, tmp_path):
    path = write_export(tmp_path / "e.xlsx", [customer(K1)])
    import_file(cfg, profile, path)
    set_eb(cfg, "kerala", K1)
    profile.columns["tariff_category"] = ["Tariff"]      # even if someone maps it
    plan = import_file(cfg, profile, write_export(tmp_path / "f.xlsx", [customer(K1, Tariff="XX")]))
    assert not plan.changes
    rows = WorkingSheet(cfg.states["kerala"].data_dir, [f.id for f in cfg.fields], cfg.states["kerala"].sheet_path()).load()
    assert rows[K1]["tariff_category"] == "LT-1A"


@pytest.mark.parametrize("panels, ok", [(6, True), (5, False), (7, False)])
def test_capacity_against_round_crm_figure(cfg, profile, tmp_path, panels, ok):
    # CRM says 3 kW, panels are 540 Wp: only 6 panels (3.24 kW) is right
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, n_panels=panels, kw=3)]))
    set_eb(cfg, "kerala", K1)
    assert (status(cfg, K1) == "OK") == ok


def test_latitude_found_online_at_start_and_saved(ready):
    ready.keep_docx = True                       # to read the text back
    res = generate.run_batch(ready, "kerala", [K1], ["net_meter_agreement"], pdf_maker=FakePdf())[0]
    assert res.ok, res.problems
    row = WorkingSheet(ready.states["kerala"].data_dir, [f.id for f in ready.fields], ready.states["kerala"].sheet_path()).load()[K1]
    assert row["gps"] == "10.0159" and "approximate" in row["gps_note"]
    d = docx.Document(res.created[0].replace(".pdf", ".docx"))
    text = "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)
    assert "10.0159" in text and "MTR123 FakeMeter" in text and "LT-1A" not in text
    paras = [p.text for p in d.paragraphs]
    i, n = paras.index("1st Party"), paras.index("Anil Kumar Test")
    assert paras[n + 1] == "12 Fake Street, Testpuram"            # no PIN in the fake address: one line
    assert n < i and all(p == "" for p in paras[n + 2:i])        # empty lines, then "1st Party"


def test_wcr_does_not_look_up_gps(ready):
    generate.run_batch(ready, "kerala", [K1], ["wcr"], pdf_maker=FakePdf())
    row = WorkingSheet(ready.states["kerala"].data_dir, [f.id for f in ready.fields], ready.states["kerala"].sheet_path()).load()[K1]
    assert row["gps"] == ""


def test_latitude_not_found_skips_only_the_agreement(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, City="Nowhere")]))
    set_eb(cfg, "kerala", K1)
    res = generate.run_batch(cfg, "kerala", [K1], DOCS, pdf_maker=FakePdf())[0]
    assert res.ok and not res.problems
    assert [n for n in res.not_made if n.startswith("Net Meter Agreement Schedule: ") and "GPS not found online" in n]
    assert [Path(p).name for p in res.created] == [f"{K1}-WCR.pdf"]


def test_one_document_problem_skips_only_that_document(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, **{"Plant Type": None})]))
    set_eb(cfg, "kerala", K1)
    assert status(cfg, K1).startswith(checks.PARTLY) and "missing: Type of plant (e.g. Ongrid)" in status(cfg, K1)
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr", "testing_inverter"], pdf_maker=FakePdf())[0]
    assert res.not_made == ["Testing Solar Inverter: missing: Type of plant (e.g. Ongrid)"]
    assert [Path(p).name for p in res.created] == [f"{K1}-WCR.pdf"] and len(res.copied) == 2   # + MCB, KSEB
    assert ExceptionList(cfg.states["kerala"].data_dir).load()[-1]["stage"] == "document not made"


def test_customer_data_problem_still_stops_everything(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, kw=5)]))   # 6 x 540 = 65% of 5
    set_eb(cfg, "kerala", K1)
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr", "testing_inverter"], pdf_maker=FakePdf())[0]
    assert "capacity mismatch" in res.problems[0] and not res.created and not res.copied


def test_only_skipped_document_ticked_makes_no_folder(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, **{"Plant Type": None})]))
    set_eb(cfg, "kerala", K1)
    res = generate.run_batch(cfg, "kerala", [K1], ["testing_inverter"], pdf_maker=FakePdf())[0]
    assert res.not_made and not res.created and not res.copied        # no folder with only MCB / KSEB


def test_latitude_outside_kerala_is_ignored(cfg, profile, tmp_path):
    from kvdocs import geo, values
    st = cfg.states["kerala"]
    g = geo.Geocoder(fetch_fn=lambda q: [{"lat": "28.6139"}], pause=0)    # Delhi
    with pytest.raises(values.Unclear):
        geo.find_latitude("Somewhere", st, g)


def test_existing_latitude_is_kept(cfg, profile, tmp_path):
    from kvdocs.values import latitude
    assert latitude("10.0159 N") == 10.0159
    rec = customer(K1)
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [rec]))
    set_eb(cfg, "kerala", K1)
    ws = WorkingSheet(cfg.states["kerala"].data_dir, [f.id for f in cfg.fields], cfg.states["kerala"].sheet_path())
    rows = ws.load()
    rows[K1]["gps"] = "9.5000"
    ws.save(rows)
    generate.run_batch(cfg, "kerala", [K1], DOCS, pdf_maker=FakePdf())
    assert ws.load()[K1]["gps"] == "9.5000"


def test_serial_used_by_two_customers(cfg, profile, tmp_path):
    a, b = customer(K1), customer(K2)
    b["Panel Serials"] = a["Panel Serials"].replace("AS26TEST0001000", "AS26TEST0002000")
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [a, b]))
    set_eb(cfg, "kerala", K1)
    assert f"also used by consumer {K2}" in status(cfg, K1)


def test_only_pdfs_in_customer_folder_by_default(ready):
    assert not ready.keep_docx
    res = generate.run_batch(ready, "kerala", [K1], DOCS, pdf_maker=FakePdf())[0]
    assert res.ok and all(p.suffix == ".pdf" for p in Path(res.folder).iterdir())


def test_creates_documents_record_and_folder(ready):
    ready.keep_docx = True                       # to read the text back
    res = generate.run_batch(ready, "kerala", [K1], DOCS, pdf_maker=FakePdf())[0]
    assert res.ok and len(res.created) == 2
    folder = ready.states["kerala"].output_dir / f"Anil Kumar Test_{K1}"
    assert sorted(p.name for p in folder.iterdir()) == sorted([
        f"{K1}-WCR.pdf", f"{K1}-WCR.docx", f"{K1}-Net Meter Agreement.pdf", f"{K1}-Net Meter Agreement.docx",
        f"{K1}-MCB Test Certificate.pdf", f"{K1}-KSEB Agreement Stamp Paper.pdf"])
    text = "\n".join(c.text for t in docx.Document(folder / f"{K1}-WCR.docx").tables
                     for r in t.rows for c in r.cells)
    for expected in ("Anil Kumar Test", K1, "Testcircle", "Testsection", "3.24 kW", "540 wp",
                     "AS26TEST0001000", "3 Kw FakeInv-1 nos", "INV000001 - 3 Kw"):
        assert expected in text
    assert "{{" not in text and "Nos)" not in text          # panel count not shown after the serials
    rec = DocRecord(ready.states["kerala"].data_dir).by_customer()[K1]
    assert set(rec) == set(DOCS)


def test_second_run_skips_then_new_version_keeps_v1(ready):
    generate.run_batch(ready, "kerala", [K1], ["wcr"], pdf_maker=FakePdf())
    again = generate.run_batch(ready, "kerala", [K1], ["wcr"], pdf_maker=FakePdf())[0]
    assert not again.created and "already created (v1)" in again.skipped[0]
    v2 = generate.run_batch(ready, "kerala", [K1], ["wcr"], new_version=True, pdf_maker=FakePdf())[0]
    folder = ready.states["kerala"].output_dir / f"Anil Kumar Test_{K1}"
    assert (folder / f"{K1}-WCR.pdf").exists() and (folder / f"{K1}-WCR_v2.pdf").exists()
    assert v2.created[0].endswith("_v2.pdf")


def test_failure_half_way_creates_nothing(ready):
    res = generate.run_batch(ready, "kerala", [K1], DOCS, pdf_maker=FakePdf(fail_on=2))[0]
    assert res.problems and not res.created
    out = ready.states["kerala"].output_dir
    assert not (out / f"Anil Kumar Test_{K1}").exists()
    assert DocRecord(ready.states["kerala"].data_dir).load() == []


def test_too_long_output_path_is_refused(ready):
    ready.states["kerala"].output_dir = ready.root / ("x" * 120) / ("y" * 100)
    res = generate.run_batch(ready, "kerala", [K1], ["wcr"], pdf_maker=FakePdf())[0]
    assert "too long" in res.problems[0] and not res.created


def test_log_masks_sensitive_values(ready):
    generate.run_batch(ready, "kerala", [K1], DOCS, pdf_maker=FakePdf())
    log = (ready.states["kerala"].data_dir / "log.txt").read_text(encoding="utf-8")
    assert "created wcr v1" in log
    assert K1 not in log and "Anil Kumar" not in log and "AS26TEST0001000" not in log
    assert "A. K. T." in log and "0001" in log


def test_documents_go_only_to_their_state(ready):
    generate.run_batch(ready, "kerala", [K1], DOCS, pdf_maker=FakePdf())
    assert not ready.states["tamil_nadu"].output_dir.exists()
    assert not (ready.states["tamil_nadu"].data_dir / "documents_created.csv").exists()


def test_special_characters_in_values(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [
        customer(K1, 'R & S "Test" <Ltd>', **{"Address Line": "No. 5 & 6, A/B Street"})]))
    set_eb(cfg, "kerala", K1)
    cfg.keep_docx = True                         # to read the text back
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr"], pdf_maker=FakePdf())[0]
    assert res.ok
    d = docx.Document(res.created[0].replace(".pdf", ".docx"))
    text = "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)
    assert 'R & S "Test" <Ltd>' in text and "No. 5 & 6, A/B Street" in text


@pytest.mark.skipif(os.environ.get("KVDOCS_SKIP_WORD") == "1", reason="Word test disabled")
def test_real_pdf_with_word(ready):
    """Integration: uses the installed Microsoft Word."""
    pytest.importorskip("win32com.client")
    from pypdf import PdfReader
    res = generate.run_batch(ready, "kerala", [K1], DOCS)[0]
    assert res.ok, res.problems
    text = PdfReader(res.created[0]).pages[0].extract_text()
    assert "Anil Kumar Test" in text and K1 in text
