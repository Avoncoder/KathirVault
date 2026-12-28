"""On-demand Warranty Card generation from any external .xlsx / .xlsm workbook.

Reads the chosen workbook read-only (never modifies it, never stores it in app.json),
supports page-by-page browsing for thousands of rows, flexible column mapping,
combined panel/inverter fields, and writes only Warranty Cards into
<output_dir>/Warranty Card/<Customer>_<ConsumerNo>/.
"""
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

from docxtpl import DocxTemplate
from openpyxl import load_workbook

from . import checks
from . import values as V
from .generate import CustomerResult, safe_filename
from .store import _cell_text

WC_FIELDS = [
    ("consumer_no", "Consumer no"),
    ("customer_name", "Customer name"),
    ("address", "Address"),
    ("commissioning_date", "Commissioning date"),
    ("module_make", "Panel make / combined"),
    ("module_type", "Panel type"),
    ("module_watts", "Watts per panel (Wp)"),
    ("module_count", "Number of panels"),
    ("module_serials", "Panel serial numbers"),
    ("capacity_kw", "Capacity (kW)"),
    ("inverter_make", "Inverter make / combined"),
    ("inverter_capacity", "Inverter capacity (kW)"),
    ("inverter_serial", "Inverter serial numbers"),
    ("invoice_no", "Invoice number"),
    ("invoice_date", "Invoice date"),
    ("plant_type", "Type of plant"),
]

_ALIASES = {
    "consumer_no": ("consumer number", "consumer no", "consumerno", "consumer_no", "service no"),
    "customer_name": ("customer name", "cn name", "name", "customer_name"),
    "address": ("address", "customer address"),
    "commissioning_date": ("commissioning date", "commissioned", "date of commissioning", "comm date", "date of commissioned"),
    "module_make": ("panel make", "module make", "panel make / type", "module_make"),
    "module_type": ("panel type", "module type", "module_type"),
    "module_watts": ("module watts", "watts per panel", "watts per panel (wp)", "panel watts", "wp", "module_watts"),
    "module_count": ("panel quantity", "number of panels", "no of panels", "panel qty", "module count", "module_count"),
    "module_serials": ("panel serial number", "panel serial numbers", "module serials", "panel sn", "module_serials"),
    "capacity_kw": ("kw", "installed capacity (kw)", "capacity (kw)", "capacity_kw", "system kw"),
    "inverter_make": ("inverter", "inverter make", "inverter brand", "inverter_make"),
    "inverter_capacity": ("inverter capacity", "inverter kw", "inverter_capacity"),
    "inverter_serial": ("inverter serial no", "inverter serial numbers", "inverter serial", "inverter sn", "inverter_serial"),
    "invoice_no": ("invoice number", "invoice no", "kathirvault invoice number", "invoice_no"),
    "invoice_date": ("invoice date", "invoice_date"),
    "plant_type": ("type of plant", "plant type", "plant_type"),
}


def _clean_header(v) -> str:
    return re.sub(r"\s+", " ", _cell_text(v)).strip()


def _detect_header_row(ws) -> tuple:
    """Scan top rows for a row containing consumer/name headers; -> (1-based row, [headers])."""
    best = None
    for n, row in enumerate(ws.iter_rows(max_row=25, values_only=True), start=1):
        vals = [_clean_header(x) for x in row]
        non_empty = [v for v in vals if v]
        if len(non_empty) < 2:
            continue
        low = {v.lower() for v in non_empty}
        if any(a in low for a in _ALIASES["consumer_no"]):
            return n, vals
        if best is None and any(a in low for a in _ALIASES["customer_name"]):
            best = (n, vals)
    return best or (1, [])


def _suggest_mapping(headers: list) -> dict:
    """Auto-match Excel column headers to WC_FIELDS."""
    by_low = {}
    for h in headers:
        if h and h.lower() not in by_low:
            by_low[h.lower()] = h
    mapping = {}
    for fid, _ in WC_FIELDS:
        hit = ""
        for alias in _ALIASES.get(fid, ()):
            if alias in by_low:
                hit = by_low[alias]
                break
        if not hit:
            for h in headers:
                hl = h.lower()
                if h and any(alias in hl for alias in _ALIASES.get(fid, ())):
                    hit = h
                    break
        mapping[fid] = hit
    return mapping


def _header_sig(headers: list) -> str:
    norm = "|".join(h.lower() for h in headers if h)
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]


def _mappings_file(state) -> Path:
    return Path(state.data_dir) / "warranty_excel_mappings.json"


