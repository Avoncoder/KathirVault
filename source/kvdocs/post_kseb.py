"""Post-installation KSEB bills: fill the Sheet commissioning date only when blank.
Bills are matched by Consumer Number printed inside the PDF, never by filename.
"""
import json
import re
import datetime as dt
from pathlib import Path
from pypdf import PdfReader

from .config import sheet_field_ids, open_sheet


def pdf_text(path) -> str:
    return "\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages)


def parse(text: str) -> dict:
    """Return consumer_no and commissioning_date (DD-MM-YYYY); date may be missing."""
    consumer = re.search(r"Consumer\s*#\s*(\d{13})\b", text, re.I)
    date = re.search(r"Grid\s+Connected\s+On\s*[:\-]?\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})", text, re.I)
    out = {"consumer_no": consumer.group(1) if consumer else "", "commissioning_date": ""}
    if date:
        raw = date.group(1).replace("/", "-").replace(".", "-")
        a, b, y = raw.split("-")
        parsed = dt.date(int(y), int(b), int(a))
        out["commissioning_date"] = parsed.strftime("%d-%m-%Y")
    return out


PARSER_VERSION = "p1"      # change when parse() changes, so old cache entries are not used


def scan(folder: Path, cache_dir=None) -> tuple[dict, list]:
    """Index readable bills by Consumer Number; report unreadable files separately.
    With cache_dir, each PDF is read once (cache key: path|size|time|parser version)."""
    index, problems = {}, []
    folder = Path(folder) if folder else None
    if not folder or not folder.is_dir():
        return index, problems
    cache_file = Path(cache_dir) / "post_kseb_cache.json" if cache_dir else None
    cache = {}
    if cache_file:
        try:
            cache = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
    fresh = {}
    for pdf in sorted(folder.rglob("*.pdf"), key=lambda p: str(p).lower()):
        try:
            st = pdf.stat()
            ck = f"{PARSER_VERSION}|{pdf.relative_to(folder)}|{st.st_size}|{int(st.st_mtime)}"
            entry = cache.get(ck)
            if entry is None:
                try:
                    entry = {"values": parse(pdf_text(pdf))}
                except Exception as exc:
                    entry = {"problem": f"{pdf.name}: {exc}"}
            fresh[ck] = entry
            if "problem" in entry:
                problems.append(entry["problem"])
                continue
            values = entry["values"]
            if values["consumer_no"] and values["commissioning_date"]:
                index.setdefault(values["consumer_no"], []).append((pdf.name, values["commissioning_date"]))
        except Exception as exc:
            problems.append(f"{pdf.name}: {exc}")
    if cache_file and fresh != cache:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(fresh, indent=1), encoding="utf-8")
        except OSError:
            pass
    return index, problems


def sync_sheet(cfg, state, consumer_nos=None) -> dict:
    """Fill blank commissioning dates for selected customers and save to working Sheet.
    Existing dates are never overwritten. Ambiguous bill dates are not auto-saved.
    consumer_nos=None means every customer (used when the table loads).
    The "last changed" time is not touched: filling a date from a bill is not a change by staff.
    Returns summary counts for log/UI feedback.
    """
    from .store import WorkingSheet
    if getattr(state, "post_bill", "kseb") != "kseb":     # e.g. Tamil Nadu: no KSEB post-installation bill
        return {"filled": 0, "missing": 0, "ambiguous": 0, "problems": [], "conflicts": {}}
    sheet = open_sheet(cfg, state)
    rows = sheet.load()
    wanted = rows if consumer_nos is None else consumer_nos
    selected = [c for c in wanted if c in rows and not str(rows[c].get("commissioning_date") or "").strip()]
    if not selected:
        return {"filled": 0, "missing": 0, "ambiguous": 0, "problems": [], "conflicts": {}}
    if not state.post_kseb_dir:
        return {"filled": 0, "missing": len(selected), "ambiguous": 0, "problems": [], "conflicts": {}}
    index, problems = scan(state.post_kseb_dir, state.data_dir)
    filled = missing = ambiguous = 0
    conflicts = {}                  # consumer no -> text naming the bills that disagree
    changed = False
    for cno in selected:
        hits = index.get(cno, [])
        dates = sorted(set(d for _, d in hits))
        if len(dates) == 1:
            rows[cno]["commissioning_date"] = dates[0]
            filled += 1
            changed = True
        elif len(dates) > 1:
            ambiguous += 1
            conflicts[cno] = ("post-installation bills give different commissioning dates: "
                              + "; ".join(f"{name} = {d}" for name, d in sorted(hits))
                              + ". Keep only the correct bill in the Post KSEB folder, or type the date in the sheet")
        else:
            missing += 1
    if changed:
        sheet.save(rows)
    return {"filled": filled, "missing": missing, "ambiguous": ambiguous, "problems": problems,
            "conflicts": conflicts}
