"""Checks before anything is created. They stop missing or obviously wrong data;
they do not try to be clever. Every problem is a sentence staff can act on."""
import datetime as dt
import re
from collections import Counter

from . import values as V
from .config import EB_FIELDS, condition_holds


# Documents that require EB-derived fields (section, circle, tariff, phase, etc.) are stopped when the
# customer's old (pre-installation) EB PDF is missing; other documents are still made.
NO_EB_PDF = "no EB PDF found for this consumer number"

DEFAULT_WARRANTY_YEARS = {"SOFAR": "8 years", "TSUN": "12 years", "default": "10 years"}


def inverter_warranty_statement(make, *tables) -> str:
    """Manufacturer's inverter warranty for the Warranty Card, from config/app.json "inverter_warranty_years"
    ({"SOFAR": "8 years", "TSUN": "12 years", "default": "10 years"}). A key is matched inside the inverter
    make, case ignored. Two makes with different years read "8 years for SOFAR and 12 years for TSUN"."""
    table = next((t for t in tables if isinstance(t, dict) and t), DEFAULT_WARRANTY_YEARS)

    def years(v):
        v = str(v).strip()
        return f"{v} years" if v.isdigit() else v

    make = V.clean_text(make).lower()
    hits = [(k, years(v)) for k, v in table.items()
            if not k.startswith("_") and k.lower() != "default" and k.lower() in make]
    if not hits:
        return years(table.get("default", "10 years"))
    if len({v for _, v in hits}) == 1:
        return hits[0][1]
    return " and ".join(f"{v} for {k}" for k, v in hits)


def _watts_value(raw, ctx, unclear, f):
    """state.json several_watts (Tamil Nadu): '610/615/620' is kept as typed; module_watts_list holds the numbers."""
    try:
        lst = V.watts_list(raw)
    except V.Unclear as e:
        ctx[f.id], ctx[f.id + "_list"] = "", []
        unclear.append(f"{f.label} is unclear: {e}")
        return
    ctx[f.id + "_list"] = lst
    ctx[f.id] = V.fmt_number(lst[0]) if len(lst) == 1 else V.clean_text(raw)


def watts_of(ctx) -> list:
    """Every watts-per-panel value of the customer (one, or several when several_watts is on)."""
    lst = ctx.get("module_watts_list")
    if lst:
        return list(lst)
    try:
        w = V.number(ctx.get("module_watts"))
    except V.Unclear:
        return []
    return [w] if w else []


