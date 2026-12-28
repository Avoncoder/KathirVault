"""Signed sales invoice (loan customers only).

The customer's GST sales invoice PDF (from GrowSmart, Zoho or saved by hand)
is found in the state's invoice folder by the Consumer No printed inside it.
Only page 1 (Original for Recipient) is kept, and the signature image is put
just above "Authorized Signatory". The invoice text itself is never changed.

The signature is the one image in the signature folder. Whoever signs, staff
replace that image; nothing is chosen in the tool. No image, or more than one,
stops the document.
"""
import io
import json
import re
import time
from pathlib import Path

from pypdf import PdfReader

from .config import sheet_field_ids, open_sheet
from . import values as V

IMAGE_TYPES = {".png", ".jpg", ".jpeg"}
# Where the sample (KMNRE_26-27_0495) has the sign, relative to the "Authorized Signatory" text.
SIGN_BOX = (-5.15, -36.8, 58.85, 0.7)      # x0, y0, x1, y1 offsets from that text's top-left


def parse(text: str) -> dict:
    """Invoice text (page 1) -> values. Raises V.Unclear naming what is missing."""
    if len(text.strip()) < 50:
        raise V.Unclear("scanned PDF (no text), not read")
    out, missing = {}, []
    m = re.search(r"Consumer No:\s*(\d+)", text)
    out["consumer_no"] = m.group(1) if m else missing.append("consumer number")
    m = re.search(r"Invoice No[ \t]*\n?[ \t]*(\S+)", text)
    out["invoice_no"] = m.group(1) if m else missing.append("invoice number")
    # Invoice date from common printed formats (date is optional for warranty card).
    m = re.search(r"Invoice\s*Date\s*[:\-]?\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})", text, re.I)
    out["invoice_date"] = V.clean_text(m.group(1)) if m else ""
    m = re.search(r"Billing Address\s*\n(.+)", text)
    out["name"] = V.clean_text(m.group(1)) if m else missing.append("customer name")
    m = re.search(r"Payment Terms\s*(.*?)\s*E-way Bill", text, re.S)
    out["payment_terms"] = V.clean_text(m.group(1).replace("\n", " ")) if m else ""
    out["loan"] = "LOAN" in out["payment_terms"].upper()
    out["text_compact"] = re.sub(r"\s+", "", text).upper()
    if "Authorized Signatory" not in text:
        missing.append("'Authorized Signatory' (where the sign goes)")
    if missing:
        raise V.Unclear("could not find " + ", ".join(missing))
    return out


def page1_text(path) -> str:
    return PdfReader(str(path)).pages[0].extract_text() or ""


# ---------- folder ----------

_memo = {}
PARSER_VERSION = "p2"      # change when parse() changes, so old cache entries are not used


def scan_folder(folder, cache_dir) -> tuple:
    """-> ({consumer_no: [(file name, values)]}, [(file name, problem)]). Cached per file."""
    if not folder or not Path(folder).is_dir():
        return {}, []
    key = str(folder)
    hit = _memo.get(key)
    if hit and time.time() - hit[0] < 5:          # the table evaluates every row; read once
        return hit[1]
    cache_file = Path(cache_dir) / "invoice_cache.json"
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    index, problems, fresh = {}, [], {}
    for pdf in sorted(Path(folder).glob("*.pdf")):
        st = pdf.stat()
        ck = f"{PARSER_VERSION}|{pdf.name}|{st.st_size}|{int(st.st_mtime)}"
        entry = cache.get(ck)
        if entry is None:
            try:
                entry = {"values": parse(page1_text(pdf))}
            except V.Unclear as e:
                entry = {"problem": str(e)}
            except Exception as e:
                entry = {"problem": f"cannot open: {e}"}
        fresh[ck] = entry
        if "values" in entry:
            index.setdefault(entry["values"]["consumer_no"], []).append((pdf.name, entry["values"]))
        else:
            problems.append((pdf.name, entry["problem"]))
    if fresh != cache:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(fresh, indent=1), encoding="utf-8")
    _memo[key] = (time.time(), (index, problems))
    return index, problems


def signature_image(sign_dir) -> tuple:
    """-> (path or None, problem text)."""
    files = [p for p in Path(sign_dir).glob("*") if p.suffix.lower() in IMAGE_TYPES] if sign_dir and \
        Path(sign_dir).is_dir() else []
    if not files:
        return None, f"no signature image in {sign_dir}"
    if len(files) > 1:
        return None, f"more than one image in the signature folder ({', '.join(p.name for p in files)}); keep only one"
    return files[0], ""


