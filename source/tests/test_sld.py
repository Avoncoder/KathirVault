"""SLD chosen from plant kW, panels, inverter kW and phase, read from the file names. Fake data only."""
from pathlib import Path

import pytest

from kvdocs import generate, sld
from kvdocs.config import APP_ROOT
from tests.conftest import FakePdf, add_sld, customer, import_file, set_eb, write_export
from tests.test_checks_generate import status

K1 = "1000000000001"
PLAIN = "3 KW 6 PANELS 3KW INVERTER 1 PHASE.pdf"      # in the test SLD folder already


def folder(cfg):
    return cfg.states["kerala"].doc("sld").folder


def setup(cfg, profile, tmp_path, rec):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [rec]))
    set_eb(cfg, "kerala", K1)


def made(cfg):
    res = generate.run_batch(cfg, "kerala", [K1], ["sld"], pdf_maker=FakePdf())[0]
    res.copied = [p for p in res.copied if "-SLD" in Path(p).name]    # not the always-added PDFs
    return res, [Path(p).read_bytes() for p in res.copied]


def test_names_are_read():
    e = sld.NAME.match("5 KW  9 TOPCON PANELS 5 KW (2+2+1) MICRO INVERTER SLD - 3 PHASE").groupdict()
    assert (e["plant"], e["panels"], e["inv"], e["combo"], e["phase"], e["exact"]) == ("5", "9", "5", "2+2+1", "3", None)
    e = sld.NAME.match("9KW(8.925) 17 PANELS 8 KW INVERTER 3 PHASE").groupdict()
    assert (e["plant"], e["exact"], e["panels"], e["inv"]) == ("9", "8.925", "17", "8")
    assert sld.NAME.match("3 KW  6 PANELS  3KW (2+1)INVERTER   1 PHASE").group("combo") == "2+1"
    for odd in ["3kw 5panels ( 3kw inverter)", "4KW SLD (7panels)", "8KW SLD (1)",
                "5 KW - 2&3 KW INVERTER MICRO INVERTER SLD", "8 KW 12 PANELS 2 BATTERIES HYBRID SLD 2026-Model"]:
        assert not sld.NAME.match(odd)


@pytest.mark.parametrize("text,phase", [("Single", 1), ("Single Phase", 1), ("1", 1), ("1 Ph", 1),
                                        ("Three", 3), ("Three Phase", 3), ("3", 3), ("3ph", 3),
                                        ("", None), ("Single / Three", None), ("Two", None)])
def test_phase_text(text, phase):
    assert sld.phase_of(text) == phase


def test_real_sld_folder():
    entries, ignored = sld.scan(APP_ROOT / "config" / "states" / "kerala" / "sld")
    assert len(entries) >= 100
    assert set(ignored) <= {"8 KW 12 PANELS 2 BATTERIES HYBRID SLD 2026-Model.pdf"}   # staff renamed the rest


def test_plain_file_used(cfg, profile, tmp_path):
    setup(cfg, profile, tmp_path, customer(K1))
    res, files = made(cfg)
    assert res.ok, res.problems
    assert [Path(p).name for p in res.copied] == [f"{K1}-SLD.pdf"] and PLAIN.encode() in files[0]


def test_exact_kw_preferred(cfg, profile, tmp_path):
    add_sld(folder(cfg), "3 KW(3.24) 6 PANELS 3KW INVERTER 1 PHASE.pdf",     # 6 x 540 Wp
                         "3 KW(3.18) 6 PANELS 3KW INVERTER 1 PHASE.pdf")
    setup(cfg, profile, tmp_path, customer(K1))
    res, files = made(cfg)
    assert len(files) == 1 and b"(3.24)" in files[0]


def test_no_exact_and_no_plain_stops(cfg, profile, tmp_path):
    (folder(cfg) / PLAIN).unlink()
    add_sld(folder(cfg), "3 KW(3.18) 6 PANELS 3KW INVERTER 1 PHASE.pdf")
    setup(cfg, profile, tmp_path, customer(K1))
    assert ("no SLD file for 3 kW, 6 panels, 3 kW inverter, 1 phase "
            "(files exist only for exact 3.18 kW, this customer is 3.24 kW)") in status(cfg, K1)
    res, _ = made(cfg)
    assert not res.copied and res.not_made and not res.problems     # only the SLD is not made


def test_two_files_both_given_identical_once(cfg, profile, tmp_path):
    add_sld(folder(cfg), "3 KW 6 PANELS 3KW INVERTER 1 PHASE NEW.pdf")
    (folder(cfg) / "3KW 6 PANELS 3KW INVERTER 1 PHASE.pdf").write_bytes((folder(cfg) / PLAIN).read_bytes())
    setup(cfg, profile, tmp_path, customer(K1))
    res, files = made(cfg)
    assert sorted(Path(p).name for p in res.copied) == [f"{K1}-SLD-2.pdf", f"{K1}-SLD.pdf"]
    assert len(set(files)) == 2
    again, _ = made(cfg)
    assert not again.copied                                    # not copied twice


@pytest.mark.parametrize("over,eb_over,why", [
    ({}, {"phase": "Three", "supply_voltage": "Three Phase"}, "3 phase"),      # phase comes from the bill
    ({"System kW": 4, "Panel Wp": 680}, {}, "4 kW"),
    ({}, {"phase": "Two"}, "expected single (1) or three (3)")])
def test_other_values_find_no_file(cfg, profile, tmp_path, over, eb_over, why):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, **over)]))
    set_eb(cfg, "kerala", K1, **eb_over)
    assert why in status(cfg, K1)


def test_micro_inverters_need_their_combination(cfg, profile, tmp_path):
    rec = customer(K1, **{"Inverter Brand": "TSUN", "Inverter kW": "5 kW",
                          "Inverter SN": "TSN1 - 2kw, TSN2 - 2kw, TSN3 - 1kw"})
    add_sld(folder(cfg), "3 KW 6 PANELS 5KW INVERTER 1 PHASE.pdf")      # one 5 kW inverter: not this one
    setup(cfg, profile, tmp_path, rec)
    assert "no SLD file for 3 kW, 6 panels, 5 kW inverter (2+2+1), 1 phase" in status(cfg, K1)
    add_sld(folder(cfg), "3 KW 6 PANELS 5 KW (2+2+1) INVERTER - 1 PHASE.pdf")
    res, files = made(cfg)
    assert len(files) == 1 and b"(2+2+1)" in files[0]


def test_ticked_by_default_and_listed_ignored(cfg):
    d = cfg.states["kerala"].doc("sld")
    assert d.default_on and not d.error and d.ignored == []