def build_context(row: dict, cfg, state=None) -> tuple:
    """Working-sheet row -> (template values, [unclear values])."""
    ctx, unclear = {}, []
    for f in cfg.fields:
        raw = row.get(f.id, "") or ""
        if f.type == "serials":
            lst = V.split_serial_text(raw)
            ctx[f.id] = ", ".join(lst)
            ctx[f.id + "_list"] = lst
            ctx[f.id + "_count"] = len(lst)
            continue
        if f.type == "inverters":
            try:
                inv = V.inverters(raw)
            except V.Unclear as e:
                inv = []
                unclear.append(f"{f.label}: {e}")
            if len(inv) == 1 and not inv[0][1]:    # one inverter, no kW after the serial: its kW is the capacity
                try:
                    kw = V.number(row.get("inverter_capacity"))
                except V.Unclear:
                    kw = None
                if kw:
                    inv = [(inv[0][0], kw)]
            lst = [s for s, _ in inv]
            ctx[f.id], ctx[f.id + "_list"], ctx[f.id + "_count"] = ", ".join(lst), lst, len(lst)
            ctx["inverters"] = [{"serial": s, "kw": V.fmt_number(kw) if kw else ""} for s, kw in inv]
            kws = [kw for _, kw in inv]
            ctx["inverter_total_kw"] = V.fmt_number(round(sum(kws), 3)) if kws and all(kws) else ""
            listed = ", ".join(f"{d['serial']} - {d['kw']}kw" if d["kw"] else d["serial"] for d in ctx["inverters"])
            make = V.clean_text(row.get("inverter_make", ""))
            ctx["inverter_make_serials"] = f"{make} / {listed}" if make and listed else ""
            # WCR, as typed by staff: "2 Kw TSUN MICRO-1 nos,\n1 Kw TSUN MICRO-1 nos" (largest first)
            # and "SN1 - 2 Kw,\nSN2 - 1 Kw". Without kW per serial: make and CRM capacity as before.
            if kws and all(kws):
                counts = Counter(kws)
                ctx["inverter_make_capacity"] = ",\n".join(
                    f"{V.fmt_number(kw)} Kw {make}-{n} nos" for kw, n in sorted(counts.items(), reverse=True))
                ctx["warranty_card_inverter_make_capacity"] = ", ".join(
                    f"{V.fmt_number(kw)} Kw {make}-{n} nos" for kw, n in sorted(counts.items(), reverse=True))
                if len(inv) == 1:       # one inverter (WCR, Warranty Card): "5 Kw POLY" without "-1 nos"
                    ctx["inverter_make_capacity"] = ctx["warranty_card_inverter_make_capacity"] = (
                        f"{V.fmt_number(kws[0])} Kw {make}".strip())
            else:
                ctx["inverter_make_capacity"] = " ".join(
                    x for x in (make, V.clean_text(row.get("inverter_capacity", ""))) if x)
                ctx["warranty_card_inverter_make_capacity"] = ctx["inverter_make_capacity"]
            ctx["inverter_serial_kw"] = ", ".join(
                s if len(inv) == 1 else (f"{s} - {V.fmt_number(kw)} Kw" if kw else s) for s, kw in inv)
            continue
        if f.id == "module_watts" and getattr(state, "several_watts", False):
            _watts_value(raw, ctx, unclear, f)
            continue
        try:
            if f.type == "number":
                ctx[f.id] = V.fmt_number(V.number(raw))
            elif f.type == "date":
                ctx[f.id] = V.fmt_date(V.date(raw))
            elif f.type == "latitude":
                ctx[f.id] = V.fmt_latitude(V.latitude(raw))
            else:
                ctx[f.id] = V.clean_text(raw)
        except V.Unclear:
            ctx[f.id] = ""
            unclear.append(f"{f.label} is unclear: {raw!r}")
    for k in EB_FIELDS:
        ctx[k] = V.clean_text(row.get(k, ""))
    ctx["today"] = dt.date.today().strftime("%d-%m-%Y")
    ctx["today_long"] = long_date(dt.date.today())          # "24th Nov 2026" (Tamil Nadu documents)
    # Inverter manufacturer's warranty period for the Warranty Card.
    ctx["inverter_warranty_statement"] = inverter_warranty_statement(row.get("inverter_make", ""), (getattr(cfg, "app", None) or {}).get("inverter_warranty_years"))
    # Warranty Card: avoid repeating the panel make when module type already starts with it.
    module_make = V.clean_text(ctx.get("module_make", ""))
    module_type = V.clean_text(ctx.get("module_type", ""))
    if module_make and module_type and module_type.lower().startswith(module_make.lower()):
        ctx["module_make_type"] = module_type
    else:
        ctx["module_make_type"] = " ".join(x for x in (module_make, module_type) if x)
    if (row.get("district") or "").strip() or (row.get("pincode") or "").strip():   # states with district / PIN columns
        ctx["address"], note = clean_address(ctx.get("address", ""), ctx.get("district") or V.clean_text(row.get("district", "")),
                                            ctx.get("pincode") or V.clean_text(row.get("pincode", "")))
        if note:
            ctx["_address_note"] = note
    ctx["address_lines"] = address_lines(ctx.get("address", ""))
    serials = ctx.get("module_serials_list") or []          # Annexure: the panel serial box, three per row
    ctx["module_serial_rows"] = [(serials[i:i + 3] + ["", "", ""])[:3] for i in range(0, len(serials), 3)]
    for k in ("spec_input_dc_voltage", "spec_normal_dc_voltage", "spec_nominal_dc_voltage",
              "spec_mppt_voltage_range", "spec_operating_voltage_range", "spec_max_input_current"):
        ctx.setdefault(k, "")                 # filled for the Annexure in evaluate() from the inverter values table
    return ctx, unclear


