"""The tool's own files, one set per state (never the CRM or its export):

  <data_dir>/<State> working sheet.xlsx   one row per customer, key = consumer number
                                      (e.g. "Kerala working sheet.xlsx"; see StateConfig.sheet_path)
  <data_dir>/documents_created.csv    what was created, which version, where
  <data_dir>/exceptions.csv           customers skipped and why
  unassigned.xlsx                     export rows with an unknown state
"""
import csv
import datetime as dt
import getpass
import os
import shutil
from pathlib import Path

from openpyxl import Workbook, load_workbook

SYSTEM_COLUMNS = ["section"]           # shown in the customer sheet (printed on documents)
# Bookkeeping kept in the tool's own folder (customer_notes.json), not in the customer sheet.
NOTE_COLUMNS = ["eb_status", "eb_note", "eb_name", "eb_file", "eb_section_code", "gps_note",
                "first_imported", "last_changed", "last_import_file"]


class StoreError(Exception):
    pass


# ---------------------------------------------------------------- one writer at a time (shared Z: drive)
# Several laptops can use the same customer sheet on a shared drive. Before writing, a tool creates
# "<file>.lock" next to it (only one can create it); the others wait a few seconds for their turn.
# If the turn does not come, nothing is written and the reason is shown - a file is never
# overwritten by two laptops at once. A lock left by a laptop that crashed is cleared after 2 minutes.
import contextlib
import socket
import threading
import time

LOCK_WAIT_S = 20
LOCK_STALE_S = 120
_held = {}                       # lock path -> (thread id, depth): the same thread may lock again
_held_guard = threading.Lock()


@contextlib.contextmanager
def write_lock(path, wait=LOCK_WAIT_S):
    lock = Path(str(path) + ".lock")
    me = threading.get_ident()
    with _held_guard:
        owner = _held.get(lock)
        if owner and owner[0] == me:
            _held[lock] = (me, owner[1] + 1)
            reentrant = True
        else:
            reentrant = False
    if reentrant:
        try:
            yield
        finally:
            with _held_guard:
                t, d = _held[lock]
                _held[lock] = (t, d - 1)
        return
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + wait
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{getpass.getuser()} on {socket.gethostname()} at {now_text()}".encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > LOCK_STALE_S:
                    lock.unlink(missing_ok=True)            # left behind by a laptop that stopped
                    continue
            except OSError:
                continue
            if time.time() > deadline:
                try:
                    who = lock.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    who = "another laptop"
                raise StoreError(f"{Path(path).name} is being saved by {who}. Nothing was changed; "
                                 "try again in a moment.")
            time.sleep(0.3)
    with _held_guard:
        _held[lock] = (me, 1)
    try:
        yield
    finally:
        with _held_guard:
            t, d = _held.get(lock, (me, 1))
            if d > 1:
                _held[lock] = (t, d - 1)
                return
            _held.pop(lock, None)
        try:
            lock.unlink()
        except OSError:
            pass


def now_text():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def ensure_writable(path: Path):
    """Excel locks files it has open; say so instead of failing half-way."""
    if path.exists():
        try:
            with open(path, "r+b"):
                pass
        except PermissionError:
            raise StoreError(f"{path.name} is open in another program (Excel?). Close it and try again.")


def _read_xlsx(path: Path, key: str) -> dict:
    if not path.exists():
        return {}
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = wb.worksheets[0].iter_rows(values_only=True)
        header = [str(h) if h is not None else "" for h in next(rows, [])]
        out = {}
        for r in rows:
            rec = {h: ("" if v is None else str(v)) for h, v in zip(header, r) if h}
            if rec.get(key):
                out[rec[key]] = rec
        return out
    finally:
        wb.close()


def _write_xlsx(path: Path, columns: list, rows: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    ensure_writable(path)
    wb = Workbook()
    ws = wb.active
    ws.append(columns)
    for rec in rows.values():
        ws.append([rec.get(c, "") for c in columns])
    ws.freeze_panes = "B2"
    tmp = path.with_name(path.stem + ".saving.xlsx")
    wb.save(tmp)
    if path.exists():
        shutil.copy2(path, path.with_name(path.stem + ".backup.xlsx"))
    try:
        os.replace(tmp, path)
    except PermissionError:
        tmp.unlink(missing_ok=True)
        raise StoreError(f"{path.name} is open in another program (Excel?). Close it and try again.")


SYSTEM_LABELS = {"section": "Section (EB)", "eb_status": "EB status", "eb_note": "EB note",
                 "eb_name": "Name on EB PDF", "eb_file": "EB PDF file", "eb_section_code": "EB section code",
                 "gps_note": "GPS note", "first_imported": "First imported", "last_changed": "Last changed",
                 "last_import_file": "Last import file"}
FIELD_LABELS = {}        # field id -> label; filled from fields.json by AppConfig


def set_field_labels(labels: dict):
    FIELD_LABELS.clear()
    FIELD_LABELS.update(labels)


def _label(col):
    return FIELD_LABELS.get(col) or SYSTEM_LABELS.get(col) or col


def _cell_text(v) -> str:
    """A value as staff typed it in Excel -> text (3.0 -> '3', a date -> dd-mm-yyyy)."""
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.strftime("%d-%m-%Y") if not (v.hour or v.minute or v.second) else v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, dt.date):
        return v.strftime("%d-%m-%Y")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


