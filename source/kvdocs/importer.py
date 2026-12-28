"""Read a CRM export (read-only) and merge it into each state's working sheet.

Two steps so staff can look before anything is written:
  plan = plan_import(...)      -> new customers, changed values, problems, unassigned
  apply_import(plan, accepted) -> writes only the tool's own files
"""
import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook

from .config import sheet_field_ids, open_sheet
from . import values as V
from .logs import StateLog, who
from .mapping import resolve_state
from .store import DocRecord, UnassignedList, WorkingSheet, ensure_writable, now_text


# ---------- reading the export ----------

def list_sheets(path) -> list:
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        wb = load_workbook(path, read_only=True)
        try:
            return list(wb.sheetnames)
        finally:
            wb.close()
    return []


def read_raw(path, sheet=None) -> list:
    """All rows as lists of cell values. The export is opened read-only."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb[sheet] if sheet else wb.worksheets[0]
            return [list(r) for r in ws.iter_rows(values_only=True)]
        finally:
            wb.close()
    if ext in (".csv", ".txt"):
        data = path.read_bytes()
        for enc in ("utf-8-sig", "cp1252"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        return [row for row in csv.reader(io.StringIO(text), dialect)]
    raise ValueError(f"Unsupported file type {ext}. Export as .xlsx or .csv (old .xls: open in Excel and save as .xlsx).")


def guess_header_row(raw: list) -> int:
    for i, r in enumerate(raw[:30]):
        if sum(1 for v in r if V.clean_text(v)) >= 3:
            return i + 1
    return 1


def table(raw: list, header_row: int):
    """-> (headers, [(excel_row_number, {header: value})])"""
    hdr = raw[header_row - 1] if 0 < header_row <= len(raw) else []
    headers, seen = [], {}
    for i, h in enumerate(hdr):
        name = V.clean_text(h) or f"Column {i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        headers.append(name)
    rows = []
    for n, r in enumerate(raw[header_row:], start=header_row + 1):
        if not any(V.clean_text(v) for v in r):
            continue
        rows.append((n, {h: (r[i] if i < len(r) else None) for i, h in enumerate(headers)}))
    return headers, rows


# ---------- mapping rows to our fields ----------

def map_row(rec: dict, profile, fields) -> dict:
    """One export row -> {field id: text}. Raises V.Unclear for an unreadable key."""
    out = {}
    for f in fields:
        cells = [rec.get(c) for c in profile.columns.get(f.id, [])]
        if f.type == "consumer_no":
            out[f.id] = V.consumer_no(cells[0]) if cells else ""
        elif f.type == "serials":
            out[f.id] = ", ".join(V.serials(cells))
        elif f.type == "date":
            raw = next((c for c in cells if V.clean_text(c)), None)
            try:
                out[f.id] = V.fmt_date(V.date(raw))
            except V.Unclear:
                out[f.id] = V.clean_text(raw)   # kept as-is; the checks will report it
        elif f.type == "number":
            raw = next((c for c in cells if V.clean_text(c)), None)
            try:
                out[f.id] = V.fmt_number(V.number(raw))
            except V.Unclear:
                out[f.id] = V.clean_text(raw)
        else:
            parts = [V.clean_text(c) for c in cells]
            out[f.id] = ", ".join(p for p in parts if p)
    return out


# ---------- planning ----------

@dataclass
class Change:
    state: str
    consumer_no: str
    customer_name: str
    field: str
    old: str
    new: str

    @property
    def key(self):
        return (self.state, self.consumer_no, self.field)

    @property
    def default_accept(self) -> bool:
        return bool(self.new)        # an empty value in the export never wipes ours by default


@dataclass
class ImportPlan:
    source: str
    new: dict = field(default_factory=dict)          # state -> {cno: row}
    changes: list = field(default_factory=list)      # [Change]
    unchanged: dict = field(default_factory=dict)    # state -> count
    unassigned: dict = field(default_factory=dict)   # cno -> row
    problems: list = field(default_factory=list)     # rows not imported, with reason

    def summary(self, states) -> str:
        lines = []
        for sid, st in states.items():
            n_new = len(self.new.get(sid, {}))
            n_chg = len({c.consumer_no for c in self.changes if c.state == sid})
            lines.append(f"{st.label}: {n_new} new, {n_chg} with changed values, "
                         f"{self.unchanged.get(sid, 0)} unchanged")
        lines.append(f"Unassigned (state unknown): {len(self.unassigned)}")
        lines.append(f"Rows not imported: {len(self.problems)}")
        return "\n".join(lines)


def _merge_duplicates(cno, a: dict, b: dict, fields, row_no):
    """Same consumer number twice in one export. Serial lists are combined
    (an exact repeat counts once). Other values must agree."""
    for f in fields:
        x, y = a.get(f.id, ""), b.get(f.id, "")
        if f.type in ("serials", "inverters"):
            if y and y != x:
                a[f.id] = ", ".join(v for v in (x, y) if v)
        elif x and y and x != y:
            raise V.Unclear(f"appears more than once with different '{f.label}' ({x!r} / {y!r}), row {row_no}")
        elif y and not x:
            a[f.id] = y


def plan_import(cfg, profile, rows, source_name: str) -> ImportPlan:
    plan = ImportPlan(source=source_name)
    import_fields = cfg.crm_fields     # EB PDF fields are never taken from the CRM
    incoming, bad = {}, set()
    for row_no, rec in rows:
        try:
            vals = map_row(rec, profile, import_fields)
        except V.Unclear as e:
            plan.problems.append(f"row {row_no}: {e}")
            continue
        cno = vals.get("consumer_no", "")
        if not cno:
            plan.problems.append(f"row {row_no}: no consumer number")
            continue
        if cno in bad:
            continue
        if cno in incoming:
            try:
                _merge_duplicates(cno, incoming[cno], vals, import_fields, row_no)
            except V.Unclear as e:
                plan.problems.append(f"consumer {cno}: {e}")
                bad.add(cno)
                incoming.pop(cno)
        else:
            incoming[cno] = vals

    sheets = {sid: open_sheet(cfg, st).load()
              for sid, st in cfg.states.items()}
    compare = [f.id for f in import_fields if f.id not in ("consumer_no", "state")]

    for cno, vals in incoming.items():
        sid = resolve_state(vals.get("state", ""), profile, cfg.states)
        home = next((s for s, rows_ in sheets.items() if cno in rows_), None)
        if sid is None:
            if home:
                plan.problems.append(f"consumer {cno}: state {vals.get('state')!r} is unknown in the export, "
                                     f"but the customer is already in the {cfg.states[home].label} sheet; left as it is")
            else:
                plan.unassigned[cno] = vals
            continue
        own = set(sheet_field_ids(cfg, cfg.states[sid]))      # another state's own fields are not taken
        vals = {k: v for k, v in vals.items() if k in own or k == "state"}
        if home and home != sid:
            plan.problems.append(f"consumer {cno}: export says {cfg.states[sid].label} but the customer is in the "
                                 f"{cfg.states[home].label} sheet; not imported. Check the CRM.")
            continue
        current = sheets[sid].get(cno)
        if current is not None and current.get("_tab"):        # customers of the second tab are never imported
            plan.problems.append(f"consumer {cno}: already on the {current['_tab']} tab of the "
                                 f"{cfg.states[sid].label} sheet; not imported")
            continue
        if current is None:
            plan.new.setdefault(sid, {})[cno] = vals
            continue
        diffs = [Change(sid, cno, vals.get("customer_name") or current.get("customer_name", ""),
                        f, current.get(f, ""), vals.get(f, ""))
                 for f in compare if (current.get(f, "") or "") != (vals.get(f, "") or "")
                 and f in profile.columns]
        if diffs:
            plan.changes.extend(diffs)
        else:
            plan.unchanged[sid] = plan.unchanged.get(sid, 0) + 1
    return plan


def apply_import(cfg, plan: ImportPlan, accepted: set) -> str:
    """accepted = set of Change.key that staff chose to take from the export."""
    touched = set(plan.new) | {c.state for c in plan.changes if c.key in accepted}
    sheets = {sid: open_sheet(cfg, cfg.states[sid]) for sid in touched}
    for ws in sheets.values():
        ensure_writable(ws.path)
    unassigned_store = UnassignedList(cfg.unassigned_file)
    ensure_writable(unassigned_store.path)
    stamp = now_text()

    for sid, ws in sheets.items():
        rows = ws.load()
        log = StateLog(cfg.states[sid].data_dir)
        made = DocRecord(cfg.states[sid].data_dir).by_customer()
        for cno, vals in plan.new.get(sid, {}).items():
            rows[cno] = {**{c: "" for c in ws.columns}, **vals, "state": sid,
                         "first_imported": stamp, "last_changed": stamp,
                         "last_import_file": plan.source}
            log.write(f"import: added {who(cno, vals.get('customer_name'))}")
        for c in plan.changes:
            if c.state != sid or c.key not in accepted:
                continue
            rows[c.consumer_no][c.field] = c.new
            rows[c.consumer_no]["last_changed"] = stamp
            rows[c.consumer_no]["last_import_file"] = plan.source
            note = " (documents already made; recreate if needed)" if c.consumer_no in made else ""
            log.write(f"import: {who(c.consumer_no, c.customer_name)} '{c.field}' changed{note}")
        kept = [c for c in plan.changes if c.state == sid and c.key not in accepted]
        if kept:
            log.write(f"import: {len(kept)} changed value(s) kept as they were, by choice")
        ws.save(rows)

    unassigned = unassigned_store.load()
    assigned = {cno for rows_ in plan.new.values() for cno in rows_}
    assigned |= {c.consumer_no for c in plan.changes}
    for cno in assigned:
        unassigned.pop(cno, None)
    for cno, vals in plan.unassigned.items():
        unassigned[cno] = {"consumer_no": cno, "customer_name": vals.get("customer_name", ""),
                           "state_in_export": vals.get("state", ""), "source_file": plan.source,
                           "seen_on": stamp}
    unassigned_store.save(unassigned)
    return plan.summary(cfg.states)