def load_saved_mapping(state, headers: list) -> dict:
    suggested = _suggest_mapping(headers)
    p = _mappings_file(state)
    if not p.is_file():
        return suggested
    try:
        saved = json.loads(p.read_text(encoding="utf-8")).get(_header_sig(headers))
        if isinstance(saved, dict):
            valid = set(headers)
            for fid, _ in WC_FIELDS:
                if saved.get(fid) in valid or saved.get(fid) == "":
                    suggested[fid] = saved[fid]
    except Exception:
        pass
    return suggested


def save_mapping(state, headers: list, mapping: dict):
    p = _mappings_file(state)
    try:
        all_m = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except Exception:
        all_m = {}
    all_m[_header_sig(headers)] = {fid: mapping.get(fid, "") for fid, _ in WC_FIELDS}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(all_m, indent=2, ensure_ascii=False), encoding="utf-8")


def inspect_file(state, path: str, sheet_name: str = None, header_row: int = None) -> dict:
    """Read workbook metadata and headers read-only without modifying the file."""
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        sheets = list(wb.sheetnames)
        sname = sheet_name if sheet_name in sheets else sheets[0]
        ws = wb[sname]
        if header_row and header_row >= 1:
            row_vals = next(ws.iter_rows(min_row=header_row, max_row=header_row, values_only=True), ())
            hdr_row, headers = int(header_row), [_clean_header(x) for x in row_vals]
        else:
            hdr_row, headers = _detect_header_row(ws)
    finally:
        wb.close()
    headers = [h for h in headers if h]
    return {
        "path": str(path),
        "name": Path(path).name,
        "sheets": sheets,
        "sheet": sname,
        "header_row": hdr_row,
        "headers": headers,
        "fields": [{"id": fid, "label": lbl} for fid, lbl in WC_FIELDS],
        "mapping": load_saved_mapping(state, headers),
    }


def _row_to_record(raw_row: tuple, col_idx: dict, mapping: dict) -> dict:
    rec = {}
    for fid, _ in WC_FIELDS:
        col_name = mapping.get(fid, "")
        idx = col_idx.get(col_name)
        val = raw_row[idx] if idx is not None and idx < len(raw_row) else None
        if isinstance(val, (dt.datetime, dt.date)):
            rec[fid] = val.strftime("%d.%m.%Y")
        else:
            rec[fid] = _cell_text(val)
    return rec


