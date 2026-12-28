"""catalog.json "output_name_by_make" (19 Nov 2026): one make's library file gets its own output name,
e.g. TSUN's BIS certificate without the kW. Fake files only."""
import json
from pathlib import Path

from kvdocs import generate
from kvdocs.config import AppConfig
from tests.conftest import FakePdf, customer
from tests.test_library import K1, PANEL, add, names, ready

TSUN = customer(K1, **{"Inverter Brand": "TSUN", "Inverter kW": "3 kW", "Inverter SN": "TSN1 - 3kw"})


def by_make(cfg, mapping):
    p = cfg.root / "config" / "states" / "kerala" / "catalog.json"
    cat = json.loads(p.read_text(encoding="utf-8"))
    next(d for d in cat["documents"] if d["id"] == "bis")["output_name_by_make"] = mapping
    p.write_text(json.dumps(cat, indent=2), encoding="utf-8")
    return AppConfig(cfg.root)


def test_tsun_inverter_bis_without_the_kw_and_the_panel_as_before(cfg, profile, tmp_path):
    add(cfg, "bis", PANEL, "INVERTER_TSUN_1-4KW.pdf")
    cfg = by_make(cfg, {"TSUN": "{consumer_no}-Inverter BIS Certificate"})
    assert not cfg.states["kerala"].doc("bis").error
    ready(cfg, profile, tmp_path, TSUN)
    res = generate.run_batch(cfg, "kerala", [K1], ["bis"], pdf_maker=FakePdf())[0]
    assert not res.not_made, res.not_made
    assert names(res) == [f"{K1}-Inverter BIS Certificate.pdf", f"{K1}-Panel 520-550Wp BIS Certificate.pdf"]
    assert b"INVERTER_TSUN_1-4KW" in (Path(res.folder) / f"{K1}-Inverter BIS Certificate.pdf").read_bytes()


def test_other_makes_keep_the_size(cfg, profile, tmp_path):
    add(cfg, "bis", PANEL, "INVERTER_FakeInv_3-6kW.pdf")
    cfg = by_make(cfg, {"T Sun": "{consumer_no}-Inverter BIS Certificate"})    # spaces and case ignored
    ready(cfg, profile, tmp_path)
    res = generate.run_batch(cfg, "kerala", [K1], ["bis"], pdf_maker=FakePdf())[0]
    assert names(res) == [f"{K1}-Inverter 3-6kW BIS Certificate.pdf", f"{K1}-Panel 520-550Wp BIS Certificate.pdf"]


def test_two_files_with_the_same_name_are_stopped_not_overwritten(cfg, profile, tmp_path):
    rec = customer(K1, **{"Inverter Brand": "TSUN MICRO", "Inverter kW": "5 kW",
                          "Inverter SN": "TSN1 - 2kw, TSN2 - 2kw, TSN3 - 1kw", "System kW": 3})
    add(cfg, "bis", PANEL, "INVERTER_TSUN_2kW.pdf", "INVERTER_TSUN_1kW.pdf")
    cfg = by_make(cfg, {"TSUN": "{consumer_no}-Inverter BIS Certificate"})
    ready(cfg, profile, tmp_path, rec)
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr", "bis"], pdf_maker=FakePdf())[0]
    assert names(res) == []
    assert any("two files would get the same name" in n for n in res.not_made), res.not_made
    assert [Path(p).name for p in res.created] == [f"{K1}-WCR.pdf"]          # the rest is still made
    cfg = by_make(cfg, {"TSUN": "{consumer_no}-TSUN {item_part} BIS"})      # with {item_part}: both given
    res = generate.run_batch(cfg, "kerala", [K1], ["bis"], pdf_maker=FakePdf())[0]
    assert names(res) == [f"{K1}-Panel 520-550Wp BIS Certificate.pdf", f"{K1}-TSUN Inverter 1kW BIS.pdf",
                          f"{K1}-TSUN Inverter 2kW BIS.pdf"]


def test_a_wrong_field_in_the_pattern_is_reported(cfg):
    add(cfg, "bis", PANEL, "INVERTER_TSUN_1-4KW.pdf")
    cfg = by_make(cfg, {"TSUN": "{consumer_number}-Inverter BIS Certificate"})
    assert "unknown field in output_name_by_make (TSUN): consumer_number" in cfg.states["kerala"].doc("bis").error
