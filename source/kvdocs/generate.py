"""Creates the selected documents for the selected customers of one state.

For each customer: run the checks; if anything is missing or wrong, create
nothing and say why. Otherwise fill each template, make the PDF, and only
when every document succeeded move them into <Customer name>_<Consumer no>.
An existing document is never overwritten: a new copy becomes v2, v3, ...
"""
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from docxtpl import DocxTemplate

from .config import sheet_field_ids, open_sheet
from . import checks
from .logs import StateLog, who
from .store import DocRecord, ExceptionList, WorkingSheet
from .values import safe_filename

MAX_PATH = 250   # Windows and Word fail on longer paths
WORD_DIR = "Word"   # Word copies (when keep_docx is on) go to <customer folder>\Word; the PDFs stay in the folder


@dataclass
class CustomerResult:
    consumer_no: str
    customer_name: str = ""
    created: list = field(default_factory=list)      # file paths
    skipped: list = field(default_factory=list)      # "WCR: already created (v1)"
    problems: list = field(default_factory=list)     # why nothing was created (customer data is wrong)
    not_made: list = field(default_factory=list)     # "Testing Solar Inverter: missing: email": only that one
    copied: list = field(default_factory=list)       # fixed PDFs copied into the folder
    warnings: list = field(default_factory=list)     # made, but staff should look (e.g. Annexure values left blank)
    folder: str = ""

    @property
    def ok(self):
        return not self.problems


def customer_folder(state, ctx) -> Path:
    return state.output_dir / safe_filename(f"{ctx['customer_name']}_{ctx['consumer_no']}")


def file_stem(doc, ctx, version: int) -> str:
    stem = safe_filename(doc.output_name.format_map({k: v for k, v in ctx.items()}))
    return stem if version == 1 else f"{stem}_v{version}"


def existing_versions(doc, ctx, record_entries, folder: Path) -> list:
    """Versions already made: from our record, plus PDFs found on disk and Word copies in the Word
    subfolder (so a deleted PDF can never make a new copy overwrite its Word file)."""
    found = {int(e["version"]) for e in record_entries}
    base = file_stem(doc, ctx, 1)
    for d, suffix in ((folder, ".pdf"), (folder / WORD_DIR, ".docx")):
        if not d.exists():
            continue
        for p in d.iterdir():
            if p.suffix.lower() != suffix or not p.stem.startswith(base):
                continue
            rest = p.stem[len(base):]
            if rest == "":
                found.add(1)
            elif rest.startswith("_v") and rest[2:].isdigit():
                found.add(int(rest[2:]))
    return sorted(found)


def render_docx(template: Path, ctx: dict, out: Path):
    tpl = DocxTemplate(str(template))
    # A name the tool does not know would print as a blank line (e.g. a template changed
    # while the tool was open): stop instead.
    unknown = sorted(tpl.get_undeclared_template_variables() - set(ctx))
    if unknown:
        raise RuntimeError(f"{template.name} uses {', '.join(unknown)}, which this tool does not know "
                           "(if the template was just changed, close and reopen the tool)")
    tpl.render(ctx, autoescape=True)
    tpl.save(str(out))


def fill_gps_online(cfg, state, row, docs, sheet, rows, geocoder, log):
    """Looks up a missing latitude when a selected document needs it.
    Saved in the working sheet with a note. Returns a problem text or ''."""
    from . import geo
    from .values import Unclear
    from .store import now_text
    need = [f for f in checks.online_gps_fields(state, cfg)
            if not (row.get(f) or "").strip() and any(f in d.required for d in docs)]
    for f in need:
        try:
            lat, note = geo.find_latitude(row.get("premises_address") or row.get("address"), state, geocoder)
        except Unclear as e:
            return str(e)
        row[f], row["gps_note"], row["last_changed"] = lat, note, now_text()
        from .store import StoreError
        try:
            sheet.save(rows)
        except StoreError as e:            # sheet opened in Excel during Start: stop this customer only
            return f"latitude found but not saved: {e}"
        log.write(f"latitude found online for {who(row['consumer_no'], row.get('customer_name'))}")
    return ""