def clean_address(address: str, district: str, pincode: str) -> tuple:
    """Takes a trailing PIN, "Tamil Nadu" / "India" and district off the address when they are exactly the sheet's
    district and PIN columns (case, commas, dashes and spaces inside the PIN ignored): the documents print the
    district and PIN after the address. Anything else stays as typed. -> (address, note for staff or "")."""
    a = (address or "").strip()
    pin = re.sub(r"\D", "", pincode or "")
    dist = (district or "").strip()
    tail = [r"india", r"tamil\s*nadu", r"t\.?\s*n\.?"]
    if pin:
        tail.insert(0, r"\s*".join(pin) if len(pin) > 1 else re.escape(pin))
    if dist:
        tail.append(re.escape(dist))
    pattern = re.compile(r"(?:^|[\s,.\-:])(?:" + "|".join(tail) + r")[\s,.\-:]*$", re.I)
    while True:
        a = re.sub(r"[\s,.\-:]+$", "", a)
        m = pattern.search(a)
        if not m or m.start() == 0:          # never take the whole address away
            break
        a = a[:m.start()]
    a = re.sub(r"[\s,.\-:]+$", "", a)
    note = ""
    if pin and pin in re.sub(r"\D", "", a):
        note = f"the Address column still has the PIN {pincode} inside it, so it prints twice: check the Address"
    return a, note


def long_date(d) -> str:
    """date -> '1st Nov 2026', '2nd ...', '3rd ...', '24th Nov 2026' (11th, 12th, 13th)."""
    n = d.day
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[d.month - 1]   # not the Windows language
    return f"{n}{suffix} {month} {d.year}"


def address_lines(address: str) -> str:
    """Address as staff write it above '1st Party': the part with the PIN code on its own line.
    'SAMPLE HOUSE, SAMPLE VILLAGE, , KOTTAYAM - 686019,' -> 'SAMPLE HOUSE, SAMPLE VILLAGE, ,\\nKOTTAYAM - 686019,'"""
    parts = address.split(", ")
    for i in range(len(parts) - 1, 0, -1):
        if re.search(r"\b\d{6}\b", parts[i]):
            return ", ".join(parts[:i]) + ",\n" + ", ".join(parts[i:])
    return address


def _label(cfg, fid):
    f = cfg.field_by_id.get(fid)
    if fid == "inverter_total_kw":
        return "kW of each inverter (e.g. SN123 - 2kw)"
    return f.label if f else fid


def _is_empty(ctx, fid):
    v = ctx.get(fid)
    return v is None or v == "" or v == []


def missing(ctx, fids, cfg) -> list:
    cs = ("circle", "section")
    eb = [f for f in fids if f in cs and _is_empty(ctx, f)]
    from_pdf = [_label(cfg, f) for f in fids if f in cfg.eb_field_ids and f not in cs and _is_empty(ctx, f)]
    other = [_label(cfg, f) for f in fids if f not in cfg.eb_field_ids and f not in cs and _is_empty(ctx, f)]
    out = []
    if eb:
        out.append("circle/section missing")
    if from_pdf:
        out.append("missing from EB PDF: " + ", ".join(from_pdf))
    if other:
        out.append("missing: " + ", ".join(other))
    return out


def serial_list(raw, fid) -> list:
    if fid == "inverter_serial":
        try:
            return [s for s, _ in V.inverters(raw)]
        except V.Unclear:
            return []
    return V.split_serial_text(raw)


