"""Reads EB PDFs from one folder per state, text PDFs only (pypdf): KSEB bills for Kerala,
TNEB service details for Tamil Nadu (tn_eb.py; state.json "eb_reader": "tneb").

The customer sheet is the master: when it already has section, tariff, supply
voltage and connected load, no PDF is needed. Otherwise the PDF fills only the
cells that are empty; it never overwrites a value in the sheet.

No OCR, on purpose: values are taken exactly as printed. A scanned PDF is
reported and not read. Each PDF is matched to a customer by the consumer
number printed inside it, not by its file name.

Circle is not printed on KSEB bills; it comes from the CRM.
"""
import json
import re
from pathlib import Path

from pypdf import PdfReader

from .config import sheet_field_ids, open_sheet
from . import values as V
from .logs import StateLog, who
from .store import ServiceChanges, WorkingSheet, now_text

PARSER_VERSION = "p2"      # change when parse() changes, so old cached results are read again
READ_FIELDS = ["section", "tariff_category", "supply_voltage", "phase", "connected_load_w"]


def read_fields(state) -> list:
    """The EB values this state's sheet has a column for (section is always there). A value no column holds
    and no document prints (e.g. Tamil Nadu: supply voltage, connected load) is not read from the PDF."""
    ids = set(getattr(state, "field_ids", None) or READ_FIELDS)
    return [f for f in READ_FIELDS if f == "section" or f in ids]


MASTER_KEY = {"customer_name": "eb_name"}          # sheet field -> key of the value read from the PDF


def master_fields(state) -> list:
    """Sheet fields the EB PDF fills and replaces (state.json master "document"); [] when the sheet is the master."""
    if getattr(state, "master", "sheet") != "document":
        return []
    return list(state.master_fields)


def _same(a, b) -> bool:
    """Same text apart from case, spaces and punctuation: not a change."""
    norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s or "").lower())
    return norm(a) == norm(b)


def pdf_text(path) -> str:
    return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)


def parse(text: str) -> dict:
    """KSEB bill text -> values. Raises V.Unclear naming what could not be found."""
    if len(text.strip()) < 50:
        raise V.Unclear("scanned PDF (no text), not read")
    out, missing = {}, []
    m = re.search(r"Consumer#\s*(\d{13})\b", text)
    out["consumer_no"] = m.group(1) if m else missing.append("consumer number")
    m = re.search(r"Section\s+\[(\d+)\]\s*-\s*Electrical Section\s+(.+?)\s+Phone#", text)
    if m:
        out["section_code"], out["section"] = m.group(1), m.group(2).strip()
    else:
        missing.append("section")
    m = re.search(r"Name & Mailing Address[ \t]*\n[ \t]*([^\n]+)", text)      # the name line only; the address is not used
    if m:
        out["eb_name"] = V.clean_text(m.group(1))
    else:
        missing.append("name")
    m = re.search(r"Tariff/Phase\s+(.+?)/(Single|Three)\b", text)
    if m:
        out["tariff_category"], out["supply_voltage"] = m.group(1).strip(), f"{m.group(2)} Phase"
        out["phase"] = m.group(2)            # same thing; the WCR prints just "Single" / "Three"
    else:
        missing.append("tariff/phase")
    m = re.search(r"Connected Load\s+(\d+)\s*Watts", text)
    out["connected_load_w"] = m.group(1) if m else missing.append("connected load")
    if missing:
        raise V.Unclear("could not find " + ", ".join(missing))
    return out


def parser_for(state):
    """KSEB bill (Kerala) or TNEB service details (Tamil Nadu), from state.json "eb_reader"."""
    if getattr(state, "eb_reader", "kseb") == "tneb":
        from . import tn_eb
        return tn_eb.parse
    return parse


def same_name(a: str, b: str) -> bool:
    norm = lambda s: re.sub(r"[^A-Z]", "", (s or "").upper())
    return bool(norm(a)) and norm(a) == norm(b)


