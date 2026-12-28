"""Automatic refresh: fingerprints change when the files the tool reads change. Fake files only."""
import os
import time

from kvdocs import watch


def test_data_fp_sees_new_eb_pdf_and_ignores_excel_lock(cfg):
    st = cfg.states["kerala"]
    before = watch.data_fp(st)
    (st.eb_pdf_dir / "~$working_sheet.xlsx").write_bytes(b"lock")     # Excel's lock file: ignored
    assert watch.data_fp(st) == before
    (st.eb_pdf_dir / "new bill.pdf").write_bytes(b"%PDF fake")
    assert watch.data_fp(st) != before


def test_config_fp_sees_catalog_and_library_changes_but_not_mappings(cfg):
    before = watch.config_fp(cfg)
    (cfg.root / "config" / "mappings").mkdir(exist_ok=True)
    (cfg.root / "config" / "mappings" / "x.json").write_text("{}")
    assert watch.config_fp(cfg) == before
    (cfg.root / "config" / "states" / "kerala" / "datasheet" / "PANEL_A_B_500Wp.pdf").write_bytes(b"x")
    after_lib = watch.config_fp(cfg)
    assert after_lib != before
    cat = cfg.root / "config" / "states" / "kerala" / "catalog.json"
    os.utime(cat, ns=(time.time_ns(), time.time_ns() + 5_000_000_000))
    assert watch.config_fp(cfg) != after_lib
