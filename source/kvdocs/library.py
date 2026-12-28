"""Datasheet and BIS libraries: the panel and inverter files that fit the customer,
chosen by file name. Parts of the name are separated by "_":

    PANEL_<make>_<panel type>_<Wp or Wp range>[_anything].pdf     PANEL_Adani_TOPCON BIFACIAL_590-640Wp.pdf
    INVERTER_<make>_<kW or kW range>[_anything].pdf                INVERTER_TSUN_1-2kW.pdf

Panel: make and type must match the sheet (several types in one file: Bifacial+TOPCON Bifacial), watts inside the range. Inverter: make
must match, each inverter's kW inside the range (one file per size the customer has).
Make matches when the file's make is part of the sheet's ("TSUN" fits "TSUN MICRO");
type must be the same (spaces, dashes and case ignored). If no file fits, that document
is not made. If more than one fits (ranges that overlap), all of them are given; each
output name carries the file's size range, e.g. 1146...-Panel 590-620Wp Datasheet.pdf.
Names that do not follow the pattern are not used and are listed.
"""
import re
from pathlib import Path

from . import values as V

RANGE = re.compile(r"^(\d+(?:\.\d+)?)\s*(?:-\s*(\d+(?:\.\d+)?)\s*)?(wp|kw)$", re.I)
NAME_HELP = ("PANEL_<make>_<panel type>_<Wp range>.pdf (e.g. PANEL_Adani_TOPCON BIFACIAL_590-640Wp.pdf) or "
             "INVERTER_<make>_<kW range>.pdf (e.g. INVERTER_TSUN_1-2kW.pdf)")


def squash(s) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def _range(text, unit):
    m = RANGE.match(text.strip())
    if not m or m.group(3).lower() != unit:
        return None
    lo = float(m.group(1))
    hi = float(m.group(2)) if m.group(2) else lo
    return (min(lo, hi), max(lo, hi))


def scan(folder) -> tuple:
    """-> ([entry], [file names that do not follow the pattern])."""
    entries, ignored = [], []
    if not folder or not Path(folder).is_dir():
        return entries, ignored
    for p in sorted(Path(folder).glob("*.pdf"), key=lambda p: p.name.lower()):
        parts = [x.strip() for x in p.stem.split("_")]
        kind = parts[0].upper()
        e = None
        if kind == "PANEL" and len(parts) >= 4 and parts[1] and parts[2]:
            r = _range(parts[3], "wp")
            if r:
                types = [t.strip() for t in parts[2].split("+") if t.strip()]    # "Bifacial+TOPCON Bifacial"
                if types:
                    e = {"kind": "panel", "make": parts[1], "type": parts[2], "types": types, "range": r}
        elif kind == "INVERTER" and len(parts) >= 3 and parts[1]:
            r = _range(parts[2], "kw")
            if r:
                e = {"kind": "inverter", "make": parts[1], "range": r}
        if e:
            e["file"] = p
            entries.append(e)
        else:
            ignored.append(p.name)
    return entries, ignored


MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_DATE = r"(\d{1,2})\s*-\s*([A-Za-z]{3}|\d{1,2})\s*-\s*(\d{4})"


_VALID_UNTIL = [                       # each pattern: the LAST date in the match is the end of validity
    r"valid\s*up\s*to\s*" + _DATE,                                              # BIS: valid upto 24-02-2027
    r"renewed\s*from\s*" + _DATE + r"\s*to\s*" + _DATE,                         # BIS: renewed from .. to ..
    r"valid\s*with\s*effect\s*from\s*" + _DATE + r"\s*to\s*" + _DATE,           # BEE: valid with effect from .. to ..
    r"label\s*period\s*" + _DATE + r"\s*(?:-|to)\s*" + _DATE,                   # BEE: Label period 01-01-2026 - 31-12-2027
]


def validity_date(pdf):
    """Last date the certificate is valid, from the PDF text (pypdf, no OCR): the latest end date of
    'valid upto 24-02-2027', 'renewed from 25-02-2025 to 24-02-2027' (BIS),
    'valid with effect from 01-01-2026 to 31-12-2027' and 'Label period 01-01-2026 - 31-12-2027' (BEE).
    None if not found."""
    import datetime as dt
    from pypdf import PdfReader
    text = re.sub(r"\s+", " ", " ".join((p.extract_text() or "") for p in PdfReader(str(pdf)).pages))
    found = []
    for m in re.finditer("|".join(f"(?:{p})" for p in _VALID_UNTIL), text, re.I):
        g = [x for x in m.groups() if x is not None]
        d, mo, y = g[-3], g[-2], g[-1]
        mo = MONTHS.get(mo.lower()) if mo.isalpha() else int(mo)
        try:
            found.append(dt.date(int(y), mo, int(d)))
        except (TypeError, ValueError):
            pass
    return max(found) if found else None


def validity_notes(folder, today=None) -> list:
    """Orange notes for the BIS files the tool can use: expired, expiring within 30 days,
    or no readable validity date. The files are still given (staff decided)."""
    import datetime as dt
    today = today or dt.date.today()
    notes = []
    for e in scan(folder)[0]:
        name = e["file"].name
        try:
            d = validity_date(e["file"])
        except Exception as ex:
            notes.append(f"{name}: cannot read the PDF ({ex})")
            continue
        if d is None:
            notes.append(f"{name}: validity date not readable, check it by hand")
        elif d < today:
            notes.append(f"{name}: EXPIRED on {d:%d-%m-%Y}, replace it")
        elif (d - today).days <= 30:
            notes.append(f"{name}: expires on {d:%d-%m-%Y}, get the renewed one")
    return notes