class SerialIndex:
    """Which customers of one state use each serial (for duplicates across customers)."""

    def __init__(self, rows: dict, state):
        self.owners = {}
        for rule in state.serial_rules:
            if not rule.get("unique_across_customers"):
                continue
            fid = rule["field"]
            for cno, row in rows.items():
                for s in set(serial_list(row.get(fid, ""), fid)):
                    self.owners.setdefault((fid, s), set()).add(cno)

    def others(self, fid, serial, cno):
        return sorted(self.owners.get((fid, serial), set()) - {cno})


def customer_problems(row: dict, ctx: dict, unclear: list, state, cfg, index: SerialIndex) -> list:
    cno = ctx.get("consumer_no", "")
    tab_row = bool(row.get("_tab"))       # second tab (Warranty Card): only consumer number and name are always needed
    probs = list(missing(ctx, [f for f in state.always_required if not tab_row or f in ("consumer_no", "customer_name")], cfg))
    if row.get("_sheet_problem"):
        probs.append(row["_sheet_problem"])
    eb_status = row.get("eb_status", "")
    if eb_status == "no EB PDF":
        pass                       # handled per document in evaluate() (the Warranty Card does not need it)
    elif eb_status == "EB PDFs disagree":
        probs.append("two EB PDFs with different values: " + row.get("eb_note", ""))
    elif eb_status == "name differs":
        probs.append(f"name on EB PDF is '{row.get('eb_name')}': check and confirm (double-click)")
    probs += unclear
    if state.consumer_no_pattern and cno and not re.fullmatch(state.consumer_no_pattern, cno):
        probs.append(f"consumer number {cno} does not look like a {state.label} consumer number")

    for rule in state.serial_rules:
        fid, lst = rule["field"], ctx.get(rule["field"] + "_list", [])
        dups = sorted({s for s in lst if lst.count(s) > 1})
        if dups:
            probs.append(f"{_label(cfg, fid)}: repeated serial(s) {', '.join(dups)}")
        if rule.get("pattern"):
            bad = [s for s in lst if not re.fullmatch(rule["pattern"], s)]
            if bad:
                probs.append(f"{_label(cfg, fid)}: serial(s) not in the expected pattern: {', '.join(bad)}")
        if rule.get("unique_across_customers"):
            for s in dict.fromkeys(lst):
                other = index.others(fid, s, cno)
                if other:
                    probs.append(f"{_label(cfg, fid)}: serial {s} is also used by consumer {', '.join(other)}")

    cc = state.capacity_check
    if cc:
        count = ctx.get(cc["count_field"] + "_count", 0)
        watts, cap = ctx.get(cc["watts_field"]), ctx.get(cc["capacity_field"])
        several = len(ctx.get(cc["watts_field"] + "_list") or []) > 1     # 610/615/620 (several_watts): no check
        if count and watts and cap and not several:
            # The CRM holds the plant size sold; panel watts vary with stock, so panels x watts
            # only has to be within a wide range of it. This catches a wrong kW or watts, not stock changes.
            dc, cap = count * float(watts) / 1000, float(cap)
            low = cap * (1 - cc.get("below_pct", 20) / 100)
            high = cap * (1 + cc.get("above_pct", 30) / 100)
            if not (low - 1e-9 <= dc <= high + 1e-9):
                probs.append(f"capacity mismatch: {count} panels x {watts} Wp = {V.fmt_number(round(dc, 3))} kW, "
                             f"but CRM capacity is {V.fmt_number(cap)} kW (allowed {V.fmt_number(round(low, 3))} "
                             f"to {V.fmt_number(round(high, 3))} kW)")

    # Phase and Supply voltage are the same thing (both from the EB bill); typed by hand they must agree.
    from .sld import phase_of
    ph, sv = ctx.get("phase"), ctx.get("supply_voltage")
    if ph and sv and phase_of(ph) and phase_of(sv) and phase_of(ph) != phase_of(sv):
        probs.append(f"Phase is '{ph}' but Supply voltage is '{sv}': they must be the same")

    n_typed, n_serials = ctx.get("module_count"), ctx.get("module_serials_count", 0)
    if n_typed and n_serials and float(n_typed) != n_serials:
        probs.append(f"Number of panels is {n_typed} but {n_serials} panel serials are given")

    total = ctx.get("inverter_total_kw")
    try:
        crm_inv = V.number(row.get("inverter_capacity"))
    except V.Unclear:
        crm_inv = None
    if total and crm_inv and abs(crm_inv - float(total)) > 1e-6:
        probs.append(f"inverter capacity: serials add up to {total} kW, but CRM says {V.fmt_number(crm_inv)} kW")

    if state.latitude_range:
        lo, hi = state.latitude_range
        for f in cfg.fields:
            if f.type == "latitude" and ctx.get(f.id) and not lo <= float(ctx[f.id]) <= hi:
                probs.append(f"{f.label} {ctx[f.id]} is not in {state.label}")
    return probs