class WorkingSheet:
    """The master data of one state. Filled by Import (from a CRM export) and/or by
    staff typing in Excel; the tool reads it fresh every time. Headers are readable
    labels (field ids are accepted too). Saving updates only the cells that changed,
    so staff formatting, extra columns and rows are kept; rows are never deleted."""

    SHEET_PROBLEM = "_sheet_problem"     # set on load, never saved

    def __init__(self, data_dir: Path, field_ids: list, path: Path = None, tab: str = None, tab_columns: list = None):
        self.tab = tab or None                 # name of the second sheet tab (e.g. "Warranty Card"), if the state has one
        self.tab_columns = list(tab_columns or [])
        self.path = Path(path) if path else Path(data_dir) / "working_sheet.xlsx"   # callers pass state.sheet_path()
        self.notes_path = Path(data_dir) / "customer_notes.json"
        self.columns = ["consumer_no"] + [f for f in field_ids if f != "consumer_no"] + SYSTEM_COLUMNS

    def _header_ids(self, header) -> list:
        by_name = {}
        for c in self.columns:
            by_name[c.lower()] = c
            by_name[_label(c).lower()] = c
        return [by_name.get(_cell_text(h).lower(), _cell_text(h)) for h in header]

    def _find_header(self, ws) -> tuple:
        """-> (1-based header row index, [field ids]) by scanning for the Consumer number column."""
        first = None
        for n, row in enumerate(ws.iter_rows(values_only=True), start=1):
            ids = self._header_ids(row)
            if first is None:
                first = ids
            if "consumer_no" in ids:
                return n, ids
        return 1, (first or [])

    def missing_columns(self) -> list:
        wb = load_workbook(self.path, read_only=True)
        try:
            _, ids = self._find_header(wb.worksheets[0])
        finally:
            wb.close()
        have = set(ids)
        return [c for c in self.columns if c not in have]

    def _template_file(self):
        """sheet_template.xlsx: an empty copy of the sheet staff use (headers, widths, colours). It is looked for in
        config/states/<state>/ and then in config/. When there is none, the tool makes its plain blank sheet."""
        try:
            from .config import APP_ROOT
        except Exception:
            return None
        sid = Path(self.notes_path).parent.name
        for p in (Path(APP_ROOT) / "config" / "states" / sid / "sheet_template.xlsx",
                  Path(APP_ROOT) / "config" / "sheet_template.xlsx"):
            if p.is_file():
                return p
        return None

    def _new_workbook(self):
        """-> (workbook, sheet, header row, header ids) for a sheet that does not exist yet."""
        tpl = self._template_file()
        if tpl:
            try:
                wb = load_workbook(tpl)
                for extra in wb.worksheets[1:]:
                    wb.remove(extra)
                ws = wb.worksheets[0]
                hdr_row, ids = self._find_header(ws)
                if ws.max_row > hdr_row:
                    ws.delete_rows(hdr_row + 1, ws.max_row - hdr_row)  # headers and formatting stay; no customers
                for n in [k for k in ws.row_dimensions if k > hdr_row]:
                    del ws.row_dimensions[n]
                return wb, ws, hdr_row, ids
            except Exception:
                pass                                             # unreadable template: plain blank sheet below
        wb = Workbook()
        ws = wb.active
        stem = self.path.stem
        ws.title = (stem[:-len(" working sheet")] if stem.endswith(" working sheet") else "Customers")[:31]
        ws.freeze_panes = "B2"
        return wb, ws, 1, []

    def create_blank(self):
        """An empty sheet with headers, so customers can be typed in without any import."""
        if not self.path.exists():
            self.save({})

    def _read_ws(self, ws, tab_name) -> list:
        """[(sheet row, consumer no, record)] of one sheet; records of the second tab carry _tab."""
        from . import values as V
        hdr_row, ids = self._find_header(ws)
        found = []
        for n, r in enumerate(ws.iter_rows(min_row=hdr_row + 1, values_only=True), start=hdr_row + 1):
            rec = {c: _cell_text(v) for c, v in zip(ids, r) if c}
            raw_key = r[ids.index("consumer_no")] if "consumer_no" in ids and len(r) > ids.index("consumer_no") else None
            if raw_key in (None, ""):
                continue
            try:
                cno = V.consumer_no(raw_key)
            except V.Unclear as e:
                cno = _cell_text(raw_key)
                rec[self.SHEET_PROBLEM] = f"sheet row {n}: {e}; type it as text"
            rec["consumer_no"] = cno
            if tab_name:
                rec["_tab"] = tab_name
            found.append((n, cno, rec))
        return found

    def load(self) -> dict:
        """Customers of the main tab, then (when the state has one) of the second tab. A customer of the
        second tab has _tab = the tab's name; save() writes each customer back to its own tab."""
        if not self.path.exists():
            return {}
        wb = load_workbook(self.path, read_only=True, data_only=True)
        try:
            main = self._read_ws(wb.worksheets[0], "")
            tab = self._read_ws(wb[self.tab], self.tab) if self.tab and self.tab in wb.sheetnames else []
        finally:
            wb.close()
        rows = {}
        for n, cno, rec in main:
            if cno in rows:
                rows[cno][self.SHEET_PROBLEM] = f"consumer number is on two rows of the working sheet (row {n} too)"
                continue
            rows[cno] = rec
        for n, cno, rec in tab:
            if cno in rows:      # never guess which one is right: the customer is stopped until it is on one tab only
                if rows[cno].get("_tab"):
                    rows[cno][self.SHEET_PROBLEM] = f"consumer number is on two rows of the {self.tab} tab (row {n} too)"
                else:
                    rows[cno][self.SHEET_PROBLEM] = (f"consumer number is on the main sheet and on the {self.tab} tab "
                                                     f"(row {n}); keep it on one of them")
                continue
            rows[cno] = rec
        notes = self._load_notes()
        for cno, rec in rows.items():
            rec.update(notes.get(cno, {}))     # older sheets may still hold these columns; notes win
            for c in self.columns + NOTE_COLUMNS:
                rec.setdefault(c, "")
        self._loaded = {cno: dict(rec) for cno, rec in rows.items()}
        return rows

    def ensure_tab(self):
        """Adds the second tab (with its headings) to an existing sheet that does not have it yet."""
        if not self.tab or not self.path.exists():
            return
        wb = load_workbook(self.path, read_only=True)
        try:
            has = self.tab in wb.sheetnames
        finally:
            wb.close()
        if not has:
            self.save(self.load())

    def _load_notes(self) -> dict:
        import json
        try:
            return json.loads(self.notes_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_notes(self, rows: dict):
        import json
        notes = self._load_notes()
        for cno, rec in rows.items():
            n = {c: rec[c] for c in NOTE_COLUMNS if rec.get(c)}
            if n:
                notes[cno] = n
            else:
                notes.pop(cno, None)
        self.notes_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.notes_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(notes, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.notes_path)

    def save(self, rows: dict):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with write_lock(self.path):              # one laptop at a time on a shared drive
            self._save(rows)

    def _apply(self, ws, ids, rows, wanted, hdr_row=1):
        """Writes the cells staff or the tool changed into one sheet of the workbook (never deletes anything)."""
        from openpyxl.styles import Font
        if wanted is None:                    # main tab: every column of the state, plus extra columns in the rows
            wanted = self.columns + sorted({c for r in rows.values() for c in r
                                            if c not in self.columns and c not in NOTE_COLUMNS
                                            and not c.startswith("_")})
        for c in wanted:                      # missing columns go at the end
            if c not in ids:
                ids.append(c)
                cell = ws.cell(row=hdr_row, column=len(ids), value=_label(c))
                cell.font = Font(bold=True)
                ws.column_dimensions[cell.column_letter].width = max(12, min(40, len(_label(c)) + 2))
        col = {c: i + 1 for i, c in enumerate(ids)}
        key_col = col["consumer_no"]
        where = {}
        for n in range(hdr_row + 1, ws.max_row + 1):
            v = ws.cell(row=n, column=key_col).value
            if v not in (None, ""):
                try:
                    from . import values as V
                    where.setdefault(V.consumer_no(v), n)
                except Exception:
                    where.setdefault(_cell_text(v), n)
        next_row = max(ws.max_row + 1, hdr_row + 1)
        loaded = getattr(self, "_loaded", {})
        for cno, rec in rows.items():
            n = where.get(cno)
            if n is None:
                n, next_row = next_row, next_row + 1
            before = loaded.get(cno) if where.get(cno) else None
            for c, v in rec.items():
                if c.startswith("_") or c not in col or c in NOTE_COLUMNS:
                    continue
                # Only values the tool changed since it read the sheet are written, so an
                # edit staff saved in Excel meanwhile is never put back to the old value.
                if before is not None and (before.get(c) or "") == (v or ""):
                    continue
                cell = ws.cell(row=n, column=col[c])
                if _cell_text(cell.value) != (v or ""):
                    cell.value = v if v != "" else None
                    if c == "consumer_no":
                        cell.number_format = "@"

    def _save(self, rows: dict):
        ensure_writable(self.path)
        if self.path.exists():
            wb = load_workbook(self.path)
            ws = wb.worksheets[0]
            hdr_row, ids = self._find_header(ws)
        else:
            wb, ws, hdr_row, ids = self._new_workbook()
        self._apply(ws, ids, {c: r for c, r in rows.items() if not r.get("_tab")}, None, hdr_row)
        if self.tab:                          # the second tab: made when missing, customers written back to it
            if self.tab in wb.sheetnames:
                tws = wb[self.tab]
                thdr_row, tids = self._find_header(tws)
            else:
                tws = wb.create_sheet(self.tab[:31])
                tws.freeze_panes = "B2"
                thdr_row, tids = 1, []
            self._apply(tws, tids, {c: r for c, r in rows.items() if r.get("_tab") == self.tab},
                        ["consumer_no"] + [c for c in self.tab_columns if c != "consumer_no"], thdr_row)
        tmp = self.path.with_name(self.path.stem + ".saving.xlsx")
        wb.save(tmp)
        if self.path.exists():
            shutil.copy2(self.path, self.path.with_name(self.path.stem + ".backup.xlsx"))
        try:
            os.replace(tmp, self.path)
        except PermissionError:
            tmp.unlink(missing_ok=True)
            raise StoreError(f"{self.path.name} is open in another program (Excel?). Close it and try again.")
        self._save_notes(rows)
        self._loaded = {cno: dict(rec) for cno, rec in rows.items()}


class UnassignedList:
    COLUMNS = ["consumer_no", "customer_name", "state_in_export", "source_file", "seen_on"]

    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> dict:
        return _read_xlsx(self.path, "consumer_no")

    def save(self, rows: dict):
        _write_xlsx(self.path, self.COLUMNS, rows)


class _CsvLog:
    COLUMNS = []

    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> list:
        if not self.path.exists():
            return []
        with open(self.path, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def append(self, entries: list):
        if not entries:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with write_lock(self.path):
            new = not self.path.exists()
            try:
                with open(self.path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=self.COLUMNS, extrasaction="ignore")
                    if new:
                        w.writeheader()
                    w.writerows(entries)
            except PermissionError:
                raise StoreError(f"{self.path.name} is open in another program (Excel?). Close it and try again.")


class DocRecord(_CsvLog):
    COLUMNS = ["consumer_no", "doc_id", "version", "pdf", "docx", "created_at", "created_by"]

    def __init__(self, data_dir: Path):
        super().__init__(Path(data_dir) / "documents_created.csv")

    def by_customer(self) -> dict:
        """{consumer_no: {doc_id: [entry, ...] sorted by version}}"""
        out = {}
        for e in self.load():
            out.setdefault(e["consumer_no"], {}).setdefault(e["doc_id"], []).append(e)
        for docs in out.values():
            for lst in docs.values():
                lst.sort(key=lambda e: int(e["version"] or 1))
        return out

    def add(self, consumer_no, doc_id, version, pdf, docx):
        self.append([{"consumer_no": consumer_no, "doc_id": doc_id, "version": version,
                      "pdf": str(pdf or ""), "docx": str(docx or ""),
                      "created_at": now_text(), "created_by": getpass.getuser()}])


class ExceptionList(_CsvLog):
    COLUMNS = ["when", "consumer_no", "customer_name", "stage", "reason"]

    def __init__(self, data_dir: Path):
        super().__init__(Path(data_dir) / "exceptions.csv")

    def add(self, consumer_no, name, stage, reason):
        self.append([{"when": now_text(), "consumer_no": consumer_no, "customer_name": name,
                      "stage": stage, "reason": reason}])


class ServiceChanges:
    """Values the EB PDF (the master) replaced in the customer sheet: kept so staff can see them. Nothing is lost:
    every entry has the old value. seen=False until staff close the alert."""

    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "service_changes.json"

    def _load(self) -> list:
        import json
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _save(self, items: list):
        import json
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, entries: list):
        if not entries:
            return
        user = getpass.getuser()
        stamp = now_text()
        items = self._load()
        items += [{"time": stamp, "user": user, "seen": False, **e} for e in entries]
        self._save(items[-2000:])

    def pending(self) -> list:
        return [e for e in self._load() if not e.get("seen")]

    def ack(self):
        items = self._load()
        for e in items:
            e["seen"] = True
        self._save(items)
