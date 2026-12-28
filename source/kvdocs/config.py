"""Loads config/: fields, app paths, and per-state rules and document catalogs.

Adding a document = put a template in config/states/<state>/templates and add
an entry to that state's catalog.json. No code change.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import sys

# KathirVault.exe: the folder the .exe sits in (config\, data\, signature\ ... next to it).
# Run from Python: the project folder.
def _app_root():
    if not getattr(sys, "frozen", False):
        here = Path(__file__).resolve().parent.parent
    else:
        here = Path(sys.executable).resolve().parent
    # Folder build: SOLARDOC\KathirVault\KathirVault.exe uses SOLARDOC\config; a single exe uses its own folder.
    if not (here / "config").is_dir() and (here.parent / "config").is_dir():
        return here.parent
    return here


APP_ROOT = _app_root()

# Values the tool adds itself (not from the CRM export).
EB_FIELDS = ["section"]          # always from the EB PDF (circle comes from the CRM)
EXTRA_CONTEXT = ["today", "version", "dc_capacity_kw", "inverter_total_kw", "inverter_make_serials",
                 "inverter_make_capacity", "inverter_serial_kw", "module_make_type", "warranty_card_inverter_make_capacity", "inverter_warranty_statement", "address_lines", "item_serial", "item_kw",
                 "item_part", "today_long", "module_serial_rows",
                 # Annexure: the inverter's electrical values from config/states/<state>/inverter_specs.xlsx
                 "spec_input_dc_voltage", "spec_normal_dc_voltage", "spec_nominal_dc_voltage",
                 "spec_mppt_voltage_range", "spec_operating_voltage_range", "spec_max_input_current"]
# Folders that always open at their default inside the tool's folder; Choose... changes
# them for this session only. {label} = state name, e.g. "EB PDFs/Kerala".
SESSION_DIRS = {"eb_pdf_dir": "EB PDFs/{label}", "invoice_pdf_dir": "Sales Invoices/{label}",
                "geotag_dir": "Geotag Photos/{label}", "post_kseb_dir": "Post KSEB Bills/{label}"}
CONDITION_OPS ={"equals", "in", "not_in", "contains", "not_empty", "min", "max"}
# EB PDF readers (state.json "eb_reader") and post-installation bill readers ("post_bill").
EB_READERS = {"kseb", "tneb"}
# Fields an EB PDF can fill when it is the master (state.json "master": "document", "master_fields": [...]).
MASTER_KEYS = {"customer_name", "address", "section", "tariff_category", "phase", "circle"}
POST_BILL_READERS = {"kseb", None}


OLD_SHEET_NAME = "working_sheet.xlsx"     # name used before 17-11-2026


def sheet_name(label) -> str:
    """Each state's own customer sheet carries the state's name, e.g. 'Kerala working sheet.xlsx'."""
    return f"{label} working sheet.xlsx"


def rename_old_sheet(data_dir, label):
    """data/<state>/working_sheet.xlsx (and its .backup) -> '<State> working sheet.xlsx'.
    Done only when the new name is not there yet; if the file is open in Excel the old
    name simply stays in use (sheet_path() falls back to it) and the rename is tried next start."""
    old, new = Path(data_dir) / OLD_SHEET_NAME, Path(data_dir) / sheet_name(label)
    if not old.exists() or new.exists():
        return
    try:
        old.rename(new)
    except OSError:
        return
    ob, nb = old.with_name(old.stem + ".backup.xlsx"), new.with_name(new.stem + ".backup.xlsx")
    try:
        if ob.exists() and not nb.exists():
            ob.rename(nb)
    except OSError:
        pass


@dataclass
class Field:
    id: str
    label: str
    type: str = "text"
    multi: bool = False
    import_required: bool = False
    source: str = "crm"          # "crm" = from the CRM export, "eb" = from the EB PDF


@dataclass
class DocSpec:
    id: str
    name: str
    template: Path
    output_name: str
    required: list
    applies_when: list
    for_each: str = ""       # "inverters": one file per inverter
    kind: str = "template"   # "invoice": page 1 of the customer's invoice PDF, signed
    item_templates: dict = field(default_factory=dict)   # inverter kW -> template
    files: list = field(default_factory=list)   # kind "fixed": [{"file", "output_name", "check_expiry"}]
    default_on: bool = True  # ticked when the tool opens
    folder: Path = None      # kind "sld": the folder of SLD PDFs, chosen by file name
    ignored: list = field(default_factory=list)   # kind "sld": file names that cannot be read
    error: str = ""          # set when the entry or its template is not usable
    warning: str = ""        # shown, but the document can still be made (e.g. expires soon)
    notes: list = field(default_factory=list)     # kind "library" with check_validity: per-file validity notes
    name_by_make: dict = field(default_factory=dict)   # kind "library": make -> its own output name (19 Nov 2026)
    parts: tuple = ("panel", "inverter")   # kind "library": which files it needs; ("inverter",) for BEE (23 Dec 2026)
    template_when: list = field(default_factory=list)  # [(conditions, template)]: first that fits, else template
    values_table: Path = None    # "inverter_values": Excel of electrical values per inverter model (Annexure)

    def template_for(self, ctx) -> Path:
        """One document, two formats: e.g. Biparty Agreement, Tiruppur format when the district is Tiruppur."""
        for conds, tpl in self.template_when:
            if all(condition_holds(c, ctx) for c in conds):
                return tpl
        return self.template


@dataclass
class StateConfig:
    id: str
    label: str
    aliases: list
    consumer_no_pattern: str
    always_required: list
    serial_rules: list
    capacity_check: dict
    data_dir: Path
    eb_pdf_dir: Path
    output_dir: Path
    gps_online: bool = False
    latitude_range: list = None
    inverter_warranty_years: dict = field(default_factory=dict)   # Warranty Card: {"TSUN": "12 years", "default": ...}
    sheet_file: Path = None      # the customer sheet (Excel) chosen by staff
    invoice_pdf_dir: Path = None # sales invoice PDFs, all customers
    geotag_dir: Path = None      # one subfolder of geotag photos per customer (named with the consumer no)
    post_kseb_dir: Path = None   # post-installation KSEB bills, matched by consumer number inside the PDF
    catalog: list = field(default_factory=list)
    fixed_docs: list = field(default_factory=list)   # [(PDF file, output_name)]: same file for every customer
    fields: list = field(default_factory=list)       # config/fields.json + this state's own config/states/<id>/fields.json
    master: str = "sheet"        # "sheet": the customer sheet is the master (Kerala); "document": the EB PDF is (Tamil Nadu)
    master_fields: list = field(default_factory=list)   # sheet fields the EB PDF fills / replaces when master is "document"
    service_tool: bool = False   # the state can fetch missing EB PDFs with the separate service details tool
    require_eb_pdf: bool = True  # when True, auto-fetch missing EB PDFs on Start and block docs needing EB fields
    several_watts: bool = False  # watts per panel may be a list (610/615/620): printed as typed, no capacity check (TN)
    second_tab: dict = field(default_factory=dict)   # {"name": "Warranty Card", "doc": "warranty_card", "columns": [...]}
    eb_reader: str = "kseb"      # which EB PDF this state uses: "kseb" (KSEB bill) or "tneb" (TNEB service details)
    post_bill: str = "kseb"      # post-installation bill for the commissioning date; None = not used
    indian_amounts: list = field(default_factory=list)   # fields printed with Indian grouping (2,10,000) in documents

    @property
    def field_ids(self) -> list:
        """The columns of this state's customer sheet (another state's own fields are not added)."""
        return [f.id for f in self.fields]

    def sheet_path(self) -> Path:
        """The customer sheet: the one chosen by staff, else '<State> working sheet.xlsx' in the data
        folder. An older 'working_sheet.xlsx' that could not be renamed yet is still used."""
        if self.sheet_file:
            return self.sheet_file
        new = Path(self.data_dir) / sheet_name(self.label)
        old = Path(self.data_dir) / OLD_SHEET_NAME
        return old if old.exists() and not new.exists() else new

    def doc(self, doc_id):
        return next((d for d in self.catalog if d.id == doc_id), None)


EXPIRY_WARN_DAYS = 30


def expiry_date(pdf: Path):
    """'Expiry Date : 10.04.2027' as printed in a certificate (text PDFs, pypdf) -> date or None."""
    import datetime as dt
    from pypdf import PdfReader
    text = " ".join((p.extract_text() or "") for p in PdfReader(str(pdf)).pages)
    m = re.search(r"Expiry\s*Date\s*[:\-]?\s*(\d{1,2})[./-](\d{1,2})[./-](\d{4})", text, re.I)
    return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None


def fixed_file_problems(doc, today=None) -> tuple:
    """-> (error, warning) for a fixed document's certificates. Expired, or no expiry
    date found where one is expected, is an error: the file must be replaced."""
    import datetime as dt
    today = today or dt.date.today()
    errors, warnings = [], []
    for f in doc.files:
        if not f.get("check_expiry"):
            continue
        name = f["file"].name
        try:
            exp = expiry_date(f["file"])
        except Exception as e:
            errors.append(f"{name}: cannot read the expiry date ({e})")
            continue
        if exp is None:
            errors.append(f"{name}: no 'Expiry Date' found in the PDF")
        elif exp < today:
            errors.append(f"{name} EXPIRED on {exp:%d-%m-%Y}: replace it with the new certificate")
        elif (exp - today).days <= EXPIRY_WARN_DAYS:
            warnings.append(f"{name} expires on {exp:%d-%m-%Y}: get the new certificate")
    return "; ".join(errors), "; ".join(warnings)


def _read_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class AppConfig:
    def __init__(self, root: Path = APP_ROOT):
        self.root = Path(root)
        cfg_dir = self.root / "config"
        self.app_file = cfg_dir / "app.json"
        self.app = _read_json(self.app_file)
        mk = lambda f: Field(**{k: v for k, v in f.items() if not k.startswith("_")})
        self.common_fields = [mk(f) for f in _read_json(cfg_dir / "fields.json")["fields"]]
        # A state's own fields (config/states/<id>/fields.json) are columns of that state's sheet only.
        common_ids = {f.id for f in self.common_fields}
        self.state_fields = {}
        self.state_hidden = {}       # common fields a state does not use: not columns of its sheet
        for sid in self.app["states"]:
            own = cfg_dir / "states" / sid / "fields.json"
            data = _read_json(own) if own.is_file() else {}
            extra = [mk(f) for f in data.get("fields", [])]
            self.state_fields[sid] = [f for f in extra if f.id not in common_ids]
            hidden = set(data.get("hide_common_fields", []))
            unknown = hidden - common_ids
            if unknown:
                raise ValueError(f"{own}: hide_common_fields has unknown fields: {', '.join(sorted(unknown))}")
            if "consumer_no" in hidden:
                raise ValueError(f"{own}: consumer_no cannot be hidden")
            self.state_hidden[sid] = hidden
        self.fields = list(self.common_fields)          # every field of every state: labels, template names
        for extra in self.state_fields.values():
            self.fields += [f for f in extra if f.id not in {x.id for x in self.fields}]
        self.field_by_id = {f.id: f for f in self.fields}
        from .store import set_field_labels
        set_field_labels({f.id: f.label for f in self.fields})
        self.crm_fields = [f for f in self.fields if f.source == "crm"]
        self.eb_field_ids = EB_FIELDS + [f.id for f in self.fields if f.source == "eb"]
        self.mapping_dir = self.path(self.app.get("mapping_dir", "config/mappings"))
        self.unassigned_file = self.path(self.app.get("unassigned_file", "data/unassigned.xlsx"))
        self.pdf_engines = self.app.get("pdf_engines", ["word", "libreoffice"])
        self.keep_docx = self.app.get("keep_docx", False)   # PDF only; true also keeps the Word file
        self.signature_dir = self.path(self.app.get("signature_dir", "signature"))
        # Shared settings folder (settings_sync.py): empty = this laptop's settings only. Chosen by the user.
        self.shared_settings = self.path(self.app.get("shared_settings") or "")
        self.states = {sid: self._load_state(sid) for sid in self.app["states"]}

    def path(self, p) -> Path:
        if not p:
            return None
        p = Path(p)
        return p if p.is_absolute() else self.root / p

    def context_keys(self) -> set:
        keys = {f.id for f in self.fields} | set(EB_FIELDS) | set(EXTRA_CONTEXT)
        for f in self.fields:
            if f.type in ("serials", "inverters"):
                keys |= {f.id + "_list", f.id + "_count"}
        return keys

    def _load_state(self, sid) -> StateConfig:
        sdir = self.root / "config" / "states" / sid
        s = _read_json(sdir / "state.json")
        paths = dict(self.app["paths"][sid])
        if self.app.get("use_shared"):           # shared drive: sheet, records and documents for every laptop
            paths.pop("sheet_file", None)        # a sheet chosen on this laptop must not win over the shared one
            paths.update((self.app.get("shared_paths") or {}).get(sid) or {})
        st = StateConfig(
            id=sid, label=s["label"], aliases=[a.lower() for a in s.get("aliases", [])],
            consumer_no_pattern=s.get("consumer_no_pattern"),
            always_required=s.get("always_required", []),
            serial_rules=s.get("serial_rules", []),
            capacity_check=s.get("capacity_check") or {},
            data_dir=self.path(paths["data_dir"]),
            eb_pdf_dir=self.default_dir("eb_pdf_dir", s["label"]),
            output_dir=self.path(paths["output_dir"]),
            sheet_file=self.path(paths.get("sheet_file")),
            invoice_pdf_dir=self.default_dir("invoice_pdf_dir", s["label"]),
            geotag_dir=self.default_dir("geotag_dir", s["label"]),
            post_kseb_dir=self.default_dir("post_kseb_dir", s["label"]),
            gps_online=bool(s.get("gps_online")),
            latitude_range=s.get("latitude_range"),
            inverter_warranty_years=s.get("inverter_warranty_years") or {},
            fields=[f for f in self.common_fields if f.id not in self.state_hidden.get(sid, set())]
                   + list(self.state_fields.get(sid, [])),
            master=s.get("master", "sheet"),
            master_fields=list(s.get("master_fields") or []),
            service_tool=bool(s.get("service_tool")),
            require_eb_pdf=bool(s.get("require_eb_pdf", True)),
            several_watts=bool(s.get("several_watts", False)),
            second_tab=s.get("second_tab") or {},
            eb_reader=s.get("eb_reader", "kseb"),
            post_bill=s.get("post_bill", "kseb"),
            indian_amounts=list(s.get("indian_amounts") or []),
        )
        if st.master not in ("sheet", "document"):
            raise ValueError(f"{sdir / 'state.json'}: master must be \"sheet\" or \"document\"")
        bad = [f for f in st.master_fields if f not in MASTER_KEYS]
        if bad:
            raise ValueError(f"{sdir / 'state.json'}: master_fields can only be {sorted(MASTER_KEYS)}; not: {', '.join(bad)}")
        tab = st.second_tab
        if tab:
            if not str(tab.get("name") or "").strip():
                raise ValueError(f"{sdir / 'state.json'}: second_tab needs a name")
            unknown = [c for c in tab.get("columns", []) if c not in st.field_ids]
            if unknown:
                raise ValueError(f"{sdir / 'state.json'}: second_tab columns not in this state's fields: "
                                 + ", ".join(unknown))
        if st.eb_reader not in EB_READERS:
            raise ValueError(f"{sdir / 'state.json'}: eb_reader must be one of {sorted(EB_READERS)}")
        if st.post_bill not in POST_BILL_READERS:
            raise ValueError(f"{sdir / 'state.json'}: post_bill must be \"kseb\" or null")
        # The tool's own sheet is named after the state. A sheet_file that only points at the old
        # default name in the data folder is the same sheet, so it follows the rename.
        default_old = Path(st.data_dir) / OLD_SHEET_NAME
        if st.sheet_file and Path(st.sheet_file).resolve() == default_old.resolve():
            st.sheet_file = None
        if not self.app.get("use_shared"):     # shared drive: other laptops may still run an older tool
            rename_old_sheet(st.data_dir, st.label)
        cat_file = sdir / "catalog.json"
        if cat_file.exists():
            cat = _read_json(cat_file)
            for d in cat.get("documents", []):
                st.catalog.append(self._load_doc(sdir, d))
            st.fixed_docs = [(sdir / d["file"], d["output_name"]) for d in cat.get("fixed_documents", [])]
        return st

    def _load_doc(self, sdir: Path, d: dict) -> DocSpec:
        doc = DocSpec(id=d.get("id", "?"), name=d.get("name", d.get("id", "?")),
                      template=sdir / d.get("template", ""),
                      output_name=d.get("output_name", "{consumer_no}-" + d.get("id", "doc")),
                      required=d.get("required", []), applies_when=d.get("applies_when", []),
                      for_each=d.get("for_each", ""), kind=d.get("kind", "template"),
                      item_templates={str(k): sdir / v for k, v in d.get("item_templates", {}).items()},
                      files=[{**f, "file": sdir / f["file"]} for f in d.get("files", [])],
                      default_on=d.get("default", True),
                      folder=sdir / d["folder"] if d.get("folder") else None,
                      name_by_make={str(k): str(v) for k, v in (d.get("output_name_by_make") or {}).items()},
                      parts=tuple(str(p).strip().lower() for p in (d.get("parts") or ("panel", "inverter"))),
                      template_when=[(t.get("when", []), sdir / t.get("template", "")) for t in d.get("template_when", [])],
                      values_table=sdir / d["inverter_values"] if d.get("inverter_values") else None)
        doc.error = self.check_doc(doc)
        if not doc.error and doc.kind == "fixed":
            doc.error, doc.warning = fixed_file_problems(doc)
        if not doc.error and doc.kind == "sld":
            from .sld import scan
            entries, doc.ignored = scan(doc.folder)
            if not entries:
                doc.error = f"no SLD file with a readable name in {doc.folder}"
        if not doc.error and doc.kind == "library":
            from .library import scan
            entries, doc.ignored = scan(doc.folder)
            bad = [p for p in doc.parts if p not in ("panel", "inverter")]
            if bad or not doc.parts:
                doc.error = f'"parts" must be "panel" and/or "inverter" (found: {", ".join(bad) or "nothing"})'
                return doc
            if not entries:      # the clean set has not arrived yet: greyed, blocks nothing
                doc.error = f"waiting for files: put them in {doc.folder}"
            elif d.get("check_validity"):     # BIS: still given, but staff are told
                from .library import validity_notes
                doc.notes = validity_notes(doc.folder)
        return doc

    def check_doc(self, doc: DocSpec) -> str:
        """Problems that make a catalog entry unusable (shown in the UI)."""
        known = self.context_keys()
        problems = []
        unknown_req = [r for r in doc.required if r not in known]
        if unknown_req:
            problems.append("unknown required fields: " + ", ".join(unknown_req))
        for name in re.findall(r"{(\w+)}", doc.output_name):
            if name not in known:
                problems.append(f"unknown field in output_name: {name}")
        if doc.name_by_make and doc.kind != "library":
            problems.append("output_name_by_make is only for library documents (BIS, datasheets)")
        for make, pattern in doc.name_by_make.items():
            if not make.strip():
                problems.append("output_name_by_make has an empty make")
            for name in re.findall(r"{(\w+)}", pattern):
                if name not in known:
                    problems.append(f"unknown field in output_name_by_make ({make}): {name}")
        for c in doc.applies_when:
            if c.get("field") not in known or not (set(c) - {"field"}) <= CONDITION_OPS:
                problems.append(f"bad applies_when condition: {c}")
        if doc.for_each and doc.for_each != "inverters":
            problems.append(f"unknown for_each: {doc.for_each}")
        if doc.for_each and not doc.item_templates:
            problems.append("for_each needs item_templates")
        for conds, _ in doc.template_when:
            for c in conds:
                if c.get("field") not in known or not (set(c) - {"field"}) <= CONDITION_OPS:
                    problems.append(f"bad template_when condition: {c}")
        if doc.values_table is not None and not doc.values_table.is_file():
            problems.append(f"inverter values table not found: {doc.values_table.name}")
        if doc.kind not in ("template", "invoice", "fixed", "sld", "library", "geotag", "eb_pdf"):
            problems.append(f"unknown kind: {doc.kind}")
        if doc.kind in ("sld", "library") and not (doc.folder and doc.folder.is_dir()):
            problems.append(f"folder not found: {doc.folder}")
        if doc.kind == "fixed":
            if not doc.files:
                problems.append("kind fixed needs files")
            problems += [f"file not found: {f['file']}" for f in doc.files if not f["file"].is_file()]
            for f in doc.files:
                for name in re.findall(r"{(\w+)}", f.get("output_name", "")):
                    if name not in known:
                        problems.append(f"unknown field in output_name: {name}")
        templates = [] if doc.kind in ("invoice", "fixed", "sld", "library", "geotag", "eb_pdf") else (
            list(doc.item_templates.values()) if doc.for_each else [doc.template] + [t for _, t in doc.template_when])
        for tpl in templates:
            if not tpl.is_file():
                problems.append(f"template not found: {tpl.name}")
                continue
            try:
                from docxtpl import DocxTemplate
                used = DocxTemplate(str(tpl)).get_undeclared_template_variables()
                unknown = sorted(v for v in used if v not in known)
                if unknown:
                    problems.append(f"{tpl.name} uses unknown fields: " + ", ".join(unknown))
            except Exception as e:  # broken template syntax
                problems.append(f"{tpl.name} cannot be read: {e}")
        return "; ".join(problems)

    def default_dir(self, key, label) -> Path:
        p = self.root / SESSION_DIRS[key].format(label=label)
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return p

    def service_tool_path(self, sid) -> Path:
        """The service details tool of this laptop: app.json service_tool_path (chosen in Settings), else the
        TNEB Service PDF folder next to the tool (its built exe; the Python starter when no exe is there)."""
        p = (self.app.get("service_tool_path") or {}).get(sid)
        if p:
            return Path(p)
        d = Path(self.root) / "TNEB Service PDF"
        exe = d / "dist" / "TNEB Service PDF" / "TNEB Service PDF.exe"
        return exe if exe.is_file() else d / "Start (Python).bat"

    def set_service_tool_path(self, sid, value):
        self.app.setdefault("service_tool_path", {})[sid] = str(value)
        tmp = self.app_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.app, indent=2), encoding="utf-8")
        tmp.replace(self.app_file)

    def set_state_path(self, sid, key, value):
        """A folder or file chosen in the UI. EB and invoice folders change for this
        session only (they open at the default next time); the others are saved."""
        if key in SESSION_DIRS:
            setattr(self.states[sid], key, Path(value))
            return
        self.app["paths"][sid][key] = str(value)
        tmp = self.app_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.app, indent=2), encoding="utf-8")
        tmp.replace(self.app_file)
        setattr(self.states[sid], key, self.path(value))


def sheet_field_ids(cfg, state) -> list:
    """Columns of one state's customer sheet: the common fields plus that state's own ones."""
    if getattr(state, "fields", None):
        return state.field_ids
    return [f.id for f in cfg.fields]


def tab_columns(state) -> list:
    """Columns of the state's second sheet tab: state.json second_tab.columns, else every column of the state."""
    tab = getattr(state, "second_tab", None) or {}
    if not tab:
        return []
    cols = [c for c in tab.get("columns") or [] if c != "consumer_no"]
    return cols or [c for c in state.field_ids if c != "consumer_no"]