def dc_capacity(ctx, state) -> str:
    """Panels x watts in kW: the figure printed on the WCR."""
    cc = state.capacity_check
    if not cc:
        return ""
    count, watts = ctx.get(cc["count_field"] + "_count", 0), ctx.get(cc["watts_field"])
    if len(ctx.get(cc["watts_field"] + "_list") or []) > 1:     # several watts: panels x watts is not known
        return ""
    return V.fmt_number(round(count * float(watts) / 1000, 3)) if count and watts else ""


def online_gps_fields(state, cfg) -> set:
    """Latitude fields that are looked up online at Start when empty."""
    return {f.id for f in cfg.fields if f.type == "latitude"} if state.gps_online else set()


def eb_required_fields(state, cfg) -> set:
    fields = set(cfg.eb_field_ids) | {"section", "tariff_category", "phase", "supply_voltage", "connected_load_w"}
    if getattr(state, "master", "") == "document" and "circle" in getattr(state, "master_fields", []):
        fields.add("circle")
    return fields


def needs_eb_pdf(doc, state, cfg) -> bool:
    """True when a document requires at least one EB-derived field."""
    if doc is None or doc.kind == "eb_pdf":
        return False
    eb_fields = eb_required_fields(state, cfg)
    return any(f in eb_fields for f in doc.required)


