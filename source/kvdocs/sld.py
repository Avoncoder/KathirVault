"""SLD (single line diagram) PDFs, chosen from the customer's values.

The choice is read from the file names in the SLD folder:

    <plant kW> [(exact kW)] <N> [TOPCON|BIFACIAL] PANELS <inverter kW> [(2+2+1)] [MICRO] INVERTER <1|3> PHASE.pdf

e.g. "4 KW(4.28) 8 PANELS 4 KW INVERTER - 1 PHASE.pdf". The customer must match
plant kW, number of panels, phase and inverter kW. A name with (2+2+1) is for
that many inverters of those kW; a name without it is for one inverter. When a
name has an exact kW in brackets it is the panels x watts of the customer; if no
file has the customer's exact kW, the plain file (no brackets) is used. Every
file that fits is given (identical copies only once). Names that do not follow
the pattern are not used and are listed. Nothing is guessed.
"""
import hashlib
import re
from pathlib import Path

from . import values as V

NAME = re.compile(r"""^\s*(?P<plant>\d+(?:\.\d+)?)\s*kw\s*
    (?:\((?P<exact>\d+(?:\.\d+)?)\)\s*)?
    (?P<panels>\d+)\s+(?:[a-z]+\s+)?panels\s+
    (?P<inv>\d+(?:\.\d+)?)\s*kw\s*
    (?:\((?P<combo>\d+(?:\.\d+)?(?:\+\d+(?:\.\d+)?)*)\)\s*)?
    (?:micro\s+)?inverter\b.*?\b(?P<phase>[13])\s*phase""", re.I | re.X)

NAME_HELP = ("<plant kW> [(exact kW)] <panels> PANELS <inverter kW> [(2+2+1)] INVERTER <1 or 3> PHASE.pdf, "
             "e.g. 4 KW(4.28) 8 PANELS 4 KW INVERTER - 1 PHASE.pdf")


def scan(folder) -> tuple:
    """-> ([entry], [file names that do not follow the pattern])."""
    entries, ignored = [], []
    if not folder or not Path(folder).is_dir():
        return entries, ignored
    for p in sorted(Path(folder).glob("*.pdf"), key=lambda p: p.name.lower()):
        m = NAME.match(p.stem)
        if not m:
            ignored.append(p.name)
            continue
        g = m.groupdict()
        entries.append({
            "file": p, "plant": float(g["plant"]), "panels": int(g["panels"]), "inv": float(g["inv"]),
            "exact": float(g["exact"]) if g["exact"] else None,
            "combo": sorted((float(x) for x in g["combo"].split("+")), reverse=True) if g["combo"] else None,
            "phase": int(g["phase"])})
    return entries, ignored


def phase_of(text):
    """'Single', 'Single Phase', '1' -> 1; 'Three', '3 Phase' -> 3; anything else (or both) -> None."""
    t = str(text or "").lower()
    three = bool(re.search(r"three|\b3\b|\b3\s*ph", t))
    single = bool(re.search(r"single|\b1\b|\b1\s*ph", t))
    return (3 if three else 1) if three != single else None


def inverter_of(ctx) -> tuple:
    """-> (total kW, kW of each inverter largest first or None for a single inverter, problem)."""
    invs = ctx.get("inverters") or []
    if not invs:
        return None, None, "no inverter serials"
    kws = [float(i["kw"]) if i["kw"] else None for i in invs]     # kept as text in the context
    if all(kws):
        return sum(kws), (sorted(kws, reverse=True) if len(kws) > 1 else None), ""
    if len(invs) == 1:       # one inverter, kW not written next to the serial: the CRM figure
        try:
            kw = V.number(ctx.get("inverter_capacity"))
        except V.Unclear:
            kw = None
        if kw:
            return kw, None, ""
        return None, None, "inverter kW is not known (write it next to the serial, e.g. SN1 - 5kw)"
    return None, None, "kW of each inverter is needed to choose the SLD (e.g. SN1 - 2kw, SN2 - 3kw)"


def _kw(x) -> str:
    return V.fmt_number(round(x, 3))


def choose(folder, ctx) -> tuple:
    """-> ([PDF paths], problem text). Exactly one of the two is empty."""
    try:
        plant, panels = float(ctx.get("capacity_kw")), int(float(ctx.get("module_count")))
    except (TypeError, ValueError):
        return [], "plant capacity and number of panels must be numbers"
    phase = phase_of(ctx.get("phase"))
    if phase is None:
        return [], f"phase is '{ctx.get('phase', '')}', expected single (1) or three (3)"
    total, combo, why = inverter_of(ctx)
    if why:
        return [], why
    try:
        dc = float(ctx.get("dc_capacity_kw"))
    except (TypeError, ValueError):
        dc = None
    want = (f"{_kw(plant)} kW, {panels} panels, {_kw(total)} kW inverter"
            + (f" ({'+'.join(_kw(k) for k in combo)})" if combo else "") + f", {phase} phase")
    entries, _ = scan(folder)
    fit = [e for e in entries if abs(e["plant"] - plant) < 1e-9 and e["panels"] == panels
           and e["phase"] == phase and abs(e["inv"] - total) < 1e-9 and e["combo"] == combo]
    exact = [e for e in fit if e["exact"] is not None and dc is not None and abs(e["exact"] - dc) < 1e-6]
    use = exact or [e for e in fit if e["exact"] is None]
    if not use:
        others = sorted({e["exact"] for e in fit if e["exact"] is not None})
        hint = (f" (files exist only for exact {', '.join(_kw(x) for x in others)} kW, this customer is "
                f"{_kw(dc) if dc is not None else '?'} kW)") if others else ""
        return [], f"no SLD file for {want}{hint}"
    seen, files = set(), []
    for e in use:                          # identical copies are given once
        digest = hashlib.sha256(e["file"].read_bytes()).hexdigest()
        if digest not in seen:
            seen.add(digest)
            files.append(e["file"])
    return files, ""