# ---------- reading the folder ----------

def scan_folder(state) -> tuple:
    """-> ({consumer_no: [(file name, values)]}, [(file name, problem)]).
    Results are cached per file (name + size + time) so only new PDFs are read."""
    folder = state.eb_pdf_dir
    if not folder or not Path(folder).is_dir():
        return {}, []
    cache_file = Path(state.data_dir) / "eb_cache.json"
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    index, problems, fresh = {}, [], {}
    reader = getattr(state, "eb_reader", "kseb")
    # Kerala's cache stays valid; "a2": Tamil Nadu addresses re-read with spaces at the line breaks
    version = PARSER_VERSION if reader == "kseb" else f"{reader}-{PARSER_VERSION}-a4"   # a3: name glued; a4: circle read
    read = parser_for(state)
    for pdf in sorted(Path(folder).glob("*.pdf")):
        st = pdf.stat()
        key = f"{version}|{pdf.name}|{st.st_size}|{int(st.st_mtime)}"
        entry = cache.get(key)
        if entry is not None and "values" in entry and not all(k in entry["values"] for k in read_fields(state)):
            entry = None                      # read before a field was added (e.g. phase): read again
        if entry is None:
            try:
                entry = {"values": read(pdf_text(pdf), pdf) if reader == "tneb" else read(pdf_text(pdf))}
            except V.Unclear as e:
                entry = {"problem": str(e)}
            except Exception as e:
                entry = {"problem": f"cannot open: {e}"}
        fresh[key] = entry
        if "values" in entry:
            index.setdefault(entry["values"]["consumer_no"], []).append((pdf.name, entry["values"]))
        else:
            problems.append((pdf.name, entry["problem"]))
    if fresh != cache:
        Path(state.data_dir).mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(fresh, indent=1), encoding="utf-8")
    return index, problems


def sync(cfg, state) -> list:
    """Brings EB values into the working sheet. Rows staff confirmed are left alone.
    Returns the PDFs that could not be read, as text lines."""
    sheet = open_sheet(cfg, state)
    rows = sheet.load()
    index, problems = scan_folder(state)      # empty when the EB folder is missing
    log = StateLog(state.data_dir)
    changed = False
    master = master_fields(state)
    replaced = []
    for cno, row in rows.items():
        if row.get("_tab"):                  # second tab (Warranty Card): no EB PDF needed or read
            continue
        if row.get("eb_status") == "confirmed":
            continue
        if master:
            changed |= _sync_master(state, cno, row, index, master, log, replaced)
            continue
        empty = [k for k in read_fields(state) if not (row.get(k) or "").strip()]
        if not empty:
            # The sheet already has every EB value: it is the master, no PDF needed.
            # (Values the PDF filled earlier keep their status, e.g. "name differs".)
            if row.get("eb_status") not in ("from sheet", "read", "name differs"):
                row.update({"eb_status": "from sheet", "eb_note": ""})
                changed = True
            continue
        if row.get("eb_status") == "from sheet":      # a value was cleared: read the PDF again
            row["eb_status"] = ""
        hits = index.get(cno, [])
        update = {}
        if not hits:
            update = {"eb_status": "no EB PDF",
                      "eb_note": "no PDF in the EB folder has this consumer number"}
        elif len({json.dumps(v, sort_keys=True) for _, v in hits}) > 1:
            update = {"eb_status": "EB PDFs disagree",
                      "eb_note": "different values in: " + ", ".join(f for f, _ in hits)}
        else:
            fname, v = hits[0]
            update = {k: v[k] for k in empty}       # only cells the sheet left empty
            update.update({"eb_section_code": v["section_code"], "eb_name": v["eb_name"], "eb_file": fname,
                           "eb_status": "read" if same_name(v["eb_name"], row.get("customer_name")) else "name differs",
                           "eb_note": ""})
        if any((row.get(k) or "") != (val or "") for k, val in update.items()):
            row.update(update)
            row["last_changed"] = now_text()
            changed = True
            log.write(f"EB: {who(cno, row.get('customer_name'))} -> {update['eb_status']}")
    if changed:
        sheet.save(rows)
        ServiceChanges(state.data_dir).add(replaced)       # after the sheet is saved: never an alert for a lost change
    return [f"{f}: {p}" for f, p in problems]


