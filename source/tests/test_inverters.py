"""Testing Solar Inverter and TSUN test reports (one per TSUN inverter). Fake data only."""
from pathlib import Path

import pytest

from kvdocs import generate
from kvdocs import values as V
from tests.conftest import FakePdf, customer, import_file, set_eb, write_export
from tests.test_checks_generate import status

K1, K2 = "1000000000001", "1000000000002"
TSUN3 = "TSN000001A - 2kw, TSN000002B - 2kw, TSN000003C - 1kw"


def test_inverter_text():
    assert V.inverters("Y0019A0F160900C5 -2kw ,  Y0019A0F16090065 - 2kw, Y0019944161A0316 - 1kw") == [
        ("Y0019A0F160900C5", 2.0), ("Y0019A0F16090065", 2.0), ("Y0019944161A0316", 1.0)]
    assert V.inverters("SN1 SN2") == [("SN1", None), ("SN2", None)]     # old style, no kW
    with pytest.raises(V.Unclear):
        V.inverters("SN1 - 2kw, what is this - 1kw")


def setup(cfg, profile, tmp_path, *recs):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", list(recs)))
    for r in recs:
        set_eb(cfg, "kerala", str(r["Consumer No"]))


def tsun(cno, **over):
    return customer(cno, "Anil Test", **{"Inverter Brand": "TSUN", "Inverter SN": TSUN3,
                                         "Inverter kW": "5 kW", "System kW": 3, **over})


def test_one_tsun_report_per_inverter(cfg, profile, tmp_path):
    setup(cfg, profile, tmp_path, tsun(K1))
    res = generate.run_batch(cfg, "kerala", [K1], ["testing_inverter", "tsun_test_report"],
                             pdf_maker=FakePdf())[0]
    assert res.ok, res.problems
    names = sorted(Path(p).name for p in res.created)
    assert names == [f"{K1}-TSUN Test Report-TSN000001A.pdf", f"{K1}-TSUN Test Report-TSN000002B.pdf",
                     f"{K1}-TSUN Test Report-TSN000003C.pdf", f"{K1}-Testing Solar Inverter.pdf"]
    again = generate.run_batch(cfg, "kerala", [K1], ["tsun_test_report"], pdf_maker=FakePdf())[0]
    assert not again.created and len(again.skipped) == 3          # never made twice


def test_tsun_report_right_template_and_serial(cfg, profile, tmp_path):
    import docx
    setup(cfg, profile, tmp_path, tsun(K1))
    cfg.keep_docx = True
    res = generate.run_batch(cfg, "kerala", [K1], ["tsun_test_report", "testing_inverter"],
                             pdf_maker=FakePdf())[0]
    folder = Path(res.folder)
    one = docx.Document(folder / f"{K1}-TSUN Test Report-TSN000003C.docx").tables[0].rows[0]
    texts = [c.text for c in one.cells]
    assert "MX1000" in texts and "TSN000003C" in texts and "TSN000001A" not in texts
    two = [c.text for c in docx.Document(folder / f"{K1}-TSUN Test Report-TSN000001A.docx").tables[0].rows[0].cells]
    assert "MS2000" in two and "TSN000001A" in two
    t = docx.Document(folder / f"{K1}-Testing Solar Inverter.docx").tables[0]
    assert t.cell(24, 2).text == "TSUN / TSN000001A - 2kw, TSN000002B - 2kw, TSN000003C - 1kw"
    assert t.cell(26, 2).text.startswith("5 ") and t.cell(1, 2).text == ""     # division stays blank


def test_wcr_inverter_cells_like_staff_write_them(cfg, profile, tmp_path):
    import docx
    setup(cfg, profile, tmp_path, tsun(K1, **{"Inverter Brand": "TSUN MICRO"}))
    cfg.keep_docx = True
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr"], pdf_maker=FakePdf())[0]
    spec = docx.Document(Path(res.folder) / f"{K1}-WCR.docx").tables[2]
    assert spec.cell(2, 3).text.strip() == "2 Kw TSUN MICRO-2 nos,\n1 Kw TSUN MICRO-1 nos"
    assert spec.cell(3, 3).text.strip() == "TSN000001A - 2 Kw,\nTSN000002B - 2 Kw,\nTSN000003C - 1 Kw"