def _label(r, unit) -> str:
    """Size range of a file, for the output name: '590-620Wp', '625Wp', '2-4kW'."""
    lo, hi = V.fmt_number(r[0]), V.fmt_number(r[1])
    return f"{lo}{unit}" if lo == hi else f"{lo}-{hi}{unit}"


def _in(r, x):
    return r[0] - 1e-9 <= x <= r[1] + 1e-9


def pattern_for(doc, make) -> str:
    """The output name for a file of this make: catalog.json "output_name_by_make" if it lists the make
    (spaces, dashes and case ignored: "T Sun" = "TSUN"), else the document's normal output_name."""
    for key, pattern in (getattr(doc, "name_by_make", None) or {}).items():
        if squash(key) and squash(key) == squash(make):
            return pattern
    return doc.output_name


PARTS = ("panel", "inverter")


def choose(folder, ctx, what="file", with_make=False, parts=PARTS) -> tuple:
    """-> ([(PDF path, 'Panel 590-620Wp' | 'Inverter 1-4kW')], problem text). One of the two is empty.
    with_make=True: (PDF path, part, the file's make) instead.
    parts: which files the document needs (catalog.json "parts"): panel and inverter (datasheet, BIS),
    or only "inverter" (e.g. BEE certificate), or only "panel"."""
    entries, _ = scan(folder)
    pmake, ptype, imake = ctx.get("module_make", ""), ctx.get("module_type", ""), ctx.get("inverter_make", "")
    probs, out = [], []
    if "panel" in parts:
        wl = _watts(ctx)
        if not wl:
            return [], "watts per panel is not a number"
        if len(wl) == 1:
            _choose_panel(entries, pmake, ptype, wl[0], what, probs, out)
        else:                  # 610/615/620 (several_watts): files for the watts that have one; none at all = problem
            found, gaps = [], []
            for w in wl:
                p = []
                _choose_panel(entries, pmake, ptype, w, what, p, found)
                gaps += p
            if not found:
                probs += gaps
            for item in found:
                if item[0] not in [x[0] for x in out]:
                    out.append(item)
    if "inverter" in parts:
        _choose_inverter(entries, ctx, imake, what, probs, out)
    if not with_make:
        out = [(f, part) for f, part, _ in out]
    return ([], "; ".join(probs)) if probs else (out, "")


def _watts(ctx) -> list:
    """The customer's watts per panel: several when the sheet says 610/615/620 (several_watts), else one."""
    if ctx.get("module_watts_list"):
        return [float(w) for w in ctx["module_watts_list"]]
    try:
        return [float(ctx.get("module_watts"))]
    except (TypeError, ValueError):
        return []


def watts_without_file(folder, ctx, what="file", parts=PARTS) -> str:
    """Several watts: the ones no panel file fits ('no Datasheets for panel Adani Topcon 630 Wp'), else ''."""
    wl = _watts(ctx)
    if "panel" not in parts or len(wl) < 2:
        return ""
    entries, _ = scan(folder)
    gaps = []
    for w in wl:
        p = []
        _choose_panel(entries, ctx.get("module_make", ""), ctx.get("module_type", ""), w, what, p, [])
        gaps += p
    return "; ".join(gaps) if len(gaps) < len(wl) else ""      # all missing is already a problem


def _choose_panel(entries, pmake, ptype, watts, what, probs, out):
    stype = squash(ptype)
    if squash(pmake) and stype.startswith(squash(pmake)) and len(stype) > len(squash(pmake)):
        stype = stype[len(squash(pmake)):]       # sheet type written "Adani Bifacial": the make is not part of the type
    fit = [e for e in entries if e["kind"] == "panel" and squash(e["make"]) and squash(e["make"]) in squash(pmake)
           and stype in [squash(t) for t in e["types"]] and _in(e["range"], watts)]
    shown_type = ptype
    if squash(pmake) and squash(ptype).startswith(squash(pmake)):      # sheet wrote "Adani Bifacial": say it once
        shown_type = re.sub(r"^\W*" + r"\W*".join(re.escape(c) for c in str(pmake).strip() if c.isalnum()) + r"\W*",
                            "", str(ptype).strip(), flags=re.I) or ptype
    want = f"panel {pmake} {shown_type} {V.fmt_number(watts)} Wp"
    if not fit:
        probs.append(f"no {what} for {want}")
    else:                      # every file that fits is given; its size range is in the output name
        out += [(e["file"], f"Panel {_label(e['range'], 'Wp')}", e["make"]) for e in fit]


def _choose_inverter(entries, ctx, imake, what, probs, out):
    kws = sorted({float(i["kw"]) for i in ctx.get("inverters") or [] if i.get("kw")}, reverse=True)
    if not kws:
        probs.append("kW of each inverter is needed to choose the inverter " + what)
    files = []
    for kw in kws:
        fit = [e for e in entries if e["kind"] == "inverter" and squash(e["make"])
               and squash(e["make"]) in squash(imake) and _in(e["range"], kw)]
        want = f"inverter {imake} {V.fmt_number(kw)} kW"
        if not fit:
            probs.append(f"no {what} for {want}")
        else:
            for e in fit:                          # one file can cover several sizes (1-2kW): given once
                if e["file"] not in [f for f, _, _ in files]:
                    files.append((e["file"], e["range"], e["make"]))
    out += [(f, f"Inverter {_label(r, 'kW')}", mk) for f, r, mk in files]
