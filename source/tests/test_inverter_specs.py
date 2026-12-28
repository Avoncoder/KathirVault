"""Annexure (Tamil Nadu): electrical values per inverter model from one table, one template. Fake data only."""
import pytest
from openpyxl import Workbook

from kvdocs import inverter_specs as S

HDR = ["Make", "kW from", "kW to", "Input DC Voltage", "Normal DC Voltage", "Nominal DC Voltage",
       "MPPT Voltage Range", "Operating Voltage Range", "Max. Input Current", "Checked (yes/no)", "Note"]


def table(tmp_path, rows, name="inverter_specs.xlsx"):
    wb = Workbook()
    ws = wb.active
    ws.append(HDR)
    for r in rows:
        ws.append(r)
    p = tmp_path / name
    wb.save(p)
    return p


ROW_DEYE = ["Deye", 3, 5, "550V", "80V", "220V", "70V - 500V", "50V/550V", "20A", "yes", ""]
ROW_TSUN = ["TSUN", 1, 10, "16-60V", "60V", "230V", "18-60V", "60V", "18.5A", "yes", ""]


def test_values_chosen_by_make_and_kw(tmp_path):
    p = table(tmp_path, [ROW_DEYE, ROW_TSUN])
    vals, problem = S.choose(p, "DEYE", [3.0])
    assert problem == "" and vals["spec_input_dc_voltage"] == "550V" and vals["spec_max_input_current"] == "20A"
    vals, problem = S.choose(p, "T Sun Micro Inverter", [2.0, 1.0])     # spaces and case ignored, both units fit
    assert problem == "" and vals["spec_mppt_voltage_range"] == "18-60V"


def test_never_guessed(tmp_path):
    p = table(tmp_path, [ROW_DEYE, ROW_TSUN, ["Deye", 4, 6, "1", "2", "3", "4", "5", "6", "yes", ""]])
    assert "add a row" in S.choose(p, "Eastman", [8.0])[1]
    assert "rows 2, 4 all fit" in S.choose(p, "Deye", [4.0])[1]           # two rows: stop, never pick one
    assert "add a row" in S.choose(p, "Deye", [8.0])[1]
    assert "kW not known" in S.choose(p, "Deye", [])[1]


def test_unchecked_row_and_empty_value_stop(tmp_path):
    p = table(tmp_path, [["Sofar", 3, 3, "550V", "360V", "240V", "275V - 500V", "50V/550V", "12A", "no", "draft"],
                         ["Feston", 4, 4, "550V", "", "140V", "70V - 500V", "70V-500V", "19A", "yes", ""]])
    assert "not checked yet" in S.choose(p, "Sofar", [3.0])[1]
    assert "empty Normal DC Voltage" in S.choose(p, "Feston", [4.0])[1]


def test_inverters_needing_different_rows_stop(tmp_path):
    p = table(tmp_path, [ROW_DEYE, ["Deye", 6, 8, "a", "b", "c", "d", "e", "f", "yes", ""]])
    assert "different electrical values" in S.choose(p, "Deye", [3.0, 8.0])[1]


def test_missing_table_or_heading(tmp_path):
    assert "not found" in S.choose(tmp_path / "none.xlsx", "Deye", [3.0])[1]
    wb = Workbook()
    wb.active.append(["Make", "kW from"])
    wb.save(tmp_path / "bad.xlsx")
    assert "heading(s) missing" in S.choose(tmp_path / "bad.xlsx", "Deye", [3.0])[1]


def test_kw_from_serials_or_capacity():
    assert S.inverter_kws({"inverters": [{"kw": "2"}, {"kw": "1"}]}, {}) == [2.0, 1.0]
    assert S.inverter_kws({"inverters": [{"kw": ""}]}, {"inverter_capacity": "3 kW"}) == [3.0]
    assert S.inverter_kws({}, {}) == []
