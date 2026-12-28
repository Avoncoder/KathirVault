"""Datasheet and BIS libraries: panel and inverter files chosen by file name. Fake files only."""
from pathlib import Path

from kvdocs import generate, library
from kvdocs.config import AppConfig
from tests.conftest import FakePdf, customer, import_file, set_eb, write_export

K1 = "1000000000001"
PANEL = "PANEL_Adani_Mono PERC_520-550Wp.pdf"          # fits the default fake customer (Adani, Mono PERC, 540 Wp)
INVERTER = "INVERTER_FakeInv_3-6kW.pdf"                 # FakeInv, one 3 kW inverter


def add(cfg, which, *names):
    folder = cfg.root / "config" / "states" / "kerala" / which
    for n in names:
        (folder / n).write_bytes(b"%PDF-1.4 fake " + n.encode())
    return AppConfig(cfg.root)                           # the tool reads the folder when it opens


def ready(cfg, profile, tmp_path, rec=None):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [rec or customer(K1)]))
    set_eb(cfg, "kerala", K1)


def names(res):
    return sorted(Path(p).name for p in res.copied if "Datasheet" in p or "BIS" in p)


def test_names_are_read(tmp_path):
    for n in [PANEL, INVERTER, "PANEL_Adani_TOPCON BIFACIAL_625Wp_2026.pdf", "INVERTER_TSUN MICRO_1-2 kW.pdf",
              "Adani530Bifacial.pdf", "PANEL_Adani_540Wp.pdf", "INVERTER_TSUN_2kW-x.pdf"]:
        (tmp_path / n).write_bytes(b"x")
    entries, ignored = library.scan(tmp_path)
    got = {e["file"].name: (e["kind"], e["make"], e.get("type"), e["range"]) for e in entries}
    assert got == {PANEL: ("panel", "Adani", "Mono PERC", (520, 550)),
                   INVERTER: ("inverter", "FakeInv", None, (3, 6)),
                   "PANEL_Adani_TOPCON BIFACIAL_625Wp_2026.pdf": ("panel", "Adani", "TOPCON BIFACIAL", (625, 625)),
                   "INVERTER_TSUN MICRO_1-2 kW.pdf": ("inverter", "TSUN MICRO", None, (1, 2))}
    assert sorted(ignored) == ["Adani530Bifacial.pdf", "INVERTER_TSUN_2kW-x.pdf", "PANEL_Adani_540Wp.pdf"]


def test_empty_folder_is_greyed_and_blocks_nothing(cfg, profile, tmp_path):
    d = cfg.states["kerala"].doc("datasheet")
    assert d.error.startswith("waiting for files") and cfg.states["kerala"].doc("bis").error
    ready(cfg, profile, tmp_path)
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr", "datasheet", "bis"], pdf_maker=FakePdf())[0]
    assert res.ok and [Path(p).name for p in res.created] == [f"{K1}-WCR.pdf"]
    assert len(res.not_made) == 2 and all("waiting for files" in n for n in res.not_made)


def test_panel_and_inverter_files_given(cfg, profile, tmp_path):
    cfg = add(cfg, "datasheet", PANEL, INVERTER, "PANEL_Adani_TOPCON BIFACIAL_590-640Wp.pdf")
    cfg = add(cfg, "bis", "PANEL_ADANI_mono-perc_500-560Wp.pdf", "INVERTER_fakeinv_3kW.pdf")
    assert not cfg.states["kerala"].doc("datasheet").error
    ready(cfg, profile, tmp_path)
    res = generate.run_batch(cfg, "kerala", [K1], ["datasheet", "bis"], pdf_maker=FakePdf())[0]
    assert res.ok and not res.not_made, res.not_made
    assert names(res) == [f"{K1}-Inverter 3-6kW Datasheet.pdf", f"{K1}-Inverter 3kW BIS Certificate.pdf",
                          f"{K1}-Panel 500-560Wp BIS Certificate.pdf", f"{K1}-Panel 520-550Wp Datasheet.pdf"]
    folder = Path(res.folder)
    assert PANEL.encode() in (folder / f"{K1}-Panel 520-550Wp Datasheet.pdf").read_bytes()


def test_overlapping_ranges_give_every_file_and_no_fit_skips_only_that(cfg, profile, tmp_path):
    cfg = add(cfg, "datasheet", PANEL, "PANEL_Adani_Mono PERC_540Wp_new.pdf", INVERTER,
              "INVERTER_FakeInv_2-4kW.pdf")
    cfg = add(cfg, "bis", "PANEL_Adani_TOPCON_520-550Wp.pdf", INVERTER)
    ready(cfg, profile, tmp_path)
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr", "datasheet", "bis"], pdf_maker=FakePdf())[0]
    assert names(res) == [f"{K1}-Inverter 2-4kW Datasheet.pdf", f"{K1}-Inverter 3-6kW Datasheet.pdf",
                          f"{K1}-Panel 520-550Wp Datasheet.pdf", f"{K1}-Panel 540Wp Datasheet.pdf"]
    text = "; ".join(res.not_made)
    assert "no BIS Certificates (panel + inverter) for panel Adani Mono PERC 540 Wp" in text