def load_page(path: str, sheet_name: str, header_row: int, mapping: dict,
              page: int = 1, page_size: int = 200, query: str = "") -> dict:
    """Stream workbook read-only and return one 200-row page matching query."""
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.worksheets[0]
        hdr_vals = next(ws.iter_rows(min_row=header_row, max_row=header_row, values_only=True), ())
        col_idx = {_clean_header(h): i for i, h in enumerate(hdr_vals) if _clean_header(h)}
        q = (query or "").strip().lower()
        cno_idx = col_idx.get(mapping.get("consumer_no", ""))
        name_idx = col_idx.get(mapping.get("customer_name", ""))
        panel_idx = col_idx.get(mapping.get("module_make", ""))
        comm_idx = col_idx.get(mapping.get("commissioning_date", ""))

        matched = []
        for r in ws.iter_rows(min_row=header_row + 1, values_only=True):
            cno = _cell_text(r[cno_idx]) if cno_idx is not None and cno_idx < len(r) else ""
            name = _cell_text(r[name_idx]) if name_idx is not None and name_idx < len(r) else ""
            if not cno and not name:
                continue
            if q and q not in cno.lower() and q not in name.lower():
                continue
            panel = _cell_text(r[panel_idx]) if panel_idx is not None and panel_idx < len(r) else ""
            comm_raw = r[comm_idx] if comm_idx is not None and comm_idx < len(r) else None
            comm = comm_raw.strftime("%d.%m.%Y") if isinstance(comm_raw, (dt.datetime, dt.date)) else _cell_text(comm_raw)
            matched.append({"cno": cno, "name": name, "panel": panel, "comm": comm})
    finally:
        wb.close()

    matched.reverse()                          # bottom-to-top (newest rows first, like Main sheet)
    total = len(matched)
    pages = max(1, (total + page_size - 1) // page_size)
    page = max(1, min(page, pages))
    start = (page - 1) * page_size
    return {"total": total, "page": page, "pages": pages, "page_size": page_size,
            "rows": matched[start:start + page_size]}


def _build_warranty_context(rec: dict, state, cfg) -> dict:
    """Build Warranty Card template context from mapped row, handling combined panel/inverter cells."""
    row = dict(rec)
    if not row.get("plant_type"):
        row["plant_type"] = "Ongrid"
    # If combined Panel Make holds watts (e.g. "Adani 343" or "ADANI TOPCON 560"), extract it if blank
    # and strip it from module_make_type so "{{ module_make_type }} {{ module_watts }}" never repeats it.
    make_clean = V.clean_text(row.get("module_make", ""))
    m_watts = re.search(r"\b(\d{3})\s*(?:wp|w)?\b\s*$", make_clean, re.I)
    if not row.get("module_watts") and m_watts:
        row["module_watts"] = m_watts.group(1)
    ctx, _ = checks.build_context(row, cfg, state)     # state: several watts (610/615/620) printed as typed (TN)
    if not row.get("module_type") and make_clean:
        stripped = re.sub(r"\s*\b\d{3}\s*(?:wp|w)?\b\s*$", "", make_clean, flags=re.I).strip() if m_watts else make_clean
        ctx["module_make_type"] = stripped or make_clean
    inv_make = V.clean_text(row.get("inverter_make", ""))
    if inv_make and re.search(r"(?:\d|\b)kw\b", inv_make, re.I):
        ctx["warranty_card_inverter_make_capacity"] = re.sub(r"(?i)((?:\d|\b)kw\b)(?:\s+\bkw\b)+", r"\1", inv_make)
    dc = checks.dc_capacity(ctx, state)
    if not dc and ctx.get("module_count") and ctx.get("module_watts"):
        try:
            dc = V.fmt_number(round(float(ctx["module_count"]) * float(ctx["module_watts"]) / 1000, 3))
        except (TypeError, ValueError):
            dc = ""
    ctx["dc_capacity_kw"] = dc or ctx.get("capacity_kw", "")
    if not ctx.get("inverter_serial_kw") and ctx.get("inverter_serial"):
        ctx["inverter_serial_kw"] = ctx["inverter_serial"]
    ctx["inverter_warranty_statement"] = checks.inverter_warranty_statement(
        row.get("inverter_make", ""), getattr(state, "inverter_warranty_years", None)
    )
    return ctx


def generate_selected(cfg, sid: str, path: str, sheet_name: str, header_row: int,
                      mapping: dict, consumer_nos: list, pdf_maker=None, progress=None) -> list:
    """Create only Warranty Card PDFs (into <output_dir>/Warranty Card/<Customer>_<Cno>/) for selected consumers."""
    state = cfg.states[sid]
    doc = state.doc("warranty_card")
    if not doc or doc.error:
        raise ValueError(doc.error if doc else "Warranty Card is not configured in catalog.json")
    want = [str(c).strip() for c in consumer_nos if str(c).strip()]
    want_set = set(want)

    records = {}
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.worksheets[0]
        hdr_vals = next(ws.iter_rows(min_row=header_row, max_row=header_row, values_only=True), ())
        col_idx = {_clean_header(h): i for i, h in enumerate(hdr_vals) if _clean_header(h)}
        for r in ws.iter_rows(min_row=header_row + 1, values_only=True):
            rec = _row_to_record(r, col_idx, mapping)
            cno = rec.get("consumer_no", "")
            if cno in want_set and cno not in records:
                records[cno] = rec
    finally:
        wb.close()

    out_root = Path(state.output_dir) / "Warranty Card"
    own_maker = pdf_maker is None
    if own_maker:
        from .pdf import PdfMaker
        pdf_maker = PdfMaker(cfg.pdf_engines)
    results = []
    try:
        for i, cno in enumerate(want):
            res = CustomerResult(consumer_no=cno)
            rec = records.get(cno)
            if not rec:
                res.problems.append("not found in the selected Excel sheet")
            elif not rec.get("customer_name"):
                res.problems.append("missing: Customer name")
            elif not rec.get("commissioning_date"):
                res.not_made.append("Warranty Card: missing: Commissioning date")
            else:
                ctx = _build_warranty_context(rec, state, cfg)
                res.customer_name = ctx.get("customer_name", "")
                folder_name = safe_filename(f"{res.customer_name}_{cno}".strip("_")) or safe_filename(cno)
                folder = out_root / folder_name
                folder.mkdir(parents=True, exist_ok=True)
                stem = safe_filename(f"{cno}-Warranty Card")
                docx_path = folder / f"{stem}.docx"
                pdf_path = folder / f"{stem}.pdf"
                t = DocxTemplate(str(doc.template_for(ctx)))
                t.render(ctx)
                t.save(str(docx_path))
                pdf_maker.convert(docx_path, pdf_path)
                if not cfg.keep_docx:
                    docx_path.unlink(missing_ok=True)
                res.folder = str(folder)
                res.created.append(pdf_path.name)
            results.append(res)
            if progress:
                progress(i + 1, len(want), res)
    finally:
        if own_maker:
            pdf_maker.close()
    return results