def evaluate(row, state, cfg, index, docs) -> dict:
    """Everything the table and the generator need to know about one customer.
    docs[id] is None when the document does not apply to this customer."""
    ctx, unclear = build_context(row, cfg, state)
    ctx["dc_capacity_kw"] = dc_capacity(ctx, state)
    partial = []          # made, but shown as "OK except" (e.g. a watt value with no datasheet)
    if getattr(state, "inverter_warranty_years", None):      # set in Settings > Rules (state.json)
        ctx["inverter_warranty_statement"] = inverter_warranty_statement(row.get("inverter_make", ""),
                                                                         state.inverter_warranty_years)
    base = customer_problems(row, ctx, unclear, state, cfg, index)
    no_eb = row.get("eb_status", "") == "no EB PDF"
    if no_eb and not docs:
        base.append(NO_EB_PDF)
    online = online_gps_fields(state, cfg)    # filled at Start, so not "missing" yet
    per_doc = {}
    warnings = [ctx.pop("_address_note")] if ctx.get("_address_note") else []   # shown, but nothing is stopped
    tab_doc = (getattr(state, "second_tab", None) or {}).get("doc", "")
    for d in docs:
        if row.get("_tab") and d.id != tab_doc:
            per_doc[d.id] = None              # a second-tab customer only gets the tab's document
        elif d.error:
            per_doc[d.id] = [d.error if d.kind == "fixed" else f"not set up correctly: {d.error}"]
        elif d.kind == "invoice" and not any(w in ctx.get("payment_mode", "").lower() for w in ("cash", "loan")):
            # Never guess whether it is a loan: the payment mode must say Cash or Loan.
            pm = ctx.get("payment_mode", "")
            per_doc[d.id] = [f"payment mode is '{pm}', expected Cash or Loan" if pm else "missing: Payment mode"]
        elif not all(condition_holds(c, ctx) for c in d.applies_when):
            per_doc[d.id] = None
        else:
            per_doc[d.id] = missing(ctx, [f for f in d.required
                                          if f not in state.always_required and f not in online], cfg)
            if d.kind == "invoice":
                from . import invoice
                per_doc[d.id] += invoice.problems(state, cfg, ctx)
            if d.kind == "geotag":
                from . import geotag
                problem = geotag.find(state.geotag_dir, ctx.get("consumer_no", ""))[1]
                if problem:
                    per_doc[d.id].append(problem)
            if d.kind == "sld" and not per_doc[d.id]:
                from . import sld
                problem = sld.choose(d.folder, ctx)[1]
                if problem:
                    per_doc[d.id].append(problem)
            if d.values_table is not None and not per_doc[d.id]:      # Annexure: values per inverter model
                from . import inverter_specs
                vals, problem = inverter_specs.choose(d.values_table, ctx.get("inverter_make", ""),
                                                      inverter_specs.inverter_kws(ctx, row))
                ctx.update(vals)
                if problem:                   # still made; the electrical values are left blank
                    warnings.append(f"{d.name}: electrical values left blank ({problem})")
            if d.kind == "library" and not per_doc[d.id]:
                from . import library
                problem = library.choose(d.folder, ctx, d.name, parts=d.parts)[1]
                if problem:
                    per_doc[d.id].append(problem)
                else:
                    gaps = library.watts_without_file(d.folder, ctx, d.name, parts=d.parts)
                    if gaps:
                        partial.append(f"{d.name}: {gaps} (the other files are given)")
            if d.for_each == "inverters":
                for it in ctx.get("inverters", []):
                    if not it["kw"]:
                        per_doc[d.id].append(f"inverter {it['serial']}: kW not given (write e.g. {it['serial']} - 2kw)")
                    elif it["kw"] not in d.item_templates:
                        per_doc[d.id].append(f"no template for a {it['kw']} kW inverter ({it['serial']})")
    if no_eb and getattr(state, "require_eb_pdf", True):  # stops only documents that require EB-derived fields
        for d in docs:
            if per_doc.get(d.id) is not None and needs_eb_pdf(d, state, cfg):
                per_doc[d.id] = [NO_EB_PDF] + list(per_doc[d.id])
    for fid in getattr(state, "indian_amounts", None) or []:     # state.json: printed as 2,10,000 (after all checks)
        raw = str(ctx.get(fid) or "").strip()
        if not raw:
            continue
        txt = indian_amount(raw)
        if txt is None:
            warnings.append(f"{fid}: '{raw}' is not a number; printed as typed")
        else:
            ctx[fid] = txt
    warnings += partial
    return {"ctx": ctx, "base": base, "docs": per_doc, "warnings": warnings, "partial": partial}


def indian_amount(raw: str):
    """'210000', '2,10,000', '210000.00', 'Rs. 210000' -> '2,10,000' (Indian grouping, whole rupees).
    None when it is not a number."""
    s = re.sub(r"(?i)^\s*(rs\.?|inr|₹)\s*", "", str(raw)).replace(",", "").replace(" ", "")
    if not re.fullmatch(r"\d+(\.\d+)?", s):
        return None
    n = str(int(round(float(s))))
    if len(n) <= 3:
        return n
    head, tail = n[:-3], n[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head] + pairs + [tail])


PARTLY = "OK except: "     # status of a customer whose data is fine but some documents cannot be made


def status_text(ev: dict, docs) -> str:
    """'OK'; 'OK except: <document>: <why> | ...' (only those are skipped);
    or the customer problems, which stop everything for that customer."""
    doc_parts = [f"{d.name}: " + "; ".join(ev["docs"][d.id]) for d in docs if ev["docs"].get(d.id)]
    ticked = {d.name for d in docs}
    doc_parts += [p for p in ev.get("partial", []) if p.split(":")[0] in ticked]   # made, but staff must look
    if ev["base"]:
        return " | ".join(list(ev["base"]) + doc_parts)
    return PARTLY + " | ".join(doc_parts) if doc_parts else "OK"
