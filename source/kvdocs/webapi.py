"""Bridge between the HTML window (kvdocs/webui) and the tool's engine.

Every method is called from the page's JavaScript (pywebview js_api) and returns plain data
(dicts, lists, strings). The engine itself (checks, generate, eb, library, sld, invoice, store)
is used exactly as before; nothing here changes how documents are made.
"""
import base64
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from .config import sheet_field_ids, open_sheet
from . import checks, dashboard, eb, generate, library, settings_sync, sld, watch, zoho
from .config import APP_ROOT, AppConfig, expiry_date
from .logs import StateLog
from .mapping import load_profiles
from .store import DocRecord, ExceptionList, ServiceChanges, StoreError, UnassignedList, WorkingSheet

IMAGE_TYPES = {".png", ".jpg", ".jpeg"}


def _short_path(text):
    return re.sub(r"[A-Za-z]:\\\S*\\([^\\\s]+)\\?$", lambda m: f"the '{m.group(1)}' folder", text or "")


def _fmt_time(ts):
    return dt.datetime.fromtimestamp(ts).strftime("%d-%m-%Y %H:%M")


def _result_text(r):
    head = f"{r.customer_name or '?'} ({r.consumer_no}): "
    if r.problems:
        return head + "NOTHING CREATED - " + "; ".join(r.problems)
    n = len(r.created) + len(r.copied)
    lines = [head + (f"{n} created in {r.folder}" if n else "nothing new")]
    lines += ["   NOT MADE - " + s for s in r.not_made]
    lines += ["   WARNING - " + s for s in getattr(r, "warnings", [])]
    lines += ["   " + s for s in r.skipped]
    return "\n".join(lines)


def newest_first(rows: dict):
    """Return customers in reverse sheet order (newest/last added first)."""
    return reversed(list(rows.items()))


class StateModel:
    """One state's customers, as the table shows them. Read again by refresh()."""

    def __init__(self, cfg, sid):
        self._cfg, self.sid = cfg, sid
        self.state = cfg.states[sid]
        self.rows, self.evals, self.made = {}, {}, {}
        self.eb_unread, self.note = [], ""

    def refresh(self):
        st, cfg = self.state, self._cfg
        self.note = ""
        sheet = open_sheet(cfg, st)
        try:
            sheet.create_blank()
            sheet.ensure_tab()               # adds the second tab (e.g. Warranty Card) to an older sheet
        except Exception:
            pass
        try:
            self.eb_unread = eb.sync(cfg, st)
        except StoreError:
            self.note = "The customer sheet is open in Excel: EB values are saved after you close it"
        except Exception as e:
            self.note = f"Could not read the EB folder: {e}"
        try:                                   # values the PDFs can give are filled before Start
            from . import invoice, post_kseb
            invoice.sync_sheet_values(self._cfg, st)
            post_kseb.sync_sheet(self._cfg, st)
        except StoreError:
            self.note = self.note or "The customer sheet is open in Excel: invoice and commissioning date are filled after you close it"
        except Exception as e:
            self.note = self.note or f"Could not read the invoice or post-installation bills: {e}"
        try:
            rows = sheet.load()
            made = DocRecord(st.data_dir).by_customer()
        except Exception as e:
            self.note = f"Cannot read the customer sheet: {e}"
            return
        self.rows, self.made = rows, made
        index = checks.SerialIndex(rows, st)
        self.evals = {c: checks.evaluate(r, st, cfg, index, st.catalog) for c, r in rows.items()}

    def docs_text(self, cno):
        parts, row, made = [], self.rows.get(cno, {}), self.made.get(cno, {})
        for d in self.state.catalog:
            keys = [k for k in made if k == d.id or k.startswith(d.id + ":")]
            if not keys:
                continue
            last = made[keys[-1]][-1]
            t = f"{d.id} v{last['version']}" + (f" x{len(keys)}" if d.for_each else "")
            if last.get("pdf") and not Path(last["pdf"]).exists():
                t += " (file missing)"
            elif row.get("last_changed", "") > last.get("created_at", ""):
                t += " (data changed since)"
            parts.append(t)
        return ", ".join(parts)

    def ticked(self, ids):
        return [d for d in self.state.catalog if d.id in (ids or [])]