def run_batch(cfg, state_id, consumer_nos, doc_ids, new_version=False, pdf_maker=None, progress=None,
              geocoder=None, confirm_invoice_serials=None):
    """-> [CustomerResult]. progress(i, total, result) is called after each customer."""
    state = cfg.states[state_id]
    from . import eb
    from .store import ensure_writable
    sheet = open_sheet(cfg, state)
    ensure_writable(sheet.path)       # EB values and latitude are saved into it
    eb.sync(cfg, state)
    post_conflicts = {}
    if "warranty_card" in doc_ids:
        from . import invoice
        invoice.sync_sheet_values(cfg, state)  # sheet first, PDF fallback, save back
        from . import post_kseb
        post_summary = post_kseb.sync_sheet(cfg, state, consumer_nos)  # only fills missing dates from the Post KSEB folder
        post_conflicts = post_summary.get("conflicts", {})
        if post_summary["filled"] or post_summary["missing"] or post_summary["ambiguous"] or post_summary["problems"]:
            plog = StateLog(state.data_dir)
            plog.write(f"Commissioning date: filled {post_summary['filled']}, missing bills {post_summary['missing']}, "
                       f"ambiguous dates {post_summary['ambiguous']}")
            for bad in post_summary["problems"]:
                plog.write(f"post-installation bill not read: {bad}")
            for cno_, why in post_conflicts.items():
                plog.write(f"{cno_}: {why}")
    rows = sheet.load()
    docs = [state.doc(d) for d in doc_ids if state.doc(d)]
    from .config import fixed_file_problems
    for d in docs:      # the tool may have been open since before a certificate expired
        if d.kind == "fixed" and not d.error:
            d.error, d.warning = fixed_file_problems(d)
    record = DocRecord(state.data_dir)
    made = record.by_customer()
    exceptions = ExceptionList(state.data_dir)
    log = StateLog(state.data_dir)
    index = checks.SerialIndex(rows, state)
    own_maker = pdf_maker is None
    if own_maker:
        from .pdf import PdfMaker
        pdf_maker = PdfMaker(cfg.pdf_engines)
    log.write(f"start: {len(consumer_nos)} customer(s), documents: {', '.join(d.id for d in docs)}"
              + (", new version if already made" if new_version else ""))
    results = []
    if geocoder is None and state.gps_online:
        from .geo import Geocoder
        geocoder = Geocoder()
    try:
        for i, cno in enumerate(consumer_nos):
            gps_problem = ""
            if cno in rows and state.gps_online:
                gps_problem = fill_gps_online(cfg, state, rows[cno], docs, sheet, rows, geocoder, log)
            res = _one_customer(cfg, state, rows.get(cno), cno, docs, new_version, made.get(cno, {}),
                                index, pdf_maker, record, log, gps_problem, post_conflicts.get(cno, ""),
                                confirm_invoice_serials)
            if res.problems:
                exceptions.add(cno, res.customer_name, "create documents", "; ".join(res.problems))
            elif res.not_made:
                exceptions.add(cno, res.customer_name, "document not made", "; ".join(res.not_made))
            results.append(res)
            if progress:
                progress(i + 1, len(consumer_nos), res)
    finally:
        if own_maker:
            pdf_maker.close()
    log.write(f"end: {sum(1 for r in results if r.created or r.copied)} customer(s) got documents, "
              f"{sum(1 for r in results if r.not_made and not r.problems)} with a document not made, "
              f"{sum(1 for r in results if r.problems)} stopped")
    return results