def test_other_make_gets_no_tsun_report(cfg, profile, tmp_path):
    setup(cfg, profile, tmp_path, tsun(K1, **{"Inverter Brand": "Deye"}))
    res = generate.run_batch(cfg, "kerala", [K1], ["tsun_test_report"], pdf_maker=FakePdf())[0]
    assert res.ok and not res.created and "does not apply" in res.skipped[0]


@pytest.mark.parametrize("make,makes_report", [("TSUN", True), ("T Sun", True), ("t-sun", True),
                                                ("TSUN Microinverter", True), ("Eastman", False), ("Deye", False)])
def test_which_makes_count_as_tsun(cfg, profile, tmp_path, make, makes_report):
    setup(cfg, profile, tmp_path, tsun(K1, **{"Inverter Brand": make}))
    res = generate.run_batch(cfg, "kerala", [K1], ["tsun_test_report"], pdf_maker=FakePdf())[0]
    assert res.ok, res.problems
    assert (len(res.created) == 3) == makes_report


def test_unknown_size_or_missing_kw_stops(cfg, profile, tmp_path):
    setup(cfg, profile, tmp_path, tsun(K1, **{"Inverter SN": "TSN9 - 3kw", "Inverter kW": None}),
          tsun(K2, **{"Inverter SN": "TSN8", "Inverter kW": None}))
    assert "no template for a 3 kW inverter (TSN9)" in status(cfg, K1)
    assert "TSN8: kW not given" in status(cfg, K2)


def test_single_inverter_without_kw_takes_the_capacity(cfg, profile, tmp_path):
    import docx
    setup(cfg, profile, tmp_path, tsun(K1, **{"Inverter Brand": "Eastman", "Inverter SN": "EGT0001",
                                              "Inverter kW": "5 kW"}))
    assert "kW of each inverter" not in status(cfg, K1)
    cfg.keep_docx = True
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr", "testing_inverter"], pdf_maker=FakePdf())[0]
    assert res.ok, res.problems
    spec = docx.Document(Path(res.folder) / f"{K1}-WCR.docx").tables[2]
    assert spec.cell(2, 3).text.strip() == "5 Kw Eastman-1 nos" and spec.cell(3, 3).text.strip() == "EGT0001 - 5 Kw"


def test_two_inverters_without_kw_still_stop(cfg, profile, tmp_path):
    setup(cfg, profile, tmp_path, tsun(K1, **{"Inverter SN": "SN1, SN2", "Inverter kW": "5 kW"}))
    assert "kW of each inverter" in status(cfg, K1)            # which one is which kW is not guessed


def test_inverter_capacity_must_match_crm(cfg, profile, tmp_path):
    setup(cfg, profile, tmp_path, tsun(K1, **{"Inverter kW": "4 kW"}))
    assert "serials add up to 5 kW, but CRM says 4 kW" in status(cfg, K1)


def test_same_inverter_serial_on_two_customers(cfg, profile, tmp_path):
    setup(cfg, profile, tmp_path, tsun(K1), tsun(K2, prefix="AS26OTHER"))
    assert "serial TSN000001A is also used by consumer" in status(cfg, K1)


def test_panel_count_must_match_serials(cfg, profile, tmp_path):
    setup(cfg, profile, tmp_path, tsun(K1, **{"No of Panels": 7}))
    assert "Number of panels is 7 but 6 panel serials are given" in status(cfg, K1)


def test_bank_details_and_email_optional(cfg, profile, tmp_path):
    setup(cfg, profile, tmp_path, tsun(K1, Email=None))
    assert "Customer email" not in status(cfg, K1)
    res = generate.run_batch(cfg, "kerala", [K1], ["testing_inverter"], pdf_maker=FakePdf())[0]
    assert res.created and not res.not_made
