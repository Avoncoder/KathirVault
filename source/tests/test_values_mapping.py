import datetime as dt

import pytest

from kvdocs import values as V
from kvdocs.mapping import layout_problems, load_profiles, resolve_state, save_profile


def test_consumer_number_forms():
    assert V.consumer_no(1145562010908) == "1145562010908"
    assert V.consumer_no(1145562010908.0) == "1145562010908"
    assert V.consumer_no(" 1145562010908.0 ") == "1145562010908"
    assert V.consumer_no("1145 5620 10908") == "1145562010908"
    with pytest.raises(V.Unclear):
        V.consumer_no("1.14556E+12")


def test_numbers_dates_serials():
    assert V.number("3.24 kW") == 3.24
    assert V.number("540Wp") == 540
    assert V.number("") is None
    with pytest.raises(V.Unclear):
        V.number("three")
    assert V.fmt_number(3.0) == "3" and V.fmt_number(3.24) == "3.24"
    assert V.date("01/10/2026") == dt.date(2026, 10, 1)
    assert V.date("2026-10-01 00:00:00") == dt.date(2026, 10, 1)
    assert V.date(dt.datetime(2026, 10, 1)) == dt.date(2026, 10, 1)
    with pytest.raises(V.Unclear):
        V.date("sometime in October")
    assert V.serials(["as26a1, AS26A2;AS26A3\nAS26A4", None, "AS26A5"]) == \
        ["AS26A1", "AS26A2", "AS26A3", "AS26A4", "AS26A5"]
    assert V.safe_filename('Ravi K/S: "Test"?') == "Ravi K S Test"


def test_layout_change_is_detected(cfg, profile):
    from tests.conftest import HEADERS
    assert layout_problems(profile, HEADERS, cfg.fields) == []
    renamed = [h if h != "Panel Serials" else "Module Serial Nos" for h in HEADERS]
    probs = layout_problems(profile, renamed, cfg.fields)
    assert any("module_serials" in p for p in probs)
    added = HEADERS + ["New Column"]
    assert any("new columns" in p for p in layout_problems(profile, added, cfg.fields))


def test_profiles_round_trip(cfg, profile):
    save_profile(cfg.mapping_dir, profile)
    loaded = load_profiles(cfg.mapping_dir)
    assert loaded["FakeCRM"].columns == profile.columns


def test_state_resolution(cfg, profile):
    assert resolve_state("KERALA", profile, cfg.states) == "kerala"
    assert resolve_state("Tamil Nadu", profile, cfg.states) == "tamil_nadu"
    assert resolve_state("TN", profile, cfg.states) == "tamil_nadu"
    assert resolve_state("", profile, cfg.states) is None
    assert resolve_state("Kerela", profile, cfg.states) is None      # no fuzzy guessing
    profile.state_values["kerela"] = "kerala"                        # staff answered in the wizard
    assert resolve_state("Kerela", profile, cfg.states) == "kerala"