def _one_customer(cfg, state, row, cno, docs, new_version, made, index, pdf_maker, record, log, gps_problem="",
                  post_note="", confirm_invoice_serials=None):
    res = CustomerResult(consumer_no=cno)
    if row is None:
        res.problems.append("not in the working sheet")
        return res
    ev = checks.evaluate(row, state, cfg, index, docs)
    ctx = ev["ctx"]
    res.customer_name = ctx.get("customer_name", "")
    # Wrong customer data stops everything: every document would carry it.
    res.problems += ev["base"]
    if res.problems:
        log.write(f"stopped {who(cno, res.customer_name)}: " + "; ".join(res.problems))
        return res
    # A problem that belongs to one document skips only that document.
    gps_fields = checks.online_gps_fields(state, cfg)
    for d in docs:
        doc_probs = list(ev["docs"][d.id] or [])
        if gps_problem and any(f in d.required for f in gps_fields):
            doc_probs.append(gps_problem)
        if post_note and d.id == "warranty_card" and doc_probs:      # name the bills that disagree
            doc_probs.append(post_note)
        if doc_probs:
            res.not_made += [f"{d.name}: {p}" for p in doc_probs]
    if res.not_made:
        log.write(f"not made for {who(cno, res.customer_name)}: " + "; ".join(res.not_made))
    res.warnings = list(ev.get("warnings", []))
    if res.warnings:
        log.write(f"warning for {who(cno, res.customer_name)}: " + "; ".join(res.warnings))
    blocked = {d.id for d in docs if any(n.startswith(d.name + ": ") for n in res.not_made)}

    folder = customer_folder(state, ctx)
    todo = []      # (doc, record key, template, values, version)
    fixed = []     # (source PDF, file name): copied as they are, once
    for d in docs:
        if d.id in blocked:
            continue
        if ev["docs"][d.id] is None:
            res.skipped.append(f"{d.name}: does not apply to this customer")
            continue
        if d.kind in ("fixed", "sld", "library", "eb_pdf"):
            if d.kind == "eb_pdf":                    # the customer's own EB PDF / service details, as it is
                from . import eb
                hits = eb.scan_folder(state)[0].get(cno, [])
                if not hits:                          # no EB PDF in the folder: simply not added
                    res.skipped.append(f"{d.name}: no EB PDF in the folder for this customer")
                    continue
                pairs = [(Path(state.eb_pdf_dir) / hits[0][0], d.output_name)]
            elif d.kind == "fixed":
                pairs = [(f["file"], f["output_name"]) for f in d.files]
            elif d.kind == "library":                 # Panel / Inverter file(s) that fit
                from . import library
                pairs = [(src, library.pattern_for(d, make).replace("{item_part}", part))
                         for src, part, make in library.choose(d.folder, ctx, d.name, with_make=True, parts=d.parts)[0]]
                names = [safe_filename(n.format_map(ctx)) for _, n in pairs]
                same = sorted({n for n in names if names.count(n) > 1})
                if same:                         # never let one file overwrite another
                    res.not_made.append(f"{d.name}: two files would get the same name ({', '.join(same)}); "
                                        "keep {item_part} in output_name_by_make for that make")
                    continue
            else:                          # every SLD that fits: -SLD, -SLD-2, ...
                from . import sld
                stem = d.output_name
                pairs = [(src, stem if i == 1 else f"{stem}-{i}")
                         for i, src in enumerate(sld.choose(d.folder, ctx)[0], 1)]
            for src, out_name in pairs:
                name = safe_filename(out_name.format_map(ctx)) + ".pdf"
                if (folder / name).exists():
                    res.skipped.append(f"{name}: already in the folder")
                else:
                    fixed.append((src, name))
            continue
        if d.for_each == "inverters":     # one file per inverter, each with its own serial
            units = [(f"{d.id}:{it['serial']}", d.item_templates[it["kw"]],
                      {**ctx, "item_serial": it["serial"], "item_kw": it["kw"]}, f"{d.name} {it['serial']}")
                     for it in ctx["inverters"]]
        else:
            units = [(d.id, d.template_for(ctx), ctx, d.name)]
        for key, tpl, uctx, label in units:
            have = existing_versions(d, uctx, made.get(key, []), folder)
            if have and not new_version:
                res.skipped.append(f"{label}: already created (v{have[-1]})")
                continue
            todo.append((d, key, tpl, uctx, (have[-1] + 1) if have else 1))
    # Signed invoice: when the Sheet's inverter serials are not on the invoice, staff confirm first.
    # Declining skips only the invoice; everything else is made. Asked only when the invoice would really be made.
    inv_items = [t for t in todo if t[0].kind == "invoice"]
    if inv_items:
        from . import invoice
        sheet_s, found_s, missing_s, mismatch = invoice.compare_serials(state, cfg, ctx)
        if mismatch:
            approved = bool(confirm_invoice_serials and confirm_invoice_serials(
                cno, res.customer_name, sheet_s, found_s, missing_s))
            if not approved:
                todo = [t for t in todo if t[0].kind != "invoice"]
                res.not_made.append(f"{inv_items[0][0].name}: inverter serials differ from the invoice; "
                                    "not confirmed by staff")
                log.write(f"invoice not made for {who(cno, res.customer_name)}: serials differ, not confirmed")
            else:
                log.write(f"invoice serial difference confirmed by staff for {who(cno, res.customer_name)}")
    # Fixed PDFs always added (same for every customer): copied once, with the customer's other documents.
    if todo or fixed or folder.exists():
        for src, out_name in state.fixed_docs:
            name = safe_filename(out_name.format_map(ctx)) + ".pdf"
            if (folder / name).exists():
                continue
            if not src.is_file():
                res.not_made.append(f"{name}: fixed document not found: {src}")
                continue
            fixed.append((src, name))
    if not todo and not fixed:
        log.write(f"nothing new for {who(cno, res.customer_name)}: " + "; ".join(res.skipped))
        return res

    too_long = [file_stem(d, uctx, ver) for d, _, _, uctx, ver in todo
                if len(str(folder / WORD_DIR / (file_stem(d, uctx, ver) + ".docx"))) > MAX_PATH]
    if too_long:
        res.problems.append(f"output path is too long for Windows ({len(str(folder))} characters in the folder "
                            "alone); choose a shorter output folder")
        log.write(f"stopped {who(cno, res.customer_name)}: output path too long")
        return res

    # Files are built in the (short) temp folder and moved only when all succeeded.
    with tempfile.TemporaryDirectory(prefix="kvdocs-") as tmp:
        tmp = Path(tmp)
        built = []
        try:
            for d, key, tpl, uctx, ver in todo:
                stem = file_stem(d, uctx, ver)
                docx, pdf = tmp / (stem + ".docx"), tmp / (stem + ".pdf")
                if d.kind == "invoice":       # page 1 of the customer's invoice, signed
                    from . import invoice
                    src, _, probs = invoice.find(state, cfg, uctx)
                    sign, sp = invoice.signature_image(cfg.signature_dir)
                    if probs or sp:
                        raise RuntimeError("; ".join(probs + ([sp] if sp else [])))
                    invoice.make_signed(src, sign, pdf)
                    built.append((key, ver, None, pdf, f"invoice {src.name}"))
                    continue
                if d.kind == "geotag":        # the customer's panel + inverter photos, one per page
                    from . import geotag
                    photos, gp = geotag.find(state.geotag_dir, uctx.get("consumer_no", ""))
                    if gp:
                        raise RuntimeError(gp)
                    geotag.make_pdf(photos, pdf)
                    built.append((key, ver, None, pdf, f"{len(photos)} photos"))
                    continue
                render_ctx = {**uctx, "version": ver}
                if d.id == "warranty_card":
                    # Warranty Card only: prevent module make/type repetition in the printed description.
                    module_make = str(uctx.get("module_make", "") or "").strip()
                    module_type = str(uctx.get("module_type", "") or "").strip()
                    if module_type.lower().startswith(module_make.lower()) and module_make:
                        render_ctx["module_make_type"] = module_type
                    else:
                        render_ctx["module_make_type"] = " ".join(x for x in (module_make, module_type) if x)
                    # Use the existing invoice-folder lookup by consumer number for warranty card fields.
                    from . import invoice
                    _, invoice_values, _ = invoice.find(state, cfg, uctx)
                    # sheet value first; the invoice PDF only fills what the sheet does not have
                    render_ctx["invoice_no"] = (uctx.get("invoice_no") or "").strip() or invoice_values.get("invoice_no", "")
                    render_ctx["invoice_date"] = (uctx.get("invoice_date") or "").strip() or invoice_values.get("invoice_date", "")
                render_docx(tpl, render_ctx, docx)
                engine = pdf_maker.convert(docx, pdf)
                built.append((key, ver, docx, pdf, engine))
        except Exception as e:
            res.problems.append(f"could not create documents: {e}")
            log.write(f"failed {who(cno, res.customer_name)}: {e}")
            return res
        folder.mkdir(parents=True, exist_ok=True)
        for key, ver, docx, pdf, engine in built:
            final_pdf = folder / pdf.name
            final_docx = folder / WORD_DIR / docx.name if cfg.keep_docx and docx else None
            shutil.move(str(pdf), str(final_pdf))
            if final_docx:
                final_docx.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(docx), str(final_docx))
            record.add(cno, key, ver, final_pdf, final_docx)
            res.created.append(str(final_pdf))
            log.write(f"created {key.split(':')[0]} v{ver} for {who(cno, res.customer_name)} (PDF by {engine})")
        for src, name in fixed:
            shutil.copyfile(src, folder / name)
            res.copied.append(str(folder / name))
            log.write(f"copied fixed document {name} for {who(cno, res.customer_name)}")
    res.folder = str(folder)
    return res