def test_micro_inverters_one_file_per_size(cfg, profile, tmp_path):
    rec = customer(K1, **{"Inverter Brand": "TSUN MICRO", "Inverter kW": "5 kW",
                          "Inverter SN": "TSN1 - 2kw, TSN2 - 2kw, TSN3 - 1kw", "System kW": 3})
    cfg = add(cfg, "datasheet", PANEL, "INVERTER_TSUN_1-2kW.pdf")            # "TSUN" is part of "TSUN MICRO"
    cfg = add(cfg, "bis", PANEL, "INVERTER_TSUN_2kW.pdf", "INVERTER_TSUN_1kW.pdf")
    ready(cfg, profile, tmp_path, rec)
    res = generate.run_batch(cfg, "kerala", [K1], ["datasheet", "bis"], pdf_maker=FakePdf())[0]
    assert not res.not_made, res.not_made
    assert names(res) == [f"{K1}-Inverter 1-2kW Datasheet.pdf", f"{K1}-Inverter 1kW BIS Certificate.pdf",
                          f"{K1}-Inverter 2kW BIS Certificate.pdf", f"{K1}-Panel 520-550Wp BIS Certificate.pdf",
                          f"{K1}-Panel 520-550Wp Datasheet.pdf"]


def test_sheet_type_that_starts_with_the_make(cfg, profile, tmp_path):
    cfg = add(cfg, "datasheet", "PANEL_Adani_Mono PERC_520-550Wp.pdf", INVERTER)
    ready(cfg, profile, tmp_path, customer(K1, **{"Panel Type": "Adani Mono PERC"}))
    res = generate.run_batch(cfg, "kerala", [K1], ["datasheet"], pdf_maker=FakePdf())[0]
    assert not res.not_made, res.not_made


def test_one_file_for_several_types(cfg, profile, tmp_path):
    cfg = add(cfg, "bis", "PANEL_Adani_Bifacial+Mono PERC_500-560Wp.pdf", INVERTER)
    ready(cfg, profile, tmp_path)                       # the fake customer's type is Mono PERC
    res = generate.run_batch(cfg, "kerala", [K1], ["bis"], pdf_maker=FakePdf())[0]
    assert not res.not_made, res.not_made
    assert f"{K1}-Panel 500-560Wp BIS Certificate.pdf" in names(res)
    entries, _ = library.scan(cfg.states["kerala"].doc("bis").folder)
    assert [e["types"] for e in entries if e["kind"] == "panel"] == [["Bifacial", "Mono PERC"]]


def _text_pdf(path, text):
    import fitz
    d = fitz.open()
    d.new_page().insert_text((40, 60), text, fontsize=9)
    d.save(str(path))


def test_bis_validity_latest_date_and_notes(tmp_path):
    import datetime as dt
    _text_pdf(tmp_path / "INVERTER_Deye_1-9kW.pdf",
              "made operative from 25-02-2021 and is valid upto 24-02-2023 .\n"
              "renewed from 25-02-2025 to 24-02-2027. It may be noted")
    _text_pdf(tmp_path / "INVERTER_TSUN_1-4kW.pdf", "operative from 16-Jan-2025 and is valid upto 15-Jan-2027 .")
    _text_pdf(tmp_path / "PANEL_Adani_Bifacial_520-555Wp.pdf", "is valid upto 26-12-2023 .")
    _text_pdf(tmp_path / "INVERTER_Eastman_1-6kW.pdf", "inclusion of models only")
    assert library.validity_date(tmp_path / "INVERTER_Deye_1-9kW.pdf") == dt.date(2027, 2, 24)
    assert library.validity_date(tmp_path / "INVERTER_TSUN_1-4kW.pdf") == dt.date(2027, 1, 15)
    notes = library.validity_notes(tmp_path, today=dt.date(2026, 11, 13))
    assert notes == ["INVERTER_Eastman_1-6kW.pdf: validity date not readable, check it by hand",
                     "PANEL_Adani_Bifacial_520-555Wp.pdf: EXPIRED on 26-12-2023, replace it"]


def test_expired_bis_is_still_given(cfg, profile, tmp_path):
    folder = cfg.states["kerala"].doc("bis").folder
    _text_pdf(folder / PANEL, "is valid upto 26-12-2023 .")
    _text_pdf(folder / INVERTER, "is valid upto 26-12-2099 .")
    cfg = AppConfig(cfg.root)
    assert len(cfg.states["kerala"].doc("bis").notes) == 1
    ready(cfg, profile, tmp_path)
    res = generate.run_batch(cfg, "kerala", [K1], ["bis"], pdf_maker=FakePdf())[0]
    assert not res.not_made and len(names(res)) == 2, res.not_made


def test_unreadable_names_listed(cfg):
    cfg = add(cfg, "datasheet", PANEL, "Adani530Bifacial.pdf")
    assert cfg.states["kerala"].doc("datasheet").ignored == ["Adani530Bifacial.pdf"]