def find(state, cfg, ctx) -> tuple:
    """-> (invoice file path or None, values, [problems]) for one customer."""
    index, _ = scan_folder(state.invoice_pdf_dir, state.data_dir)
    if not state.invoice_pdf_dir or not Path(state.invoice_pdf_dir).is_dir():
        return None, {}, ["invoice folder not chosen (Files > Sales invoice PDFs)"]
    hits = index.get(ctx.get("consumer_no", ""), [])
    if not hits:
        return None, {}, ["no sales invoice PDF found for this consumer number"]
    if len({v["invoice_no"] for _, v in hits}) > 1:
        return None, {}, ["more than one invoice for this consumer: " + ", ".join(f for f, _ in hits)]
    fname, v = hits[0]
    probs = []
    # 19 Nov 2026: the sheet decides. A customer whose Payment mode says Loan gets the signed invoice even
    # when the invoice's own Payment Terms do not mention a loan (e.g. "2000 ADVANCE PAID").
    # Inverter serials that differ from the invoice are confirmed by staff at Start (compare_serials), not blocked here.
    return Path(state.invoice_pdf_dir) / fname, v, probs


def compare_serials(state, cfg, ctx):
    """Compare Sheet inverter serials with the serials detectable on the invoice.
    Returns (sheet_serials, found_serials, missing_serials, mismatch).
    mismatch is True only when some Sheet serial is not on the invoice AND the invoice does print serials
    (an invoice with no serial information at all does not ask staff)."""
    path, values, _ = find(state, cfg, ctx)
    sheet_serials = list(ctx.get("inverter_serial_list", []) or [])
    if not path or not values or not sheet_serials:
        return sheet_serials, [], [], False
    compact = values.get("text_compact", "")
    found = [s for s in sheet_serials if re.sub(r"\s+", "", s).upper() in compact]
    missing = [s for s in sheet_serials if s not in found]
    # Zero matches is not the same as "no serials on the invoice": an invoice may carry completely different
    # serials and must then be confirmed. Known layouts print serials after Microinverter/Inverter or
    # Serial/SN labels; this marker check avoids asking when the invoice truly has no serial information.
    has_invoice_serial_marker = bool(re.search(
        r'(?:MICROINVERTER\s*[-:]\s*[A-Z0-9]|INVERTER\s*[-:]\s*[A-Z0-9]|'
        r'SERIAL(?:NO|NUMBER)?\s*[:#-]\s*[A-Z0-9]|S/?N\s*[:#-]\s*[A-Z0-9])',
        compact, re.I))
    mismatch = bool(missing) and has_invoice_serial_marker
    return sheet_serials, found, missing, mismatch


def problems(state, cfg, ctx) -> list:
    _, _, probs = find(state, cfg, ctx)
    _, sp = signature_image(cfg.signature_dir)
    return probs + ([sp] if sp else [])


# ---------- making the signed page ----------

def _sign_png(path) -> bytes:
    """Signature with its white background made transparent, so it never hides text."""
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    px = [(r, g, b, 0 if min(r, g, b) > 235 else a) for r, g, b, a in im.getdata()]
    im.putdata(px)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def make_signed(src_pdf, sign_path, out_pdf):
    import fitz
    src = fitz.open(str(src_pdf))
    doc = fitz.open()
    doc.insert_pdf(src, from_page=0, to_page=0)       # page 1 only
    page = doc[0]
    spots = page.search_for("Authorized Signatory")
    if not spots:
        raise RuntimeError("'Authorized Signatory' not found on page 1")
    t = spots[-1]
    box = fitz.Rect(t.x0 + SIGN_BOX[0], t.y0 + SIGN_BOX[1], t.x0 + SIGN_BOX[2], t.y0 + SIGN_BOX[3])
    page.insert_image(box, stream=_sign_png(sign_path), keep_proportion=True)
    doc.save(str(out_pdf), garbage=3, deflate=True)


def sync_sheet_values(cfg, state) -> int:
    """Fill missing invoice number/date in the working sheet from matching invoice PDFs.

    Sheet values are authoritative: never overwrite existing values. Only unambiguous
    invoice matches are saved back, so future runs use the sheet without rescanning.
    Returns the number of customer rows updated.
    """
    from .store import WorkingSheet
    sheet = open_sheet(cfg, state)
    rows = sheet.load()
    if not rows:
        return 0
    # Skip PDF scanning when every customer already has both values.
    needs_lookup = any(not (r.get("invoice_no") or "").strip() or not (r.get("invoice_date") or "").strip()
                       for r in rows.values())
    if not needs_lookup:
        return 0
    index, _problems = scan_folder(state.invoice_pdf_dir, state.data_dir)
    changed = 0
    for cno, row in rows.items():
        missing_no = not (row.get("invoice_no") or "").strip()
        missing_date = not (row.get("invoice_date") or "").strip()
        if not (missing_no or missing_date):
            continue
        hits = index.get(cno, [])
        if not hits:
            continue
        # Multiple PDFs are safe only if they agree on every value we need to fill.
        values = [v for _name, v in hits]
        invoice_nos = {v.get("invoice_no", "") for v in values if v.get("invoice_no")}
        dates = {v.get("invoice_date", "") for v in values if v.get("invoice_date")}
        update = {}
        if missing_no and len(invoice_nos) == 1:
            update["invoice_no"] = next(iter(invoice_nos))
        if missing_date and len(dates) == 1:
            update["invoice_date"] = next(iter(dates))
        if update:
            row.update(update)          # "last changed" is not touched: this is not a change by staff
            changed += 1
    if changed:
        sheet.save(rows)
    return changed
