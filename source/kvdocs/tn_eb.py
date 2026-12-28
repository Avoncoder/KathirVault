"""Tamil Nadu EB PDF: the TNEB "SERVICE DETAILS" page (tneb.tnebnet.org, printed to PDF).
Text PDFs only (pypdf), no OCR. Used by eb.py when state.json says "eb_reader": "tneb".

Gives the same values as a KSEB bill, so the rest of the tool does not change:
  CONSUMER NAME:G.SWAMINATHAN CONSUMER NUMBER: 062240111999
  PHASE  3                       -> phase "Three", supply voltage "Three Phase"
  SANCTIONED LOAD 5 KW           -> connected load 5000 (watts)
  SECTION 224-AE/O&M/K.K.Nagar   -> section "AE/O&M/K.K.Nagar", section code 224
  ADDRESS ... MCD AS ON          -> address, as printed (short, words can run together, can be cut off)
  TARIFF CODE  LA1A / DOMESTIC   -> tariff "LA1A"
The address is as TNEB prints it: short, words can run together, and it can be cut off at the line end. It is used
because for Tamil Nadu the service details are the master (state.json "master": "document"); every replaced value is kept.
"""
import re

from . import values as V


def address_with_breaks(pdf, merged: str) -> str:
    """The address cell wraps onto several lines and pypdf's text glues them together ("SRI" + "PADMAGIRI" ->
    "SRIPADMAGIRI"). Re-read page 1 piece by piece with positions: find the run of pieces that spells the address and
    put a space wherever a piece starts on a new line. The cell wraps at spaces, so the space is right. If the run
    cannot be found exactly, the glued address is kept as it was."""
    target = re.sub(r"\s+", "", merged or "")
    if not pdf or not target:
        return merged
    try:
        from pypdf import PdfReader
        frags = []

        def visit(text, cm, tm, _font, _size):
            if text and text.strip():
                frags.append((text, cm[1] * tm[4] + cm[3] * tm[5] + cm[5]))       # (text, y on the page)
        PdfReader(str(pdf)).pages[0].extract_text(visitor_text=visit)
    except Exception:
        return merged
    for i in range(len(frags)):
        acc, j = "", i
        while j < len(frags) and len(acc) < len(target):
            acc += re.sub(r"\s+", "", frags[j][0])
            j += 1
            if not target.startswith(acc):
                break
        if acc == target:
            out = frags[i][0]
            for k in range(i + 1, j):
                out += ("" if abs(frags[k][1] - frags[k - 1][1]) < 1 else " ") + frags[k][0]
            return V.clean_text(out)
    return merged


def parse(text: str, pdf=None) -> dict:
    """TNEB service details text -> values. Raises V.Unclear naming what could not be found.
    pdf (the file) lets the address keep its spaces at the line breaks."""
    if len(text.strip()) < 50:
        raise V.Unclear("scanned PDF (no text), not read")
    out, missing = {}, []
    m = re.search(r"CONSUMER\s*NUMBER\s*:\s*(\d{11,12})\b", text, re.I)
    out["consumer_no"] = m.group(1) if m else missing.append("consumer number")
    # the name can run straight into "CONSUMER NUMBER" with no space (pypdf adds no space for a small gap)
    m = re.search(r"CONSUMER\s*NAME\s*:\s*(.+?)\s*CONSUMER\s*NUMBER", text, re.I | re.S)
    if m:
        out["eb_name"] = V.clean_text(m.group(1)).rstrip(".")
    else:
        missing.append("name")
    m = re.search(r"\bADDRESS\s+(.+?)\s+MCD\s*AS\s*ON", text, re.S)
    out["address"] = address_with_breaks(pdf, V.clean_text(m.group(1))) if m else ""   # a PDF without an address is still read
    # CIRCLE 404-North -> "North" (number left off, like section); a PDF without it is still read
    m = re.search(r"\bCIRCLE\s+(\d{2,4})\s*-\s*(.+?)\s*SANCTIONED", text, re.I)
    out["circle"] = V.clean_text(m.group(2)) if m else ""
    m = re.search(r"\bSECTION\s+(\d{2,4})\s*-\s*(.+?)\s+TEMPORARILY", text, re.I)
    if m:
        out["section_code"], out["section"] = m.group(1), V.clean_text(m.group(2))
    else:
        missing.append("section")
    m = re.search(r"\bPHASE\s+([13])\b", text)
    if m:
        out["phase"] = "Single" if m.group(1) == "1" else "Three"
        out["supply_voltage"] = f"{out['phase']} Phase"
    else:
        missing.append("phase")
    m = re.search(r"TARIFF\s*CODE\s+([A-Z0-9]+)\s*/", text, re.I)
    out["tariff_category"] = m.group(1).upper() if m else missing.append("tariff code")
    m = re.search(r"SANCTIONED\s*LOAD\s+(\d+(?:\.\d+)?)\s*KW", text, re.I)
    out["connected_load_w"] = V.fmt_number(round(float(m.group(1)) * 1000)) if m else missing.append("sanctioned load")
    if missing:
        raise V.Unclear("could not find " + ", ".join(missing))
    return out