class Api:
    def __init__(self, root=None):
        self._root = Path(root or APP_ROOT)
        self._cfg = AppConfig(self._root)
        self._models = {}
        self._jobs = {}
        self._lock = threading.RLock()
        self._window = None                       # set by the launcher (for file dialogs)
        self._cfp = watch.config_fp(self._cfg)
        self._dfp = {}
        self._start_sync()

    # ------------------------------------------------------------ helpers
    def _m(self, sid):
        with self._lock:
            if sid not in self._models:
                m = StateModel(self._cfg, sid)
                m.refresh()
                self._models[sid] = m
                self._dfp[sid] = watch.data_fp(m.state)
            return self._models[sid]

    def _ui_file(self):
        return self._root / "data" / "ui_settings.json"

    def _dialog(self, kind, **kw):
        import webview
        kinds = {"open": webview.FileDialog.OPEN, "folder": webview.FileDialog.FOLDER,
                 "save": webview.FileDialog.SAVE}
        res = self._window.create_file_dialog(kinds[kind], **kw) if self._window else None
        if not res:
            return None
        return res if isinstance(res, str) else res[0]

    # ------------------------------------------------------------ start-up and look
    def init(self):
        try:
            mode = json.loads(self._ui_file().read_text(encoding="utf-8")).get("mode", "light")
        except (OSError, ValueError):
            mode = "light"
        return {"states": [{"id": s, "label": st.label} for s, st in self._cfg.states.items()],
                "mode": mode, "logo": self.logo(), "today": f"{dt.date.today():%d-%m-%Y}"}

    def logo(self):
        base = Path(getattr(sys, "_MEIPASS", APP_ROOT)) / "assets" / "kathirvault_logo.png"
        try:
            return "data:image/png;base64," + base64.b64encode(base.read_bytes()).decode()
        except OSError:
            return ""

    def set_mode(self, mode):
        try:
            self._ui_file().parent.mkdir(parents=True, exist_ok=True)
            self._ui_file().write_text(json.dumps({"mode": mode}), encoding="utf-8")
        except OSError:
            pass
        return True

    # ------------------------------------------------------------ customers
    def documents(self, sid):
        st = self._cfg.states[sid]
        out = []
        for d in st.catalog:
            out.append({"id": d.id, "name": d.name, "default_on": bool(d.default_on and not d.error),
                        "error": _short_path(d.error), "warning": d.warning, "notes": d.notes,
                        "ignored": d.ignored, "folder": str(d.folder or "")})
        fixed = [n.replace("{consumer_no}-", "") for _, n in st.fixed_docs]
        return {"docs": out, "fixed": fixed}

    @staticmethod
    def _is_done(m, cno, ev, ticked):
        """Done = every ticked recorded document (Word templates, invoice, geotag) is made and its PDF still
        exists. Fixed, SLD and library files are copies and are not recorded, so they do not count."""
        if not ev or ev["base"]:
            return False
        made, need = m.made.get(cno, {}), 0
        for d in ticked:
            if ev["docs"].get(d.id) is None or d.kind in ("fixed", "sld", "library"):
                continue
            if d.kind == "eb_pdf":                 # Service Details: copied, not recorded -> look in the folder
                if m.rows.get(cno, {}).get("eb_status") == "no EB PDF":
                    continue                       # nothing to copy: does not block Done
                if not dashboard.service_copy_made(m.state, ev["ctx"], d):
                    return False
                need += 1
                continue
            keys = [k for k in made if k == d.id or k.startswith(d.id + ":")]
            if not keys:
                return False
            last = made[keys[-1]][-1]
            if last.get("pdf") and not Path(last["pdf"]).exists():
                return False
            need += 1
        return need > 0

    def customers(self, sid, ticked_ids, only="All", q="", tab="main", page=1, page_size=200):
        m = self._m(sid)
        tabcfg = m.state.second_tab or {}
        tab = "warranty" if tab == "warranty" and tabcfg else "main"
        mine = {c: r for c, r in m.rows.items() if bool(r.get("_tab")) == (tab == "warranty")}   # never mixed
        counts = {"main": sum(1 for r in m.rows.values() if not r.get("_tab")),
                  "warranty": sum(1 for r in m.rows.values() if r.get("_tab"))}
        ticked = m.ticked(ticked_ids)
        ready = dashboard.ready_customers(mine, m.evals, m.made, ticked, m.state) if only == "Ready to make" else set()
        q = (q or "").strip().lower()
        matched = []
        for cno, row in newest_first(mine):
            ev = m.evals.get(cno)
            if not ev:
                continue
            status = checks.status_text(ev, ticked)
            docs = m.docs_text(cno)
            done = status == "OK" and self._is_done(m, cno, ev, ticked)   # a problem always wins over Done
            if q and q not in cno.lower() and q not in row.get("customer_name", "").lower():
                continue
            if (only == "OK only" and status != "OK") or (only == "With problems" and status == "OK") \
                    or (only == "No documents yet" and docs) or (only == "Ready to make" and cno not in ready) \
                    or (only == "Done" and not done) or (only == "Not done yet" and done):
                continue
            matched.append((cno, row, ev, status, docs, done))
        ps = max(1, int(page_size or 200))
        total_match = len(matched)
        pages = max(1, (total_match + ps - 1) // ps)
        page = max(1, min(int(page or 1), pages))
        start = (page - 1) * ps
        rows = []
        for cno, row, ev, status, docs, done in matched[start:start + ps]:
            kind = "ok" if status == "OK" else "part" if status.startswith(checks.PARTLY) else "bad"
            ctx = ev["ctx"]
            if kind == "ok" and done:
                full = "DONE: every ticked document is already made.\nTo make v2, v3 ... switch on the new-copy option."
            elif kind == "ok":
                full = "OK, ready to create documents."
            elif kind == "part":
                full = "The other documents will be made, but NOT these:\n" + "\n".join(
                    "• " + p for p in status[len(checks.PARTLY):].split(" | "))
            else:
                full = "STOPPED, nothing will be made:\n" + "\n".join("• " + p for p in status.split(" | "))
            if ev.get("warnings"):
                full += "\n\nNote (still made):\n" + "\n".join("• " + w for w in ev["warnings"])
            rows.append({"cno": cno, "name": ctx.get("customer_name") or row.get("customer_name", ""),
                         "kw": str(ctx.get("capacity_kw") or ""), "circle": ctx.get("circle") or "",
                         "section": ctx.get("section") or "", "status": status, "kind": kind,
                         "full": full, "docs": docs, "done": done,
                         "eb_missing": bool(m.state.service_tool and row.get("eb_status") == "no EB PDF")})
        return {"rows": rows, "total": len(mine), "matching": total_match, "page": page, "pages": pages,
                "note": m.note, "tab": tab, "counts": counts,
                "tab_name": tabcfg.get("name", ""), "tab_doc": tabcfg.get("doc", ""),
                "tab_doc_ready": bool(tabcfg and m.state.doc(tabcfg.get("doc", ""))),
                "eb_unread": m.eb_unread, "label": m.state.label, "service": self._service_block(m, tab)}

    def _service_block(self, m, tab):
        """For states with the service details tool: how many customers of the main list have no service PDF."""
        st = m.state
        if not st.service_tool:
            return {"on": False}
        missing = [c for c, r in m.rows.items() if not r.get("_tab") and r.get("eb_status") == "no EB PDF"]
        return {"on": True, "missing": len(missing), "tool_ok": self._cfg.service_tool_path(st.id).is_file(),
                "require_eb_pdf": bool(getattr(st, "require_eb_pdf", True))}

    # ------------------------------------------------------------ service details tool (separate program)
    def service_tool_info(self, sid):
        st = self._cfg.states[sid]
        p = self._cfg.service_tool_path(sid)
        return {"on": bool(st.service_tool), "path": str(p), "exists": p.is_file(),
                "out": str(st.eb_pdf_dir or ""), "require_eb_pdf": bool(getattr(st, "require_eb_pdf", True))}

    def set_require_eb_pdf(self, sid, enabled):
        p = self._state_dir(sid) / "state.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        data["require_eb_pdf"] = bool(enabled)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
        self.poll_changes()
        self._sync_soon()
        return {"ok": True, "require_eb_pdf": bool(enabled)}

    def set_service_tool(self, sid):
        f = self._dialog("open", file_types=("Service details tool (*.bat;*.exe;*.cmd)",))
        if not f:
            return {"ok": False}
        self._cfg.set_service_tool_path(sid, f)
        return {"ok": True, "path": f}

    def service_missing(self, sid, cnos=None, doc_ids=None):
        """Consumer numbers (main list) with no readable service details PDF; only those of cnos when given.
        When doc_ids is given, returns [] if none of the selected documents require EB-derived fields."""
        m = self._m(sid)
        if not m.state.service_tool:
            return []
        if doc_ids is not None and not getattr(m.state, "require_eb_pdf", True):
            return []
        if doc_ids is not None and not any(checks.needs_eb_pdf(m.state.doc(d), m.state, self._cfg) for d in doc_ids):
            return []
        want = set(cnos) if cnos is not None else None
        return [c for c, r in m.rows.items() if not r.get("_tab") and r.get("eb_status") == "no EB PDF"
                and (want is None or c in want)]

    # The service details tool is a separate program with a small server on this PC (127.0.0.1:8771). KathirVault
    # talks to it the way the tool's own page does: /api/state (progress, login captcha) and /api/login.
    SVC_URL = "http://127.0.0.1:8771/"

    def _svc(self, path, body=None, timeout=4):
        """GET (body None) or POST to the service tool; None when it is not running."""
        import urllib.request
        import urllib.error
        req = urllib.request.Request(self.SVC_URL + path, method="GET" if body is None else "POST",
                                     data=None if body is None else json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json", "Origin": self.SVC_URL.rstrip("/")})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read().decode("utf-8") or "{}")
            except ValueError:
                return {"error": f"HTTP {e.code}"}
        except (OSError, ValueError):
            return None

    @staticmethod
    def _svc_command(tool, args):
        """Command line for the tool: its exe directly; for the Python starter (.bat), python on its script, so no
        console or 'pause' is left behind."""
        script = tool.parent / "app" / "tneb_web.py"
        if tool.suffix.lower() in (".bat", ".cmd") and script.is_file():
            return ["python", str(script)] + args
        if tool.suffix.lower() in (".bat", ".cmd"):
            return ["cmd", "/c", str(tool)] + args
        return [str(tool)] + args

    def fetch_service_details(self, sid, cnos):
        """Starts the service details tool hidden with exactly these customers, saving into this state's EB folder.
        The run starts at once; the login (user id, password, captcha) is asked in KathirVault (service_login).
        When the tool is already open (staff opened it), the numbers are handed to it instead."""
        import subprocess
        st = self._cfg.states[sid]
        nums = [c for c in dict.fromkeys(cnos or []) if re.fullmatch(r"\d{11,12}", str(c))]
        tool = self._cfg.service_tool_path(sid)
        if not st.service_tool:
            return {"ok": False, "error": "This state has no service details tool."}
        if not nums:
            return {"ok": False, "error": "No consumer numbers to fetch."}
        if not tool.is_file():
            return {"ok": False, "error": f"Service details tool not found:\n{tool}\nChoose it in Settings and help."}
        out = Path(st.eb_pdf_dir)
        out.mkdir(parents=True, exist_ok=True)
        status = out / "_fetch_status.json"
        try:
            status.unlink()
        except OSError:
            pass
        state = self._svc("api/state")
        if state is not None:                                   # already open: give it the numbers
            if state.get("running"):
                return {"ok": False, "error": "The service details tool is busy with another run. Wait for it to finish."}
            r = self._svc("api/start", {"numbers": "\n".join(nums), "out": str(out), "overwrite": False}, timeout=10)
            if not r or r.get("error"):
                return {"ok": False, "error": f"The service details tool did not accept the numbers: {(r or {}).get('error', 'no answer')}"}
            hidden = False
            log_from = int(state.get("log_total") or 0)           # only this run's lines
        else:
            log_from = 0
            try:
                subprocess.Popen(self._svc_command(tool, ["--numbers", ",".join(nums), "--out", str(out), "--hidden"]),
                                 cwd=str(tool.parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError as e:
                return {"ok": False, "error": f"Could not start the tool: {e}"}
            hidden = True
        self._fetch = getattr(self, "_fetch", {})
        self._fetch[sid] = {"nums": nums, "started": time.time(), "out": str(out), "hidden": hidden, "seen": False,
                            "log_from": log_from, "lines": []}
        StateLog(st.data_dir).write(f"service details tool started for {len(nums)} customer(s): {', '.join(nums)}")
        return {"ok": True, "n": len(nums)}

    def fetch_status(self, sid):
        """How far the last fetch is: arrived (PDF in the folder), the login box (captcha) or a question from the
        tool, failed numbers with the reason, and done (all arrived, the run ended, or the tool is gone)."""
        f = getattr(self, "_fetch", {}).get(sid)
        if not f:
            return {"known": False, "done": True, "arrived": 0, "total": 0, "failed": [], "waited": 0, "missing": []}
        st = self._cfg.states[sid]
        index, _ = eb.scan_folder(st)
        arrived = [n for n in f["nums"] if n in index]
        waited = int(time.time() - f["started"])
        reasons, finished, end_reason = {}, False, ""
        try:
            s = json.loads((Path(f["out"]) / "_fetch_status.json").read_text(encoding="utf-8"))
            if s.get("time", 0) >= f["started"] - 1:
                finished, end_reason = bool(s.get("finished")), s.get("reason", "")
                reasons.update({n: e for n, e in (s.get("errors") or {}).items() if e})
        except (OSError, ValueError):
            pass
        state = self._svc(f"api/state?log_from={f['log_from']}", timeout=3)
        login = ask = None
        if state is not None:
            f["seen"] = True
            new = [x.get("message", "") for x in state.get("log", []) if int(x.get("id", -1)) >= f["log_from"]]
            if new:                                # the tool's activity log, copied into KathirVault's log
                slog = StateLog(st.data_dir)
                for line in new:
                    slog.write(f"service tool: {line}")
                f["lines"] = (f["lines"] + new)[-8:]
            f["log_from"] = max(f["log_from"], int(state.get("log_total") or 0))
            login, ask = state.get("login"), state.get("ask")
            end_reason = end_reason or state.get("end_reason", "")
            for j in state.get("jobs", []):
                if j.get("number") in f["nums"] and j.get("last_error"):
                    reasons.setdefault(j["number"], j["last_error"])
        gone = state is None and (f["seen"] or waited > 60)     # the tool closed (or never came up)
        missing = [n for n in f["nums"] if n not in arrived]
        done = not missing or finished or gone
        if done and missing and not end_reason:
            end_reason = "the tool closed before it finished" if gone and not finished else ""
        failed = [{"cno": n, "reason": reasons.get(n) or end_reason or "not saved"} for n in missing] if done else []
        return {"known": True, "done": done, "arrived": len(arrived), "total": len(f["nums"]), "failed": failed,
                "waited": waited, "missing": missing, "login": login, "ask": ask, "reason": end_reason,
                "lines": f["lines"]}

    def service_login(self, sid, user, password, captcha):
        """Passes the TNPDCL login typed in KathirVault to the tool once (not saved anywhere)."""
        r = self._svc("api/login", {"user": user, "password": password, "captcha": captcha})
        return {"ok": bool(r and r.get("ok")), "error": (r or {}).get("error", "" if r else "The tool is not answering.")}

    def service_new_captcha(self, sid):
        r = self._svc("api/login", {"reload": True})
        return {"ok": bool(r and r.get("ok"))}

    def service_continue(self, sid):
        r = self._svc("api/continue", {})
        return {"ok": bool(r and r.get("ok"))}

    def service_stop(self, sid):
        r = self._svc("api/stop", {})
        return {"ok": bool(r and r.get("ok"))}

    def open_service_tool_page(self, sid, cnos):
        """Backup: the tool's own page, filled with these numbers and the EB folder; staff carry on there."""
        import subprocess
        import webbrowser
        st = self._cfg.states[sid]
        tool = self._cfg.service_tool_path(sid)
        if self._svc("api/state") is not None:
            webbrowser.open(self.SVC_URL)
            return {"ok": True}
        if not tool.is_file():
            return {"ok": False, "error": f"Service details tool not found:\n{tool}"}
        nums = [c for c in dict.fromkeys(cnos or []) if re.fullmatch(r"\d{11,12}", str(c))]
        args = (["--numbers", ",".join(nums)] if nums else []) + ["--out", str(st.eb_pdf_dir)]
        try:
            subprocess.Popen(self._svc_command(tool, args), cwd=str(tool.parent),
                             creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        except OSError as e:
            return {"ok": False, "error": f"Could not start the tool: {e}"}
        return {"ok": True}

    # ------------------------------------------------------------ values the service PDF replaced
    def service_changes(self, sid):
        st = self._cfg.states[sid]
        return {"items": ServiceChanges(st.data_dir).pending() if st.master == "document" else []}

    def ack_service_changes(self, sid):
        ServiceChanges(self._cfg.states[sid].data_dir).ack()
        return {"ok": True}

    def details(self, sid, cno):
        m = self._m(sid)
        row, ev = m.rows.get(cno, {}), m.evals.get(cno)
        own = set(sheet_field_ids(self._cfg, m.state))
        fields = [(f.label, row.get(f.id, "")) for f in self._cfg.fields if f.id in own]
        fields += [(k, row.get(k, "")) for k in ("circle", "section", "eb_status", "eb_note", "gps_note",
                                                  "first_imported", "last_changed", "last_import_file")]
        made = [{"doc": d, "version": e["version"], "when": e["created_at"], "pdf": e.get("pdf", "")}
                for d, entries in m.made.get(cno, {}).items() for e in entries]
        master = eb.master_fields(m.state)           # Tamil Nadu: name, address, circle ... come from the PDF
        keys = master + [k for k in eb.read_fields(m.state) if k not in master]
        pdf_vals = {}
        if master:                                   # what the PDF itself says, shown next to each box
            hits = eb.scan_folder(m.state)[0].get(cno) or []
            if hits:
                v = hits[0][1]
                pdf_vals = {k: (v.get(eb.MASTER_KEY.get(k, k)) or "") for k in keys}
        return {"cno": cno, "name": row.get("customer_name", ""), "eb_name": row.get("eb_name") or "",
                "eb_file": row.get("eb_file") or "", "eb_status": row.get("eb_status") or "",
                "eb": {k: row.get(k, "") for k in keys}, "eb_pdf": pdf_vals, "master": bool(master),
                "status": checks.status_text(ev, m.state.catalog) if ev else "",
                "fields": fields, "made": made}

    def confirm_eb(self, sid, cno, values):
        vals = {k: str(v).strip() for k, v in (values or {}).items()}
        need = ("customer_name", "section", "tariff_category", "phase", "supply_voltage", "connected_load_w")
        empty = [k for k, v in vals.items() if not v and k in need]      # address / circle may be blank
        if empty:
            return {"ok": False, "error": "Please fill: " + ", ".join(empty)}
        m = self._m(sid)
        try:
            eb.confirm(self._cfg, m.state, cno, vals)
        except StoreError as e:
            return {"ok": False, "error": str(e)}
        self.reload_data(sid)
        return {"ok": True}

    def unconfirm_eb(self, sid, cno):
        """Undo Confirm: the service details PDF is used again for this customer (next read replaces the values)."""
        m = self._m(sid)
        try:
            eb.unconfirm(self._cfg, m.state, cno)
        except StoreError as e:
            return {"ok": False, "error": str(e)}
        self.reload_data(sid)
        return {"ok": True}

    def open_eb_pdf(self, sid, cno):
        m = self._m(sid)
        f = m.rows.get(cno, {}).get("eb_file", "")
        p = Path(m.state.eb_pdf_dir or "") / f
        return self.open_path(str(p)) if f and p.is_file() else {"ok": False, "error": "No EB PDF found for this customer."}

    def reload_data(self, sid):
        with self._lock:
            m = self._m(sid)
            m.refresh()
            self._dfp[sid] = watch.data_fp(m.state)
        return True

    # ------------------------------------------------------------ making documents
    def start(self, sid, cnos, doc_ids, new_version):
        if any(not j["done"] for j in self._jobs.values()):
            return {"ok": False, "error": "Documents are already being made. Wait until that run finishes."}
        jid = uuid.uuid4().hex
        job = {"done": False, "i": 0, "n": len(cnos), "lines": [], "error": "", "ask": None}
        self._jobs[jid] = job
        self._asks = getattr(self, "_asks", {})
        self._asks[jid] = {"event": threading.Event(), "answer": False}      # not sent to the page

        def confirm_invoice_serials(cno, customer_name, sheet_s, found_s, missing_s):
            """Called by the run: shows a question in the page and waits (at most 15 minutes = No)."""
            slot = self._asks[jid]
            slot["event"].clear()
            slot["answer"] = False
            job["ask"] = {"cno": cno, "name": customer_name, "sheet": list(sheet_s), "found": list(found_s),
                          "missing": list(missing_s)}
            slot["event"].wait(timeout=900)
            job["ask"] = None
            return bool(slot["answer"])

        def progress(i, n, r):
            job["i"] = i
            job["lines"].append(_result_text(r))

        def work():
            try:
                generate.run_batch(self._cfg, sid, list(cnos), list(doc_ids), bool(new_version), progress=progress,
                                   confirm_invoice_serials=confirm_invoice_serials)
            except Exception as e:
                job["error"] = str(e)
            finally:
                job["done"] = True
                try:
                    self.reload_data(sid)
                except Exception:
                    pass
        threading.Thread(target=work, daemon=True).start()
        return {"ok": True, "job": jid}

    def answer_ask(self, jid, yes):
        """The page's answer to the invoice serial question of a running job."""
        slot = getattr(self, "_asks", {}).get(jid)
        if slot:
            slot["answer"] = bool(yes)
            slot["event"].set()
        return True

    def job(self, jid):
        return self._jobs.get(jid, {"done": True, "i": 0, "n": 0, "lines": [], "error": "unknown run"})

    def wc_choose_file(self, sid):
        f = self._dialog("open", file_types=("Excel (*.xlsx;*.xlsm)",))
        if not f:
            return {"ok": False}
        from . import warranty_excel
        try:
            info = warranty_excel.inspect_file(self._cfg.states[sid], f)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "info": info}

    def wc_inspect_file(self, sid, path, sheet_name=None, header_row=None):
        from . import warranty_excel
        try:
            info = warranty_excel.inspect_file(self._cfg.states[sid], path, sheet_name, header_row)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "info": info}

    def wc_load_page(self, path, sheet_name, header_row, mapping, page=1, query=""):
        from . import warranty_excel
        try:
            data = warranty_excel.load_page(path, sheet_name, int(header_row or 1), mapping or {}, int(page or 1), 200, query or "")
        except Exception as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "data": data}

    def wc_generate(self, sid, path, sheet_name, header_row, mapping, headers, cnos):
        if any(not j["done"] for j in self._jobs.values()):
            return {"ok": False, "error": "Documents are already being made. Wait until that run finishes."}
        from . import warranty_excel
        try:
            warranty_excel.save_mapping(self._cfg.states[sid], headers or [], mapping or {})
        except Exception:
            pass
        jid = uuid.uuid4().hex
        job = {"done": False, "i": 0, "n": len(cnos), "lines": [], "error": "", "ask": None}
        self._jobs[jid] = job

        def progress(i, n, r):
            job["i"] = i
            job["lines"].append(_result_text(r))

        def work():
            try:
                warranty_excel.generate_selected(self._cfg, sid, path, sheet_name, int(header_row or 1),
                                                 mapping or {}, list(cnos), progress=progress)
            except Exception as e:
                job["error"] = str(e)
            finally:
                job["done"] = True
        threading.Thread(target=work, daemon=True).start()
        return {"ok": True, "job": jid}

    def busy(self):
        return any(not j["done"] for j in self._jobs.values())

    # ------------------------------------------------------------ shared settings folder (settings_sync.py)
    def _start_sync(self):
        self._sync = settings_sync.Runner(settings_sync.from_config(self._cfg), paused=self.busy).start()

    def _sync_soon(self):
        s = getattr(self, "_sync", None)
        if s is not None:
            s.soon()

    def settings_sync_status(self):
        s = getattr(self, "_sync", None)
        last = dict(s.sync.last) if s else {"on": False, "folder": ""}
        last["changes"] = s.sync.changes(10) if s and s.sync.shared else []
        last["help"] = "Set the folder in config\\app.json: \"shared_settings\" (empty = off)."
        return last

    def settings_sync_now(self):
        s = getattr(self, "_sync", None)
        if s is None or not s.sync.shared:
            return {"ok": False, "error": "No shared settings folder is set (shared_settings in config\\app.json)."}
        res = s.run_now()
        self.poll_changes()                            # use what came in straight away
        return {"ok": res.get("ok", False), "error": res.get("error", ""), "status": self.settings_sync_status()}

    # ------------------------------------------------------------ dashboard
    def dashboard(self, sid, ticked_ids):
        m = self._m(sid)
        main = {c: r for c, r in m.rows.items() if not r.get("_tab")}      # the second tab is not on the dashboard
        s = dashboard.summary(main, m.evals, {c: v for c, v in m.made.items() if c in main}, m.state.catalog,
                              m.ticked(ticked_ids), state=m.state)
        worst, rank = {}, {"ok": 0, "warn": 1, "error": 2}
        for name, text, level in s["library"]:
            short = text if level == "error" else "ready" if level == "ok" else "check files"
            if name not in worst or rank[level] > rank[worst[name][1]]:
                worst[name] = (short, level)
        return {"label": m.state.label, "ready": s["ready"], "made_week": s["made_week"], "alerts": s["alerts"],
                "attention": [{"cno": c, "name": n, "kind": k, "reason": r} for c, n, k, r in s["attention"]],
                "library": [{"name": n.split(" (")[0], "text": t, "level": lv} for n, (t, lv) in worst.items()],
                "folders": [{"key": f["key"], "name": f["title"], "status": f["status"], "level": f["level"]}
                            for f in self.folders(sid)["items"] if f["key"] != "data_dir"],
                "per_day": [{"day": f"{d:%a %d}", "n": n} for d, n in s["per_day"]]}

    # ------------------------------------------------------------ files and folders
    _FOLDERS = [("sheet_file", "Customer sheet", "Excel, filled by hand or by Import"),
               ("eb_pdf_dir", "EB PDFs", "KSEB bills, one folder for all customers"),
               ("invoice_pdf_dir", "Sales invoice PDFs", "Loan customers' invoices"),
               ("geotag_dir", "Geotag photos", "One subfolder per customer, named with the consumer no"),
               ("post_kseb_dir", "Post-installation KSEB bills", "Used only when the Sheet commissioning date is blank"),
               ("output_dir", "Save documents in", "One folder per customer is made here"),
               ("data_dir", "Tool's own files", "Record of documents made, log, exceptions")]

    def folders(self, sid):
        st = self._cfg.states[sid]
        items = []
        for key, title, sub in self._FOLDERS:
            if key == "post_kseb_dir" and getattr(st, "post_bill", "kseb") != "kseb":
                continue                     # e.g. Tamil Nadu: no post-installation KSEB bill
            if key == "eb_pdf_dir" and getattr(st, "eb_reader", "kseb") == "tneb":
                sub = "TNEB service details (saved as PDF), one folder for all customers"
            if key == "sheet_file":
                p = st.sheet_path()
                if p.exists():
                    try:
                        rows_ = open_sheet(self._cfg, st).load()
                        n = sum(1 for r in rows_.values() if not r.get("_tab"))
                        n2 = len(rows_) - n
                        status = f"ready ({n} customers)" + (f" + {n2} on the {st.second_tab['name']} tab" if n2 else "")
                    except Exception:
                        status = "cannot read (open in Excel?)"
                else:
                    status = "will be created"
            else:
                p = getattr(st, key)
                if not p:
                    status = "not chosen"
                elif not Path(p).is_dir():
                    status = "folder not found" if key in ("eb_pdf_dir", "invoice_pdf_dir", "geotag_dir", "post_kseb_dir") \
                        else "will be created"
                elif key == "geotag_dir":
                    status = f"ready ({sum(1 for f in Path(p).iterdir() if f.is_dir())} customer folders)"
                elif key in ("eb_pdf_dir", "invoice_pdf_dir", "post_kseb_dir"):
                    pdfs = Path(p).rglob("*.pdf") if key == "post_kseb_dir" else Path(p).glob("*.pdf")
                    status = f"ready ({sum(1 for f in pdfs)} PDFs)"
                else:
                    status = "ready"
            level = "error" if any(w in status for w in ("not chosen", "not found", "cannot read")) \
                else "warn" if "will be created" in status else "ok"
            items.append({"key": key, "title": title, "sub": sub, "path": str(p or ""), "status": status,
                          "level": level})
        return {"label": st.label, "items": items, "signature": self.signature()}

    def choose_folder(self, sid, key):
        st = self._cfg.states[sid]
        if key == "sheet_file":
            cur = st.sheet_path()
            f = self._dialog("save", directory=str(cur.parent), save_filename=cur.name,
                             file_types=("Excel (*.xlsx)",))
        else:
            f = self._dialog("folder", directory=str(getattr(st, key) or ""))
        if not f:
            return {"ok": False}
        self._cfg.set_state_path(sid, key, f)
        self._cfp = watch.config_fp(self._cfg)           # our own save: no reload needed
        self.reload_data(sid)
        return {"ok": True}

    def open_path(self, path):
        p = Path(path or "")
        if path and p.exists():
            os.startfile(str(p))
            return {"ok": True}
        return {"ok": False, "error": f"Does not exist yet:\n{path}"}

    def open_key(self, sid, key):
        st = self._cfg.states[sid]
        return self.open_path(str(st.sheet_path() if key == "sheet_file" else getattr(st, key) or ""))

    # ------------------------------------------------------------ signature
    def signature(self):
        d = Path(self._cfg.signature_dir)
        imgs = [p for p in d.glob("*") if p.suffix.lower() in IMAGE_TYPES] if d.is_dir() else []
        out = {"folder": str(d), "count": len(imgs), "file": "", "image": "", "problem": ""}
        if not imgs:
            out["problem"] = "No signature image: sales invoices cannot be signed."
        elif len(imgs) > 1:
            out["problem"] = "More than one image in the signature folder: keep only one."
        if imgs:
            p = imgs[0]
            mime = "png" if p.suffix.lower() == ".png" else "jpeg"
            out["file"] = p.name
            out["image"] = f"data:image/{mime};base64," + base64.b64encode(p.read_bytes()).decode()
        return out

    def replace_signature(self):
        f = self._dialog("open", file_types=("Images (*.png;*.jpg;*.jpeg)",))
        if not f:
            return {"ok": False}
        src = Path(f)
        if src.suffix.lower() not in IMAGE_TYPES:
            return {"ok": False, "error": "Choose a png or jpg image."}
        d = Path(self._cfg.signature_dir)
        d.mkdir(parents=True, exist_ok=True)
        old = d / "old"
        for p in d.glob("*"):                          # earlier signer kept, never deleted
            if p.is_file() and p.suffix.lower() in IMAGE_TYPES:
                old.mkdir(exist_ok=True)
                shutil.move(str(p), str(old / f"{dt.datetime.now():%Y%m%d-%H%M%S}-{p.name}"))
        shutil.copyfile(src, d / ("signature" + src.suffix.lower()))
        self._sync_soon()
        return {"ok": True, "signature": self.signature()}

    # ------------------------------------------------------------ libraries
    def libraries(self, sid):
        st = self._cfg.states[sid]
        out = []
        for d in st.catalog:
            if d.kind not in ("sld", "library", "fixed"):
                continue
            folder = d.folder or (d.files[0]["file"].parent if d.files else None)
            if d.error:
                level, text = "error", d.error.split(":")[0]
            elif d.notes or d.warning or d.ignored:
                level, text = "warn", "check files"
            else:
                level, text = "ok", "ready"
            rows, cols = [], ["File", "Status"]
            if d.kind == "sld":
                entries, ignored = sld.scan(d.folder)
                rows = [[e["file"].name, "ok"] for e in entries] + [[n, "name not readable: not used"] for n in ignored]
            elif d.kind == "library":
                cols = ["File", "Panel / inverter", "Covers", "Status"]
                entries, ignored = library.scan(d.folder)
                notes = {n.split(":")[0]: n.split(":", 1)[1].strip() for n in d.notes}
                for e in entries:
                    unit = "Wp" if e["kind"] == "panel" else "kW"
                    covers = (f"{e['make']} {' / '.join(e.get('types') or [])} " if e["kind"] == "panel"
                              else f"{e['make']} ") + library._label(e["range"], unit)
                    rows.append([e["file"].name, e["kind"].capitalize(), covers, notes.get(e["file"].name, "ok")])
                rows += [[n, "", "", "name not readable: not used"] for n in ignored]
            else:
                for f in d.files:
                    p = f["file"]
                    if not p.exists():
                        status = "missing"
                    elif f.get("check_expiry"):
                        try:
                            exp = expiry_date(p)
                            status = f"expires {exp:%d-%m-%Y}" if exp else "expiry date not found"
                        except Exception:
                            status = "cannot read"
                    else:
                        status = "ok"
                    rows.append([p.name, status])
            out.append({"name": d.name, "level": level, "text": text, "folder": str(folder or ""),
                        "cols": cols, "rows": rows})
        if st.fixed_docs:
            rows = [[p.name, "ok" if p.exists() else "missing"] for p, _ in st.fixed_docs]
            ok = all(r[1] == "ok" for r in rows)
            out.append({"name": "Always added for every customer", "level": "ok" if ok else "error",
                        "text": "ready" if ok else "file missing", "folder": str(st.fixed_docs[0][0].parent),
                        "cols": ["File", "Status"], "rows": rows})
        return {"label": st.label, "items": out}

    # ------------------------------------------------------------ generated documents and records
    def generated(self, sid):
        st = self._cfg.states[sid]
        out = Path(st.output_dir)
        folders = sorted((p for p in out.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime,
                         reverse=True) if out.is_dir() else []
        items = []
        for f in folders:
            pdfs = sorted(f.glob("*.pdf"), key=lambda p: p.name.lower())
            items.append({"name": f.name, "path": str(f), "when": _fmt_time(f.stat().st_mtime),
                          "files": [{"name": p.name, "path": str(p), "when": _fmt_time(p.stat().st_mtime)}
                                    for p in pdfs]})
        return {"label": st.label, "folder": str(out), "exists": out.is_dir(), "items": items}

    def records(self, sid):
        m = self._m(sid)
        st = m.state
        names = {c: r.get("customer_name", "") for c, r in m.rows.items()}
        try:
            made = DocRecord(st.data_dir).load()
        except Exception:
            made = []
        groups = {}
        for e in made:
            groups.setdefault(e.get("consumer_no", ""), []).append(e)
        items = []
        for cno, entries in sorted(groups.items(), key=lambda kv: max(x.get("created_at", "") for x in kv[1]),
                                   reverse=True):
            items.append({"cno": cno, "name": names.get(cno, ""), "count": len(entries),
                          "last": max(x.get("created_at", "") for x in entries),
                          "docs": [{"doc": x.get("doc_id", ""), "version": x.get("version", ""),
                                    "when": x.get("created_at", ""), "by": x.get("created_by", ""),
                                    "pdf": x.get("pdf", "")}
                                   for x in sorted(entries, key=lambda x: x.get("created_at", ""), reverse=True)]})
        try:
            skipped = ExceptionList(st.data_dir).load()
        except Exception:
            skipped = []
        return {"label": st.label, "total": len(made), "items": items, "data_dir": str(st.data_dir),
                "log": str(Path(st.data_dir) / "log.txt"),
                "skipped": [{"when": e.get("when", ""), "cno": e.get("consumer_no", ""),
                             "name": e.get("customer_name", ""), "stage": e.get("stage", ""),
                             "why": e.get("reason", "")} for e in reversed(skipped)][:300]}

    def unassigned(self):
        recs = UnassignedList(self._cfg.unassigned_file).load()
        return {"cols": UnassignedList.COLUMNS,
                "rows": [[rec.get(c, "") for c in UnassignedList.COLUMNS] for _, rec in sorted(recs.items())]}

    # ------------------------------------------------------------ settings: templates and capacity rule
    def _state_dir(self, sid):
        return self._root / "config" / "states" / sid

    def templates(self, sid):
        st = self._cfg.states[sid]
        sdir = self._state_dir(sid)
        items = []
        for d in st.catalog:
            files = list(d.item_templates.values()) if d.for_each else ([d.template] if d.kind == "template" else [])
            for p in files:
                items.append({"doc": d.name, "file": p.name, "rel": str(p.relative_to(sdir)),
                              "path": str(p), "exists": p.exists(),
                              "when": _fmt_time(p.stat().st_mtime) if p.exists() else "",
                              "problem": d.error if d.error and p.name in d.error else ""})
        return {"label": st.label, "folder": str(sdir / "templates"), "items": items}

    def inverter_specs(self, sid):
        """The Annexure's table of electrical values per inverter model (Settings > Templates), if the state has one."""
        from . import inverter_specs
        st = self._cfg.states[sid]
        doc = next((d for d in st.catalog if d.values_table is not None), None)
        if doc is None:
            return {"has": False}
        p = Path(doc.values_table)
        rows, problems = inverter_specs.load(p) if p.is_file() else ([], [])
        unchecked = [r for r in rows if inverter_specs.squash(r.get("checked")) not in ("yes", "y")]
        return {"has": True, "doc": doc.name, "file": p.name, "path": str(p), "exists": p.is_file(),
                "rows": len(rows), "unchecked": len(unchecked), "problems": problems,
                "when": _fmt_time(p.stat().st_mtime) if p.is_file() else ""}

    def replace_template(self, sid, rel):
        sdir = self._state_dir(sid)
        target = (sdir / rel).resolve()
        if sdir.resolve() not in target.parents:
            return {"ok": False, "error": "Not a template of this state."}
        f = self._dialog("open", file_types=("Word documents (*.docx)",))
        if not f:
            return {"ok": False}
        if Path(f).suffix.lower() != ".docx":
            return {"ok": False, "error": "Choose a Word (.docx) file."}
        if target.exists():                            # the earlier template is kept, never deleted
            old = target.parent / "old"
            old.mkdir(exist_ok=True)
            shutil.copyfile(target, old / f"{dt.datetime.now():%Y%m%d-%H%M%S}-{target.name}")
        shutil.copyfile(f, target)
        self._sync_soon()
        check = AppConfig(self._root)                   # same check the tool runs at start
        d = next((x for x in check.states[sid].catalog
                  if target in [y.resolve() for y in ([x.template] + list(x.item_templates.values()))]), None)
        return {"ok": True, "problem": d.error if d else ""}

    def capacity(self, sid):
        p = self._state_dir(sid) / "state.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        cc = data.get("capacity_check") or {}
        return {"label": self._cfg.states[sid].label, "values": cc,
                "fields": [{"key": k, "value": v} for k, v in cc.items() if isinstance(v, (int, float))]}

    def save_capacity(self, sid, values):
        p = self._state_dir(sid) / "state.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        cc = data.get("capacity_check") or {}
        for k, v in (values or {}).items():
            if k not in cc or not isinstance(cc[k], (int, float)):
                return {"ok": False, "error": f"Unknown setting: {k}"}
            try:
                num = float(v)
            except (TypeError, ValueError):
                return {"ok": False, "error": f"{k} must be a number"}
            if num < 0 or num > 100:
                return {"ok": False, "error": f"{k} must be between 0 and 100"}
            cc[k] = int(num) if num == int(num) else num
        data["capacity_check"] = cc
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
        self.poll_changes()                            # reload now
        self._sync_soon()                              # and pass it to the other laptops
        return {"ok": True}

    def warranty_years(self, sid):
        p = self._state_dir(sid) / "state.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        t = data.get("inverter_warranty_years") or checks.DEFAULT_WARRANTY_YEARS
        return {"label": self._cfg.states[sid].label,
                "rows": [{"make": k, "years": str(v)} for k, v in t.items() if k != "default"],
                "default": str(t.get("default", "10 years"))}

    def save_warranty_years(self, sid, rows, default):
        table, seen = {}, set()
        for r in rows or []:
            make, years = str((r or {}).get("make", "")).strip(), str((r or {}).get("years", "")).strip()
            if not make and not years:
                continue
            if not make or not years:
                return {"ok": False, "error": "Each line needs both an inverter make and the years."}
            if make.lower() == "default" or make.lower() in seen:
                return {"ok": False, "error": f"'{make}' is used twice or is a reserved word."}
            if len(make) > 40 or len(years) > 40:
                return {"ok": False, "error": "Too long (40 characters at most)."}
            seen.add(make.lower())
            table[make] = years
        default = str(default or "").strip()
        if not default:
            return {"ok": False, "error": "Write the years for all other makes (the last box)."}
        table["default"] = default
        p = self._state_dir(sid) / "state.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        data["inverter_warranty_years"] = table
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
        self.poll_changes()                            # reload now
        self._sync_soon()                              # and pass it to the other laptops
        return {"ok": True}

    def help_files(self):
        r = self._root
        return [{"name": n, "path": str(p)} for n, p in [
            ("Tool rules and limitations (PDF)", r / "Tool rules and limitations.pdf"),
            ("Where the data comes from (PDF)", r / "Where the data comes from.pdf"),
            ("Settings and templates folder (config)", r / "config")]]

    # ------------------------------------------------------------ import (the import wizard is its own window)
    def import_info(self):
        conf, text = zoho.load_config(self._cfg)
        try:
            names = sorted(load_profiles(self._cfg.mapping_dir))
        except Exception:
            names = []
        return {"mappings": names, "zoho_ready": bool(conf), "zoho_text": "Connected: ready to sync" if conf else text}

    def _helper(self, *args):
        exe = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(APP_ROOT / "kathirvault_app.py")]
        subprocess.Popen(exe + list(args), cwd=str(self._root))
        return {"ok": True}

    def open_import(self):
        return self._helper("--import")

    def sync_zoho(self):
        return self._helper("--zoho")

    # ------------------------------------------------------------ automatic refresh
    def poll_changes(self):
        """Called every few seconds by the page. Returns what changed so the page can redraw."""
        if self.busy():
            return {"changed": False}
        with self._lock:
            cfp = watch.config_fp(self._cfg)
            if cfp != self._cfp:
                self._cfp = cfp
                try:
                    new = AppConfig(self._root)
                except Exception as e:
                    return {"changed": False, "note": "Settings not reloaded: a file has an error",
                            "error": str(e)}
                for sid, st in new.states.items():   # folders chosen for this session stay
                    if sid in self._cfg.states:
                        for k in ("eb_pdf_dir", "invoice_pdf_dir", "geotag_dir", "post_kseb_dir"):
                            setattr(st, k, getattr(self._cfg.states[sid], k))
                if new.shared_settings != self._cfg.shared_settings:      # folder changed in app.json
                    old = getattr(self, "_sync", None)
                    if old is not None:
                        old.stop()
                    self._cfg = new
                    self._start_sync()
                self._cfg, self._models, self._dfp = new, {}, {}
                return {"changed": True, "config": True,
                        "note": f"Settings reloaded {dt.datetime.now():%H:%M:%S}"}
            changed = False
            for sid, m in list(self._models.items()):
                if watch.data_fp(m.state) != self._dfp.get(sid):
                    m.refresh()
                    self._dfp[sid] = watch.data_fp(m.state)
                    changed = True
            return {"changed": changed, "note": f"Updated {dt.datetime.now():%H:%M:%S}" if changed else ""}