def _sync_master(state, cno, row, index, master, log, replaced) -> bool:
    """The EB PDF is the master (Tamil Nadu): its name, address, section, tariff and phase go into the sheet, also over
    a value staff typed. Every replaced value is recorded (old and new). A customer without a readable PDF is marked
    "no EB PDF" whatever the sheet holds. Rows staff confirmed (double-click, Confirm) are not touched. Returns True if the row changed."""
    from .store import _label
    hits = index.get(cno, [])
    if not hits:
        update = {"eb_status": "no EB PDF", "eb_note": "no PDF in the EB folder has this consumer number"}
    elif len({json.dumps(v, sort_keys=True) for _, v in hits}) > 1:
        update = {"eb_status": "EB PDFs disagree", "eb_note": "different values in: " + ", ".join(f for f, _ in hits)}
    else:
        fname, v = hits[0]
        update = {"eb_status": "read", "eb_note": "", "eb_file": fname, "eb_name": v.get("eb_name", ""),
                  "eb_section_code": v.get("section_code", "")}
        for f in master + [x for x in read_fields(state) if x not in master]:
            new = (v.get(MASTER_KEY.get(f, f)) or "").strip()
            old = (row.get(f) or "").strip()
            if not new:
                continue
            if _same(old, new):
                # same letters: the sheet's text is kept (staff's spacing), unless it is the glued form, i.e. the
                # service details address with spaces lost at the line breaks (fewer spaces than the PDF's)
                if not (f == "address" and old.count(" ") < new.count(" ")):
                    continue
            update[f] = new
            if old:                               # a value was there: recorded and shown, never silent
                replaced.append({"cno": cno, "name": row.get("customer_name", ""), "field": f, "label": _label(f),
                                 "old": old, "new": new, "file": fname})
                log.write(f"service details replaced: {who(cno, row.get('customer_name'))} {_label(f)}: "
                          f"'{old}' -> '{new}'")
    if all((row.get(k) or "") == (val or "") for k, val in update.items()):
        return False
    row.update(update)
    row["last_changed"] = now_text()
    log.write(f"EB: {who(cno, row.get('customer_name'))} -> {update['eb_status']}")
    return True


def confirm(cfg, state, cno, values: dict):
    """Staff checked the EB values (and may have corrected them)."""
    sheet = open_sheet(cfg, state)
    rows = sheet.load()
    row = rows[cno]
    corrected = [k for k, v in values.items() if (row.get(k) or "") != v]
    changes = [f"{k}: '{row.get(k) or ''}' -> '{values[k]}'" for k in corrected]
    row.update(values)
    row["eb_status"] = "confirmed"
    row["eb_note"] = "checked by staff" + (f", corrected: {', '.join(corrected)}" if corrected else "")
    row["last_changed"] = now_text()
    sheet.save(rows)
    StateLog(state.data_dir).write(f"EB confirmed by staff for {who(cno, row.get('customer_name'))}"
                                   + (f" (corrected {'; '.join(changes)})" if changes else ""))


def unconfirm(cfg, state, cno):
    """Undo Confirm: the row is read from the EB PDF again (Tamil Nadu: the PDF replaces the values again)."""
    sheet = open_sheet(cfg, state)
    rows = sheet.load()
    row = rows[cno]
    row["eb_status"] = ""
    row["eb_note"] = "confirm undone by staff; EB PDF used again"
    row["last_changed"] = now_text()
    sheet.save(rows)
    StateLog(state.data_dir).write(f"EB confirm undone by staff for {who(cno, row.get('customer_name'))}")
