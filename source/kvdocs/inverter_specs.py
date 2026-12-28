"""Electrical values of each inverter model for the Annexure (Tamil Nadu), from one Excel table
(config/states/<state>/inverter_specs.xlsx) instead of one template per inverter.

One row per model: Make, kW from, kW to, the six values exactly as they should print, and
"Checked" = yes once the row was compared with the manufacturer's datasheet. The row is chosen by
the inverter make in the sheet (the table's make found inside it; spaces, dashes and case ignored)
and the inverter's kW. Never guessed: no row, two rows, a row not checked or an empty value stops
the Annexure for that customer and says which row to fix. A new inverter = one new row.
"""
import re
from pathlib import Path

from openpyxl import load_workbook

from . import values as V

COLUMNS = [("make", "Make"), ("kw_from", "kW from"), ("kw_to", "kW to"),
           ("spec_input_dc_voltage", "Input DC Voltage"), ("spec_normal_dc_voltage", "Normal DC Voltage"),
           ("spec_nominal_dc_voltage", "Nominal DC Voltage"), ("spec_mppt_voltage_range", "MPPT Voltage Range"),
           ("spec_operating_voltage_range", "Operating Voltage Range"), ("spec_max_input_current", "Max. Input Current"),
           ("checked", "Checked (yes/no)"), ("note", "Note")]
VALUE_KEYS = [k for k, _ in COLUMNS[3:9]]
LABEL = dict(COLUMNS)
_cache = {}


def squash(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def load(path) -> tuple:
    """-> ([row dicts with "_row" = Excel row number], [problems]). Read again only when the file changes."""
    path = Path(path)
    if not path.is_file():
        return [], [f"inverter values table not found: {path.name}"]
    key = (str(path), path.stat().st_mtime, path.stat().st_size)
    if key in _cache:
        return _cache[key]
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        it = wb.worksheets[0].iter_rows(values_only=True)
        header = [squash(h) for h in next(it, [])]
        by_label = {squash(lbl): k for k, lbl in COLUMNS}
        ids = [by_label.get(h, "") for h in header]
        missing = [lbl for k, lbl in COLUMNS[:10] if k not in ids]
        if missing:
            out = ([], [f"{path.name}: heading(s) missing: {', '.join(missing)}"])
            _cache[key] = out
            return out
        rows, problems = [], []
        for n, r in enumerate(it, start=2):
            rec = {k: ("" if v is None else str(v).strip()) for k, v in zip(ids, r) if k}
            if not rec.get("make"):
                continue
            try:
                rec["kw_from"], rec["kw_to"] = V.number(rec.get("kw_from")), V.number(rec.get("kw_to"))
                if rec["kw_from"] is None or rec["kw_to"] is None:
                    raise V.Unclear("empty")
            except V.Unclear:
                problems.append(f"{path.name} row {n}: kW from / kW to must be numbers")
                continue
            rec["_row"] = n
            rows.append(rec)
    finally:
        wb.close()
    _cache[key] = (rows, problems)
    return rows, problems


def inverter_kws(ctx, row) -> list:
    """kW of each inverter (from the serials, e.g. SN1 - 2kw); without them, the inverter capacity."""
    kws = [it.get("kw") for it in ctx.get("inverters", [])]
    if kws and all(kws):
        return [float(k) for k in kws]
    try:
        cap = V.number(row.get("inverter_capacity"))
    except V.Unclear:
        cap = None
    return [cap] if cap else []


def choose(path, make, kws) -> tuple:
    """-> ({spec_*: value}, problem text or "")."""
    rows, problems = load(path)
    name = Path(path).name
    if not rows and problems:
        return {}, problems[0]
    if not kws:
        return {}, "inverter kW not known (write e.g. SN123 - 3kw, or the inverter capacity)"
    m = squash(make)
    chosen = {}
    for kw in kws:
        fits = [r for r in rows if squash(r["make"]) and squash(r["make"]) in m and r["kw_from"] <= kw <= r["kw_to"]]
        if not fits:
            return {}, (f"no electrical values for {make} {V.fmt_number(kw)} kW in {name}: add a row for it"
                        + (f" ({problems[0]})" if problems else ""))
        if len(fits) > 1:
            return {}, (f"{name}: rows {', '.join(str(r['_row']) for r in fits)} all fit {make} "
                        f"{V.fmt_number(kw)} kW; keep only the right one")
        chosen[fits[0]["_row"]] = fits[0]
    if len(chosen) > 1:
        return {}, (f"the inverters need different electrical values ({name} rows "
                    f"{', '.join(str(n) for n in chosen)}); make this Annexure by hand")
    row = next(iter(chosen.values()))
    if squash(row.get("checked")) not in ("yes", "y"):
        return {}, (f"electrical values for {row['make']} (row {row['_row']} of {name}) are not checked yet: "
                    "compare them with the datasheet and write yes in Checked")
    empty = [LABEL[k] for k in VALUE_KEYS if not row.get(k)]
    if empty:
        return {}, f"{name} row {row['_row']}: empty {', '.join(empty)}"
    return {k: row[k] for k in VALUE_KEYS}, ""