def open_sheet(cfg, state):
    """The state's customer sheet (main tab, and the second tab when state.json has one)."""
    from .store import WorkingSheet
    tab = getattr(state, "second_tab", None) or {}
    return WorkingSheet(state.data_dir, sheet_field_ids(cfg, state), state.sheet_path(),
                        tab=tab.get("name") or None, tab_columns=tab_columns(state))


def condition_holds(cond: dict, ctx: dict) -> bool:
    v = str(ctx.get(cond["field"], "") or "").strip()
    if "not_empty" in cond and bool(v) != bool(cond["not_empty"]):
        return False
    if "equals" in cond and v.lower() != str(cond["equals"]).lower():
        return False
    if "in" in cond and v.lower() not in [str(x).lower() for x in cond["in"]]:
        return False
    if "not_in" in cond and (not v or v.lower() in [str(x).lower() for x in cond["not_in"]]):
        return False             # an empty value never counts as "some other value"
    if "contains" in cond:       # spaces, dashes and case ignored: "T Sun", "TSUN Microinverter" contain "TSUN"
        squash = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())
        if squash(cond["contains"]) not in squash(v):
            return False
    for op in ("min", "max"):
        if op in cond:
            try:
                x = float(v)
            except ValueError:
                return False
            if (op == "min" and x < cond[op]) or (op == "max" and x > cond[op]):
                return False
    return True
