"""Desktop window: a navy sidebar (Dashboard, Customers, Unassigned, Import, state switch,
light / dark mode) and the pages; one Customers page per state, plus the import wizard."""
import datetime as dt
import os
import queue
import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import ttkbootstrap as ttk      # same widget names as tkinter.ttk, drawn in the light / dark theme

from . import checks, eb, generate, importer
from . import values as V
from .config import AppConfig
from .mapping import Profile, layout_problems, load_profiles, resolve_state, save_profile
from . import zoho
from .store import DocRecord, StoreError, UnassignedList, WorkingSheet

import json
import ttkbootstrap as tb

from . import dashboard, watch

# Text colours that read on both the light and the dark theme.
RED, ORANGE, GREEN, MUTED = "#e5534b", "#d4870f", "#2f9e44", "#8a8f98"
THEMES = {"light": "bootstrap-light", "dark": "bootstrap-dark"}
LIVE_PAGES = ("dashboard", "libraries", "records", "settings", "import", "generated")   # rebuilt when shown
# Sidebar and dashboard cards keep the same colours in light and dark mode.
NAVY, NAVY_ON, NAVY_TEXT = "#0C447C", "#185FA5", "#B5D4F4"
CARD = {"blue": ("#185FA5", "#ffffff"), "orange": ("#EF9F27", "#412402"),
        "green": ("#1D9E75", "#ffffff"), "red": ("#E24B4A", "#ffffff")}
BADGE = {"stopped": ("#F7C1C1", "#791F1F", "Stopped"), "partly": ("#FAC775", "#633806", "OK except"),
         "error": ("#F7C1C1", "#791F1F", ""), "warn": ("#FAC775", "#633806", ""), "ok": ("#C0DD97", "#27500A", "")}

UNKNOWN = "Unknown -> unassigned"


def newest_first(rows: dict):
    """The customer table shows the customer at the bottom of the sheet (added last) at the top.
    Same rule as newest_first() in webapi.py (the web window), so both screens show the same order."""
    return reversed(list(rows.items()))


# ---------------------------------------------------------------- rounded shapes (drawn on a canvas)

def _round_rect(c, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
           x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


def _page_bg(widget):
    """Background colour of the current theme, so a canvas blends into the page."""
    try:
        return ttk.Style().lookup("TFrame", "background") or "#ffffff"
    except Exception:
        return "#ffffff"


class Badge(tk.Canvas):
    """Small rounded label: 'ready', 'Stopped', 'check files' ..."""

    def __init__(self, parent, text, bg, fg):
        import tkinter.font as tkfont
        font = tkfont.Font(family="Segoe UI", size=9, weight="bold")
        w, h = font.measure(text) + 20, 24
        super().__init__(parent, width=w, height=h, highlightthickness=0, bd=0, bg=_page_bg(parent))
        _round_rect(self, 1, 1, w - 1, h - 1, 10, fill=bg, outline=bg)
        self.create_text(w / 2, h / 2, text=text, fill=fg, font=font)


class RoundCard(tk.Canvas):
    """Count card with rounded corners: label, big number, icon. Redrawn when resized."""

    def __init__(self, parent, label, value, icon, bg, fg, command=None):
        super().__init__(parent, height=104, highlightthickness=0, bd=0, bg=_page_bg(parent),
                         cursor="hand2" if command else "")
        self.args = (label, str(value), icon, bg, fg)
        self.bind("<Configure>", lambda e: self.draw())
        if command:
            self.bind("<Button-1>", lambda e: command())

    def draw(self):
        label, value, icon, bg, fg = self.args
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        _round_rect(self, 1, 1, w - 1, h - 1, 18, fill=bg, outline=bg)
        self.create_text(18, 22, text=label, fill=fg, font=("Segoe UI", 11), anchor="w")
        self.create_text(18, 64, text=value, fill=fg, font=("Segoe UI", 28, "bold"), anchor="w")
        self.create_text(w - 18, 22, text=icon, fill=fg, font=(ICON_FONT, 18), anchor="e")
        self.create_text(w - 18, h - 16, text="Open ›", fill=fg, font=("Segoe UI", 9), anchor="e")


def _navy_title_bar(win):
    """Windows 11: paint the window's own title bar navy (no custom title bar, so snapping,
    resizing and the taskbar keep working). Older Windows ignores it."""
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())

        def colour(hexs):
            return ctypes.c_int(int(hexs[1:3], 16) | int(hexs[3:5], 16) << 8 | int(hexs[5:7], 16) << 16)
        for attr, value in ((35, colour("#042C53")), (36, colour("#FFFFFF")), (34, colour("#042C53"))):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


class Scrollable(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        canvas = tk.Canvas(self, highlightthickness=0)
        sb = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        self.inner = ttk.Frame(canvas)
        self.inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        canvas.bind("<Enter>", lambda e: canvas.bind_all(
            "<MouseWheel>", lambda ev: canvas.yview_scroll(int(-ev.delta / 120), "units")))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))


def open_folder(path):
    if path and Path(path).exists():
        os.startfile(str(path))
    else:
        messagebox.showinfo("Folder", f"Folder does not exist yet:\n{path}")


# ---------------------------------------------------------------- state tab

class StateTab(ttk.Frame):
    COLS = [("consumer_no", "Consumer no", 120), ("customer_name", "Customer", 170),
            ("capacity_kw", "kW", 50), ("circle", "Circle", 90), ("section", "Section", 100),
            ("status", "Status", 220), ("done", "Done", 60), ("documents", "Documents made", 200)]

    def __init__(self, parent, app, state_id):
        super().__init__(parent, padding=6)
        self.app, self.sid = app, state_id
        self.cfg = app.cfg
        self.state = self.cfg.states[state_id]
        self.evals, self.rows = {}, {}
        self.queue = queue.Queue()
        self._build()
        self.refresh()

    def _build(self):
        # The folder boxes live on their own page (sidebar: Files and folders), not above the table.
        self.files_page = ttk.Frame(self.master, padding=(18, 14))
        ttk.Label(self.files_page, text=f"Files and folders - {self.state.label}",
                  font=("Segoe UI", 18, "bold")).pack(anchor="w", pady=(0, 4))
        ttk.Label(self.files_page, text="Where the tool reads from and saves to. EB PDFs, sales invoices and "
                  "geotag photos open at the default folder each time; the others are remembered.",
                  foreground=MUTED).pack(anchor="w", pady=(0, 10))
        self.path_vars, self.path_status = {}, {}
        self.zoho_status = tk.StringVar()             # shown on the Import page
        # One card per place. The customer sheet is the master: typed by hand, or filled from any CRM export.
        rows = [("sheet_file", "Customer sheet", "Excel, filled by hand or by Import", ICONS["sheet"],
                 self.choose_sheet, self.open_sheet),
                ("eb_pdf_dir", "EB PDFs", "KSEB bills, one folder for all customers", ICONS["pdf"], None, None),
                ("invoice_pdf_dir", "Sales invoice PDFs", "Loan customers' invoices", ICONS["pdf"], None, None),
                ("geotag_dir", "Geotag photos", "One subfolder per customer, named with the consumer no",
                 ICONS["photo"], None, None),
                ("post_kseb_dir", "Post-installation KSEB bills", "Used only when the Sheet commissioning date is blank",
                 ICONS["pdf"], None, None),
                ("output_dir", "Save documents in", "One folder per customer is made here", ICONS["folder"],
                 None, None),
                ("data_dir", "Tool's own files", "Record of documents made, log, exceptions", ICONS["records"],
                 None, None)]
        for key, title, sub, icon, choose, opener in rows:
            card = ttk.LabelFrame(self.files_page, text="", padding=(14, 10))
            card.pack(fill="x", pady=(0, 10))
            card.columnconfigure(1, weight=1)
            ttk.Label(card, text=icon, font=(ICON_FONT, 20), foreground=MUTED).grid(
                row=0, column=0, rowspan=2, sticky="n", padx=(0, 14))
            ttk.Label(card, text=title, font=("Segoe UI", 12, "bold")).grid(row=0, column=1, sticky="w")
            st = tk.StringVar()
            self.path_status[key] = st
            lbl = ttk.Label(card, textvariable=st, font=("Segoe UI", 9, "bold"))
            lbl.grid(row=0, column=2, columnspan=2, sticky="e")
            st.trace_add("write", lambda *a, s=st, l=lbl: l.configure(
                foreground=RED if any(w in s.get() for w in ("not chosen", "not found", "cannot read"))
                else ORANGE if "will be created" in s.get() else GREEN))
            ttk.Label(card, text=sub, foreground=MUTED).grid(row=1, column=1, columnspan=3, sticky="w")
            v = tk.StringVar()
            self.path_vars[key] = v
            ttk.Entry(card, textvariable=v, state="readonly").grid(row=2, column=1, sticky="we", pady=(8, 0))
            tb.Button(card, text="Choose...", bootstyle="secondary-outline",
                      command=choose or (lambda k=key: self.change_path(k))).grid(row=2, column=2, padx=6,
                                                                                   pady=(8, 0))
            tb.Button(card, text="Open", bootstyle="primary-outline",
                      command=opener or (lambda k=key: open_folder(getattr(self.state, k)))).grid(
                row=2, column=3, pady=(8, 0))
        self.show_paths()

        head = ttk.Frame(self, padding=(12, 8, 12, 4))
        head.pack(fill="x")
        ttk.Label(head, text=f"Customers - {self.state.label}", font=("Segoe UI", 18, "bold")).pack(side="left")
        self.start_btn = tb.Button(head, text="Start: create documents", bootstyle="primary", padding=(16, 8),
                                   command=self.start)
        self.start_btn.pack(side="right")
        tb.Button(head, text="Import from CRM...", bootstyle="secondary-outline", padding=(10, 7),
                  command=lambda: ImportWizard(self.app)).pack(side="right", padx=6)
        tb.Button(head, text="Open sheet", bootstyle="secondary-outline", padding=(10, 7),
                  command=self.open_sheet).pack(side="right")

        body = ttk.Panedwindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, pady=6, padx=6)

        left = ttk.Frame(body)
        bar = ttk.Frame(left, padding=(0, 0, 0, 6))
        bar.pack(fill="x")
        ttk.Label(bar, text="Search").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self.fill_table())
        ttk.Entry(bar, textvariable=self.search, width=30).pack(side="left", padx=6)
        self.only = tk.StringVar(value="All")
        ttk.Combobox(bar, textvariable=self.only, state="readonly", width=20,
                     values=["All", "Ready to make", "Not done yet", "Done", "OK only", "With problems", "No documents yet"]).pack(side="left")
        self.only.trace_add("write", lambda *a: self.fill_table())
        tb.Button(bar, text="Refresh", bootstyle="secondary-outline", command=self.refresh).pack(side="left", padx=6)
        self.count = tk.StringVar()
        ttk.Label(bar, textvariable=self.count, foreground=MUTED).pack(side="right")
        self.eb_unread, self.eb_unread_list = tk.StringVar(), []
        lbl = ttk.Label(bar, textvariable=self.eb_unread, foreground=RED, cursor="hand2")
        lbl.pack(side="right", padx=8)
        lbl.bind("<Button-1>", lambda e: messagebox.showinfo(
            "EB PDFs not read", "\n".join(self.eb_unread_list) or "All EB PDFs were read."))

        # The Status column cuts long text off: the full status of the clicked customer shows here.
        self.status_full = tk.StringVar()
        sel_box = ttk.LabelFrame(left, text="Selected customer", padding=(10, 6))
        sel_box.pack(side="bottom", fill="x", pady=(8, 0))
        self.status_lbl = ttk.Label(sel_box, textvariable=self.status_full, justify="left", anchor="w",
                                    font=("Segoe UI", 10))
        self.status_lbl.pack(fill="x")
        self.status_lbl.bind("<Configure>", lambda e: self.status_lbl.configure(wraplength=max(e.width - 12, 200)))

        tf = ttk.Frame(left)
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, columns=[c[0] for c in self.COLS], show="headings", selectmode="extended",
                                 style="Modern.Treeview")
        for cid, text, w in self.COLS:
            self.tree.heading(cid, text=text)
            self.tree.column(cid, width=w, stretch=cid == "documents")
        # Rows are not coloured (the status line and, later, the dashboard show it); the row tags
        # "bad" / "part" / "ok" are still set and used by "Select all OK customers".
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(tf, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        tf.rowconfigure(0, weight=1)
        tf.columnconfigure(0, weight=1)
        self.tree.bind("<Double-1>", self.show_details)
        self.tree.bind("<<TreeviewSelect>>", self.show_status)
        self.show_status()
        body.add(left, weight=4)

        right = ttk.Frame(body, padding=(10, 0, 0, 0))
        box = ttk.LabelFrame(right, text="Documents to create", padding=(12, 8))
        box.pack(fill="x")
        self.doc_vars = {}
        if not self.state.catalog:
            ttk.Label(box, text=f"No documents set up yet for {self.state.label}.\n"
                                f"Add templates and entries in\nconfig/states/{self.sid}/catalog.json",
                      foreground=MUTED).pack(anchor="w")
        self._muted = False
        if self.state.catalog:
            tb.Button(box, text="Tick / untick all", bootstyle="secondary-outline",
                      command=self.toggle_all_docs).pack(fill="x", pady=(0, 8))
        for d in self.state.catalog:
            v = tk.BooleanVar(value=d.default_on and not d.error)
            self.doc_vars[d.id] = v
            v.trace_add("write", lambda *a: self.fill_table()
                        if hasattr(self, "rows") and not self._muted else None)  # status follows ticks
            cb = tb.Checkbutton(box, text=d.name, variable=v, bootstyle="round-toggle")
            cb.pack(anchor="w", pady=3)
            if d.error:
                v.set(False)
                cb.state(["disabled"])
                short = re.sub(r"[A-Za-z]:\\\S*\\([^\\\s]+)\\?$", lambda m: f"the '{m.group(1)}' folder", d.error)
                lbl = ttk.Label(box, text="  " + short, foreground=RED, wraplength=260,
                                cursor="hand2" if d.folder else "")
                lbl.pack(anchor="w")
                if d.folder:                     # click: open that folder
                    lbl.bind("<Button-1>", lambda e, f=d.folder: open_folder(f))
            elif d.warning:
                ttk.Label(box, text="  " + d.warning, foreground=ORANGE, wraplength=260).pack(anchor="w")
            if d.notes and not d.error:   # BIS validity: still given, staff check the files
                lbl = ttk.Label(box, text=f"  {len(d.notes)} file(s): validity expired or not readable (click to see)",
                                foreground=ORANGE, cursor="hand2", wraplength=260)
                lbl.pack(anchor="w")
                lbl.bind("<Button-1>", lambda e, d=d: messagebox.showinfo(
                    f"{d.name}: validity", "These files are still given to customers. Replace them in:\n"
                    + str(d.folder) + "\n\n" + "\n".join(d.notes)))
            if d.ignored:                 # SLD files whose names the tool cannot read
                from .sld import NAME_HELP
                LIB_HELP = ("PANEL_<make>_<panel type>_<Wp range>.pdf, e.g. PANEL_Adani_Bifacial_520-555Wp.pdf\n"
                            "INVERTER_<make>_<kW range>.pdf, e.g. INVERTER_Deye_2-4kW.pdf\n"
                            "(see HOW TO NAME FILES.txt in the datasheet folder)")
                lbl = ttk.Label(box, text=f"  {len(d.ignored)} file(s) not used: name not readable (click to see)",
                                foreground=ORANGE, cursor="hand2", wraplength=260)
                lbl.pack(anchor="w")
                lbl.bind("<Button-1>", lambda e, d=d: messagebox.showinfo(
                    f"{d.name}: files not used",
                    "These files are not used because their names do not follow\n"
                    + (NAME_HELP if d.kind == "sld" else LIB_HELP)
                    + "\n\nRename them in:\n" + str(d.folder) + "\n\n" + "\n".join(d.ignored)))
        for _, out_name in self.state.fixed_docs:     # same PDF for every customer: always added, no choice
            v = tk.BooleanVar(value=True)
            cb = tb.Checkbutton(box, text=out_name.replace("{consumer_no}-", "") + " (always added)",
                                variable=v, bootstyle="round-toggle")
            cb.state(["disabled"])
            cb.var = v                                  # keep it alive
            cb.pack(anchor="w", pady=3)
        opts = ttk.LabelFrame(right, text="Options", padding=(12, 8))
        opts.pack(fill="x", pady=(10, 0))
        self.new_version = tk.BooleanVar(value=False)
        tb.Checkbutton(opts, text="If already made, make a new copy\n(v2, v3 ...; earlier copies are kept)",
                       variable=self.new_version, bootstyle="round-toggle").pack(anchor="w")
        tb.Button(opts, text="Select all OK customers", bootstyle="secondary-outline",
                  command=self.select_ok).pack(fill="x", pady=(8, 0))
        res = ttk.LabelFrame(right, text="Results", padding=(12, 8))
        res.pack(fill="both", expand=True, pady=(10, 0))
        self.progress = tb.Progressbar(res, mode="determinate", bootstyle="success")
        self.progress.pack(fill="x", pady=(0, 8))
        self.out = tk.Text(res, width=44, height=6, wrap="word", font=("Segoe UI", 10), relief="flat",
                           bd=0, padx=4, pady=2, highlightthickness=0)
        self.out.pack(fill="both", expand=True)
        body.add(right, weight=1)

    def toggle_all_docs(self):
        """All ticked -> untick all; otherwise tick all. Greyed-out documents (waiting for files,
        not set up) and the always-added ones are left alone."""
        usable = [d.id for d in self.state.catalog if not d.error]
        make = not all(self.doc_vars[i].get() for i in usable)
        self._muted = True
        try:
            for i in usable:
                self.doc_vars[i].set(make)
        finally:
            self._muted = False
        if hasattr(self, "rows"):
            self.fill_table()

    # data
    def refresh(self, quiet=False):
        """Read the sheet, EB PDFs and records again. quiet=True (automatic refresh): no pop-ups,
        the old data stays if something can't be read, and the selected customers stay selected."""
        def problem(title, text):
            if quiet:
                self.eb_unread.set(f"{title}: {text}")
            else:
                messagebox.showerror(title, text)
        selected = self.tree.selection() if quiet else ()
        self.show_paths()
        sheet = WorkingSheet(self.state.data_dir, [f.id for f in self.cfg.fields], self.state.sheet_path())
        try:
            sheet.create_blank()       # staff can type customers in without any import
        except Exception:
            pass
        try:
            unread = eb.sync(self.cfg, self.state)
            self.eb_unread.set(f"EB PDFs not read: {len(unread)}" if unread else "")
            self.eb_unread_list = unread
        except StoreError:
            self.eb_unread.set("Working sheet is open in Excel: EB values are saved after you close it")
        except Exception as e:
            problem("EB PDFs", f"Could not read the EB folder: {e}")
        try:
            rows = sheet.load()
            made = DocRecord(self.state.data_dir).by_customer()
        except Exception as e:
            problem("Cannot read data", str(e))
            return
        self.rows = rows
        index = checks.SerialIndex(self.rows, self.state)
        self.made = made
        self.evals = {cno: checks.evaluate(row, self.state, self.cfg, index, self.state.catalog)
                      for cno, row in self.rows.items()}
        self.fill_table()
        keep = [i for i in selected if self.tree.exists(i)]
        if keep:
            self.tree.selection_set(keep)

    @property
    def busy(self):
        """True while documents are being made (Start pressed, not finished)."""
        return self.start_btn.instate(["disabled"])

    def docs_text(self, cno):
        parts = []
        row = self.rows.get(cno, {})
        made = self.made.get(cno, {})
        for d in self.state.catalog:
            keys = [k for k in made if k == d.id or k.startswith(d.id + ":")]
            if not keys:
                continue
            entries = made[keys[-1]]
            last = entries[-1]
            t = f"{d.id} v{last['version']}" + (f" x{len(keys)}" if d.for_each else "")
            if last.get("pdf") and not Path(last["pdf"]).exists():
                t += " (file missing)"
            elif row.get("last_changed", "") > last.get("created_at", ""):
                t += " (data changed since)"
            parts.append(t)
        return ", ".join(parts)

    def is_done(self, cno):
        """Done = every ticked document that is recorded (Word templates, invoice, geotag) has been made and
        its PDF is still there. Fixed, SLD and library files are copies and are not recorded, so they do not count."""
        ev = self.evals.get(cno)
        if not ev or ev["base"]:
            return False
        made, need = getattr(self, "made", {}).get(cno, {}), 0
        for d in self.ticked_docs():
            if ev["docs"].get(d.id) is None or d.kind in ("fixed", "sld", "library"):
                continue
            keys = [k for k in made if k == d.id or k.startswith(d.id + ":")]
            if not keys:
                return False
            last = made[keys[-1]][-1]
            if last.get("pdf") and not Path(last["pdf"]).exists():
                return False
            need += 1
        return need > 0

    def fill_table(self):
        self.tree.delete(*self.tree.get_children())
        q = self.search.get().strip().lower()
        only = self.only.get()
        shown = 0
        ticked = self.ticked_docs()
        ready = dashboard.ready_customers(self.rows, self.evals, getattr(self, "made", {}), ticked) \
            if only == "Ready to make" else set()
        for cno, row in newest_first(self.rows):      # last row of the customer sheet first
            ev = self.evals[cno]
            status = checks.status_text(ev, ticked)
            docs = self.docs_text(cno)
            done = self.is_done(cno)
            if q and q not in cno.lower() and q not in row.get("customer_name", "").lower():
                continue
            if (only == "OK only" and status != "OK") or (only == "With problems" and status == "OK") \
                    or (only == "No documents yet" and docs) or (only == "Ready to make" and cno not in ready) \
                    or (only == "Done" and not done) or (only == "Not done yet" and done):
                continue
            ctx = ev["ctx"]
            tag = "ok" if status == "OK" else "part" if status.startswith(checks.PARTLY) else "bad"
            self.tree.insert("", "end", iid=cno, tags=(tag,),
                             values=(cno, ctx.get("customer_name"), ctx.get("capacity_kw"), ctx.get("circle"),
                                     ctx.get("section"), status, "✔ Done" if done else "", docs))
            shown += 1
        self.count.set(f"{shown} of {len(self.rows)} customers")
        self.show_status()

    def show_status(self, _e=None):
        """Full status of the selected customer, one problem per line."""
        sel = self.tree.selection()
        if not sel:
            self.status_full.set("Click a customer to see the full status here.")
            self.status_lbl.configure(foreground=MUTED)
            return
        if len(sel) > 1:
            states = [self.tree.set(i, "status") for i in sel]
            stopped = sum(1 for s in states if s != "OK" and not s.startswith(checks.PARTLY))
            part = sum(1 for s in states if s.startswith(checks.PARTLY))
            self.status_full.set(f"{len(sel)} customers selected: {stopped} stopped, {part} with a document "
                                 "that will not be made. Click one customer to see its full status.")
            self.status_lbl.configure(foreground=RED if stopped else ORANGE if part else GREEN)
            return
        i = sel[0]
        status = self.tree.set(i, "status")
        head = f"{self.tree.set(i, 'customer_name')} ({i}):"
        if status == "OK":
            self.status_full.set(f"{head} OK, ready to create documents.")
            self.status_lbl.configure(foreground=GREEN)
        elif status.startswith(checks.PARTLY):
            self.status_full.set(head + " the other documents will be made, but NOT these:\n"
                                 + "\n".join("• " + p for p in status[len(checks.PARTLY):].split(" | ")))
            self.status_lbl.configure(foreground=ORANGE)
        else:
            self.status_full.set(head + " STOPPED, nothing will be made:\n"
                                 + "\n".join("• " + p for p in status.split(" | ")))
            self.status_lbl.configure(foreground=RED)

    def ticked_docs(self):
        return [d for d in self.state.catalog if d.id in self.doc_vars and self.doc_vars[d.id].get()]

    def select_ok(self):
        """Customers who will get documents: OK, or OK except some documents."""
        ok = [i for i in self.tree.get_children()
              if self.tree.set(i, "status") == "OK" or self.tree.set(i, "status").startswith(checks.PARTLY)]
        self.tree.selection_set(ok)

    def change_path(self, key):
        d = filedialog.askdirectory(title="Choose folder", initialdir=str(getattr(self.state, key) or ""))
        if d:
            self.cfg.set_state_path(self.sid, key, d)
            self.show_paths()
            self.refresh()

    def choose_sheet(self):
        cur = self.state.sheet_path()
        f = filedialog.asksaveasfilename(
            title="Choose the customer sheet (pick an existing Excel file, or type a new name)",
            initialdir=str(cur.parent), initialfile=cur.name, defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")], confirmoverwrite=False)
        if not f:
            return
        self.cfg.set_state_path(self.sid, "sheet_file", f)
        sheet = WorkingSheet(self.state.data_dir, [x.id for x in self.cfg.fields], Path(f))
        if Path(f).exists():
            missing = sheet.missing_columns()
            if "consumer_no" in missing:
                messagebox.showwarning("Customer sheet",
                                       "This sheet has no 'Consumer number' column, so no customer can be read.\n"
                                       "Add a column headed 'Consumer number' (format it as Text).")
            elif missing:
                messagebox.showinfo("Customer sheet", f"{len(missing)} of the tool's columns are not in this sheet "
                                    "yet. They will be added at the end the first time the tool saves to it.")
        self.refresh()

    def sync_zoho(self):
        conf, text = zoho.load_config(self.cfg)
        if not conf:
            messagebox.showinfo("Sync Zoho", text + "\n\nTo turn it on, copy config\\zoho_config.example.json to "
                                "config\\zoho_config.json and fill it in (the file explains how).")
            return
        self.zoho_status.set("Reading from Zoho...")

        def work():
            try:
                headers, rows = zoho.fetch(conf)
                try:
                    inv = zoho.download_invoices(self.cfg, conf)
                except Exception as e:          # invoices are extra; never block the customer sync
                    inv = [f"invoices not downloaded: {e}"]
                note = f"Zoho: {len(rows)} records read" + ("; " + "; ".join(inv) if inv else "")
                self.after(0, lambda: (self.zoho_status.set(note),
                                       ImportWizard(self.app, source=("Zoho", headers, rows))))
            except Exception as e:
                err = str(e)      # e is gone once the except block ends; the lambda runs later
                self.after(0, lambda: (self.zoho_status.set(f"Zoho sync failed: {err}"),
                                       messagebox.showerror("Sync Zoho", err)))

        threading.Thread(target=work, daemon=True).start()

    def open_sheet(self):
        p = self.state.sheet_path()
        if p.exists():
            os.startfile(str(p))
        else:
            messagebox.showinfo("Customer sheet", f"The sheet does not exist yet:\n{p}")

    def show_paths(self):
        p = self.state.sheet_path()
        self.path_vars["sheet_file"].set(str(p))
        if p.exists():
            try:
                n = len(WorkingSheet(self.state.data_dir, [x.id for x in self.cfg.fields], p).load())
                self.path_status["sheet_file"].set(f"ready ({n} customers)")
            except Exception:
                self.path_status["sheet_file"].set("cannot read (open in Excel?)")
        else:
            self.path_status["sheet_file"].set("will be created")
        for key, v in self.path_vars.items():
            if key == "sheet_file":
                continue
            p = getattr(self.state, key)
            v.set(str(p) if p else "")
            if not p:
                status = "not chosen"
            elif not Path(p).is_dir():
                status = "folder not found" if key in ("eb_pdf_dir", "invoice_pdf_dir", "geotag_dir", "post_kseb_dir") else "will be created"
            elif key == "geotag_dir":
                status = f"ready ({sum(1 for f in Path(p).iterdir() if f.is_dir())} customer folders)"
            elif key in ("eb_pdf_dir", "invoice_pdf_dir", "post_kseb_dir"):
                status = f"ready ({sum(1 for f in Path(p).glob('*.pdf'))} PDFs)"
            else:
                status = "ready"
            self.path_status[key].set(status)

    def show_details(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        cno = sel[0]
        ev, row = self.evals[cno], self.rows[cno]
        w = tk.Toplevel(self)
        w.title(f"{row.get('customer_name')} - {cno}")

        box = ttk.LabelFrame(w, text="EB details (from the EB PDF; correct if needed, then Confirm)", padding=8)
        box.pack(fill="x", padx=6, pady=6)
        ttk.Label(box, text=f"Customer name (CRM): {row.get('customer_name', '')}     "
                            f"Name on EB PDF: {row.get('eb_name') or '-'}     "
                            f"File: {row.get('eb_file') or '-'}     Status: {row.get('eb_status') or '-'}",
                  wraplength=900).grid(row=0, column=0, columnspan=4, sticky="w")
        eb_vars = {}
        for i, (k, label) in enumerate([("section", "Section"),
                                        ("tariff_category", "Tariff"), ("supply_voltage", "Supply voltage"),
                                        ("phase", "Phase"), ("connected_load_w", "Connected load (W)")]):
            ttk.Label(box, text=label).grid(row=1 + i // 2, column=(i % 2) * 2, sticky="w", pady=2)
            v = tk.StringVar(value=row.get(k, ""))
            eb_vars[k] = v
            ttk.Entry(box, textvariable=v, width=36).grid(row=1 + i // 2, column=(i % 2) * 2 + 1, sticky="w", padx=4)
        btns = ttk.Frame(box)
        btns.grid(row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))

        def open_pdf():
            p = Path(self.state.eb_pdf_dir or "") / row.get("eb_file", "")
            if row.get("eb_file") and p.is_file():
                os.startfile(str(p))
            else:
                messagebox.showinfo("EB PDF", "No EB PDF found for this customer.", parent=w)

        def do_confirm():
            vals = {k: v.get().strip() for k, v in eb_vars.items()}
            empty = [k for k, v in vals.items() if not v]
            if empty:
                messagebox.showinfo("EB details", "Please fill: " + ", ".join(empty), parent=w)
                return
            try:
                eb.confirm(self.cfg, self.state, cno, vals)
            except StoreError as e:
                messagebox.showerror("EB details", str(e), parent=w)
                return
            w.destroy()
            self.refresh()

        ttk.Button(btns, text="Open EB PDF", command=open_pdf).pack(side="left")
        ttk.Button(btns, text="Confirm", command=do_confirm).pack(side="left", padx=6)

        t = tk.Text(w, width=100, height=26, wrap="word")
        t.pack(fill="both", expand=True)
        t.insert("end", "STATUS: " + checks.status_text(ev, self.ticked_docs()) + "\n\n")
        for f in self.cfg.fields:
            t.insert("end", f"{f.label}: {row.get(f.id, '')}\n")
        for k in ("circle", "section", "eb_status", "eb_note", "gps_note", "first_imported", "last_changed",
                  "last_import_file"):
            t.insert("end", f"{k}: {row.get(k, '')}\n")
        t.insert("end", "\nDocuments made:\n")
        for doc_id, entries in self.made.get(cno, {}).items():
            for e in entries:
                t.insert("end", f"  {doc_id} v{e['version']}  {e['created_at']}  {e['pdf']}\n")
        t.configure(state="disabled")

    # generation
    def start(self):
        cnos = list(self.tree.selection())
        docs = [d for d, v in self.doc_vars.items() if v.get()]
        if not cnos:
            messagebox.showinfo("Start", "Select one or more customers in the table first.")
            return
        if not docs:
            messagebox.showinfo("Start", "Tick at least one document.")
            return
        nv = self.new_version.get()
        done_sel = [c for c in cnos if self.is_done(c)]
        if not nv and len(done_sel) == len(cnos):
            messagebox.showinfo("Start", "All selected customers are already Done: nothing new would be made.\n"
                                "Tick the new-copy option only if you really want v2, v3 ...")
            return
        if nv and done_sel and not messagebox.askyesno(
                "New copies?", f"{len(done_sel)} of the selected customers are already Done.\n"
                "A new copy makes v2, v3 ... of EVERY ticked document for them.\n\nMake the new copies?",
                default="no", icon="warning"):
            return
        names = ", ".join(self.state.doc(d).name for d in docs)
        extra = "\nExisting documents get a new copy (v2...)." if self.new_version.get() else ""
        if not messagebox.askyesno("Start", f"Create {names}\nfor {len(cnos)} customer(s)?{extra}"):
            return
        self.start_btn.state(["disabled"])
        self.out.delete("1.0", "end")
        self.progress.configure(maximum=len(cnos), value=0)
        self.new_version.set(False)       # a new copy is made once, on purpose; never left on for the next Start

        def confirm_invoice_serials(cno, customer_name, sheet_serials, found_serials, missing_serials):
            event, answer = threading.Event(), [False]
            message = (f"Customer: {customer_name} ({cno})\n\n"
                       f"Serials in Sheet:\n{', '.join(sheet_serials) or '(none)'}\n\n"
                       f"Sheet serials found on the invoice:\n{', '.join(found_serials) or '(none)'}\n\n"
                       f"Sheet serials NOT on the invoice:\n{', '.join(missing_serials) or '(none)'}\n\n"
                       "The invoice serials differ from the Sheet. Make the signed invoice anyway?")

            def show_dialog():
                try:
                    answer[0] = messagebox.askyesno("Invoice serial confirmation", message, parent=self)
                finally:
                    event.set()
            self.after(0, show_dialog)
            event.wait()
            return answer[0]

        def work():
            try:
                generate.run_batch(self.cfg, self.sid, cnos, docs, nv,
                                   progress=lambda i, n, r: self.queue.put(("one", i, r)),
                                   confirm_invoice_serials=confirm_invoice_serials)
                self.queue.put(("done", None, None))
            except Exception as e:
                self.queue.put(("error", None, e))

        threading.Thread(target=work, daemon=True).start()
        self.after(200, self.poll)

    def poll(self):
        try:
            while True:
                kind, i, r = self.queue.get_nowait()
                if kind == "one":
                    self.progress.configure(value=i)
                    self.out.insert("end", self.result_text(r) + "\n")
                    self.out.see("end")
                elif kind in ("done", "error"):
                    if kind == "error":
                        messagebox.showerror("Stopped", str(r))
                    self.start_btn.state(["!disabled"])
                    self.refresh()
                    return
        except queue.Empty:
            pass
        self.after(200, self.poll)

    @staticmethod
    def result_text(r):
        head = f"{r.customer_name or '?'} ({r.consumer_no}): "
        if r.problems:
            return head + "NOTHING CREATED - " + "; ".join(r.problems)
        n = len(r.created) + len(r.copied)
        lines = [head + (f"{n} created in {r.folder}" if n else "nothing new")]
        lines += ["   NOT MADE - " + s for s in r.not_made]
        lines += ["   " + s for s in r.skipped]
        return "\n".join(lines)


class UnassignedTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=6)
        self.app = app
        ttk.Label(self, text="Customers whose state in the export is empty or unknown. Nothing is created for them.\n"
                             "Fix the state in the CRM and import again, or add the value in the import "
                             "wizard's state section.", foreground=MUTED).pack(anchor="w")
        cols = UnassignedList.COLUMNS
        self.tree = ttk.Treeview(self, columns=cols, show="headings")
        for c in cols:
            self.tree.heading(c, text=c.replace("_", " ").capitalize())
        self.tree.pack(fill="both", expand=True, pady=6)
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for cno, rec in sorted(UnassignedList(self.app.cfg.unassigned_file).load().items()):
            self.tree.insert("", "end", values=[rec.get(c, "") for c in UnassignedList.COLUMNS])


# ---------------------------------------------------------------- sidebar item

ICON_FONT = "Segoe MDL2 Assets"      # built into Windows 10 and 11: no icon files needed
ICONS = {"dashboard": "", "docs": "", "unassigned": "", "import": "",
         "state": "", "dark": "", "light": "", "date": "",
         "libraries": "", "files": "", "records": "", "settings": "",
         "generated": "",
         "sheet": "", "pdf": "", "photo": "", "folder": "", "zoho": "",
         "ready": "", "attention": "", "made": "", "alerts": ""}


class NavItem(tk.Frame):
    """Sidebar entry: icon + text on navy; lighter when chosen or under the mouse."""

    def __init__(self, parent, text, icon, command):
        super().__init__(parent, cursor="hand2")
        self.on = False
        self.icon = tk.Label(self, text=icon, font=(ICON_FONT, 12), width=2)
        self.text = tk.Label(self, text=text, font=("Segoe UI", 11), anchor="w")
        self.icon.pack(side="left", padx=(8, 4), pady=8)
        self.text.pack(side="left", fill="x", expand=True, pady=8)
        self.pack(fill="x", pady=1)
        for w in (self, self.icon, self.text):
            w.bind("<Button-1>", lambda e: command())
            w.bind("<Enter>", lambda e: self.paint(hover=True))
            w.bind("<Leave>", lambda e: self.paint())
        self.paint()

    def set_on(self, on):
        self.on = on
        self.paint()

    def set_text(self, text, icon=None):
        self.text.configure(text=text)
        if icon is not None:
            self.icon.configure(text=icon)

    def paint(self, hover=False):
        bg = NAVY_ON if (self.on or hover) else NAVY
        fg = "#ffffff" if self.on else NAVY_TEXT
        for w in (self, self.icon, self.text):
            w.configure(bg=bg)
        self.icon.configure(fg=fg)
        self.text.configure(fg=fg, font=("Segoe UI", 11, "bold" if self.on else "normal"))


# ---------------------------------------------------------------- dashboard

class DashboardPage(ttk.Frame):
    """Counts, customers that need attention, library health and documents made this week,
    for the state chosen in the sidebar. Read-only: built from the state page's data."""

    def __init__(self, parent, app):
        super().__init__(parent, padding=(18, 14))
        self.app = app
        self.body = None

    def refresh(self):
        tab = self.app.current_tab()
        if self.body:
            self.body.destroy()
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        s = dashboard.summary(tab.rows, tab.evals, getattr(tab, "made", {}), tab.state.catalog, tab.ticked_docs())

        head = ttk.Frame(self.body)
        head.pack(fill="x", pady=(0, 12))
        hour = dt.datetime.now().hour
        hello = "Good morning" if hour < 12 else "Good afternoon" if hour < 17 else "Good evening"
        ttk.Label(head, text=f"{hello}, {tab.state.label}", font=("Segoe UI", 18, "bold")).pack(side="left")
        tb.Button(head, text="Create documents", bootstyle="primary", padding=(14, 8),
                  command=lambda: self.app.show("docs")).pack(side="right")

        cards = ttk.Frame(self.body)
        cards.pack(fill="x", pady=(0, 12))
        app = self.app
        for i, (label, value, colour, icon, go) in enumerate([
                ("Ready to make", s["ready"], "blue", "ready", lambda: app.show_customers("Ready to make")),
                ("Needs attention", len(s["attention"]), "orange", "attention",
                 lambda: app.show_customers("With problems")),
                ("Made this week", s["made_week"], "green", "made", lambda: app.show("records")),
                ("Library alerts", s["alerts"], "red", "alerts", lambda: app.show("libraries"))]):
            bg, fg = CARD[colour]
            c = RoundCard(cards, label, value, ICONS[icon], bg, fg, go)
            c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 10, 0))
            cards.columnconfigure(i, weight=1, uniform="card")

        att = ttk.LabelFrame(self.body, text="Needs attention (click a customer to open it)", padding=(12, 6))
        att.pack(fill="x", pady=(0, 12))
        if not s["attention"]:
            ttk.Label(att, text="Nothing needs attention.", foreground=MUTED).pack(anchor="w", pady=4)
        for cno, name, kind, reason in s["attention"][:8]:
            self._row(att, name, reason, kind, BADGE[kind][2], lambda c=cno: self.app.open_customer(c))
        if len(s["attention"]) > 8:
            ttk.Label(att, text=f"and {len(s['attention']) - 8} more: see Customers and documents",
                      foreground=MUTED).pack(anchor="w", pady=(4, 2))

        low = ttk.Frame(self.body)
        low.pack(fill="both", expand=True)
        for i in range(3):
            low.columnconfigure(i, weight=1, uniform="low")
        lib = ttk.LabelFrame(low, text="Library health", padding=(12, 6))
        lib.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        worst = {}                                   # one line per library: its worst state
        rank = {"ok": 0, "warn": 1, "error": 2}
        for name, text, level in s["library"]:
            short = text if level == "error" else "ready" if level == "ok" else "check files"
            if name not in worst or rank[level] > rank[worst[name][1]]:
                worst[name] = (short, level)
        for name, (short, level) in worst.items():
            self._row(lib, name.split(" (")[0], "", level, short[:32], lambda: self.app.show("libraries"))
        folders = ttk.LabelFrame(low, text="Folders", padding=(12, 6))
        folders.grid(row=0, column=1, sticky="nsew", padx=6)
        for key, name in [("sheet_file", "Customer sheet"), ("eb_pdf_dir", "EB PDFs"),
                          ("invoice_pdf_dir", "Sales invoices"), ("geotag_dir", "Geotag photos"),
                          ("output_dir", "Saved documents")]:
            text = tab.path_status[key].get() if key in tab.path_status else ""
            level = "error" if any(w in text for w in ("not chosen", "not found", "cannot read")) else \
                "warn" if "will be created" in text else "ok"
            self._row(folders, name, "", level, text[:32] or "?", lambda: self.app.show("files"))
        week = ttk.LabelFrame(low, text=f"This week: {s['made_week']} customers got documents", padding=(12, 6))
        week.grid(row=0, column=2, sticky="nsew", padx=(6, 0))
        top = max([n for _, n in s["per_day"]] + [1])
        for day, n in s["per_day"]:
            r = ttk.Frame(week)
            r.pack(fill="x", pady=3)
            ttk.Label(r, text=f"{day:%a %d}", width=7).pack(side="left")
            tb.Progressbar(r, value=n * 100 / top, bootstyle="info").pack(side="left", fill="x", expand=True, padx=6)
            ttk.Label(r, text=str(n), width=3).pack(side="left")

    def _row(self, parent, title, sub, level, badge, command=None):
        r = ttk.Frame(parent, cursor="hand2" if command else "")
        r.pack(fill="x", pady=4)
        left = ttk.Frame(r)
        left.pack(side="left", fill="x", expand=True)
        t = ttk.Label(left, text=title, font=("Segoe UI", 10, "bold"))
        t.pack(anchor="w")
        widgets = [r, left, t]
        if sub:
            s = ttk.Label(left, text=sub, foreground=MUTED, wraplength=700)
            s.pack(anchor="w")
            widgets.append(s)
        bg, fg, _ = BADGE[level]
        b = Badge(r, badge, bg, fg)
        b.pack(side="right")
        widgets.append(b)
        if command:
            for w in widgets:
                w.bind("<Button-1>", lambda e: command())


# ---------------------------------------------------------------- libraries, records, settings

def _page_title(parent, title, sub=""):
    ttk.Label(parent, text=title, font=("Segoe UI", 18, "bold")).pack(anchor="w", pady=(0, 2))
    if sub:
        ttk.Label(parent, text=sub, foreground=MUTED, wraplength=1000, justify="left").pack(anchor="w", pady=(0, 10))


def _table(parent, cols, rows, height=None, widths=None):
    """A read-only table in the modern style. cols: [(id, heading)], rows: [tuple]."""
    tf = ttk.Frame(parent)
    tf.pack(fill="x", pady=(4, 0))
    tree = ttk.Treeview(tf, columns=[c for c, _ in cols], show="headings", style="Modern.Treeview",
                        height=height or max(1, min(len(rows), 8)))
    for i, (c, h) in enumerate(cols):
        tree.heading(c, text=h, anchor="w")
        tree.column(c, width=(widths or {}).get(c, 160), stretch=i == len(cols) - 1, anchor="w")
    for r in rows:
        tree.insert("", "end", values=r)
    ys = ttk.Scrollbar(tf, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=ys.set)
    tree.pack(side="left", fill="x", expand=True)
    if len(rows) > int(tree.cget("height")):
        ys.pack(side="right", fill="y")
    return tree


class LibrariesPage(ttk.Frame):
    """Every file the tool picks or copies (SLD, datasheet, BIS, fixed PDFs): what each covers,
    and which need attention. Read-only; rename or replace files in the folder itself."""

    def __init__(self, parent, app):
        super().__init__(parent, padding=(18, 14))
        self.app, self.body = app, None

    def refresh(self):
        from . import library, sld
        from .config import expiry_date
        st = self.app.current_tab().state
        if self.body:
            self.body.destroy()
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        _page_title(self.body, f"Libraries - {st.label}",
                    "Files the tool chooses by name or copies for every customer. To add, rename or replace a file, "
                    "open its folder; the tool notices the change by itself within a few seconds.")
        for d in st.catalog:
            if d.kind not in ("sld", "library", "fixed"):
                continue
            box = ttk.LabelFrame(self.body, text=d.name, padding=(12, 6))
            box.pack(fill="x", pady=(0, 10))
            top = ttk.Frame(box)
            top.pack(fill="x")
            folder = d.folder or (d.files[0]["file"].parent if d.files else None)
            state = (d.error and ("error", d.error.split(":")[0])) or \
                ((d.notes or d.warning or d.ignored) and ("warn", "check the files below")) or ("ok", "ready")
            bg, fg, _ = BADGE[state[0]]
            Badge(top, state[1], bg, fg).pack(side="left")
            if folder:
                tb.Button(top, text="Open folder", bootstyle="secondary-outline",
                          command=lambda f=folder: open_folder(f)).pack(side="right")
            rows = []
            if d.kind == "sld":
                entries, ignored = sld.scan(d.folder)
                rows = [(e["file"].name, "ok") for e in entries] + [(n, "name not readable: not used") for n in ignored]
                cols, widths = [("file", "File"), ("status", "Status")], {"file": 520}
            elif d.kind == "library":
                entries, ignored = library.scan(d.folder)
                notes = {n.split(":")[0]: n.split(":", 1)[1].strip() for n in d.notes}
                for e in entries:
                    covers = (f"{e['make']} {' / '.join(e.get('types') or [])} " if e["kind"] == "panel"
                              else f"{e['make']} ") + library._label(e["range"], "Wp" if e["kind"] == "panel" else "kW")
                    rows.append((e["file"].name, e["kind"].capitalize(), covers, notes.get(e["file"].name, "ok")))
                rows += [(n, "", "", "name not readable: not used") for n in ignored]
                cols = [("file", "File"), ("kind", "Panel / inverter"), ("covers", "Covers"), ("status", "Status")]
                widths = {"file": 380, "kind": 110, "covers": 260}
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
                    rows.append((p.name, status))
                cols, widths = [("file", "File"), ("status", "Status")], {"file": 520}
            if rows:
                self._files_toggle(top, box, cols, rows, widths)
        if st.fixed_docs:
            box = ttk.LabelFrame(self.body, text="Always added for every customer", padding=(12, 6))
            box.pack(fill="x", pady=(0, 10))
            top = ttk.Frame(box)
            top.pack(fill="x")
            rows = [(p.name, "ok" if p.exists() else "missing") for p, _ in st.fixed_docs]
            bg, fg, _ = BADGE["ok" if all(r[1] == "ok" for r in rows) else "error"]
            Badge(top, "ready" if all(r[1] == "ok" for r in rows) else "file missing", bg, fg).pack(side="left")
            self._files_toggle(top, box, [("file", "File"), ("status", "Status")], rows, {"file": 520})

    def _files_toggle(self, top, box, cols, rows, widths):
        """'Show files (n)' button: the list of files opens under it, and closes again."""
        holder = {"frame": None}

        def toggle():
            self.app.update_idletasks()
            if holder["frame"]:
                holder["frame"].destroy()
                holder["frame"] = None
                btn.configure(text=f"Show files ({len(rows)}) ▾")
            else:
                holder["frame"] = ttk.Frame(box)
                holder["frame"].pack(fill="x")
                _table(holder["frame"], cols, rows, widths=widths)
                btn.configure(text="Hide files ▴")
            self.app.update_idletasks()
            self.app._fit_page()
        btn = tb.Button(top, text=f"Show files ({len(rows)}) ▾", bootstyle="link", command=toggle)
        btn.pack(side="left", padx=10)


class RecordsPage(ttk.Frame):
    """Documents made (newest first) and customers skipped, from the tool's own files."""

    def __init__(self, parent, app):
        super().__init__(parent, padding=(18, 14))
        self.app, self.body = app, None

    def refresh(self):
        from .store import ExceptionList
        tab = self.app.current_tab()
        st = tab.state
        if self.body:
            self.body.destroy()
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        _page_title(self.body, f"Records and logs - {st.label}",
                    "What the tool made and what it skipped. These files are kept in the tool's own files folder.")
        btns = ttk.Frame(self.body)
        btns.pack(fill="x", pady=(0, 8))
        tb.Button(btns, text="Open log", bootstyle="secondary-outline",
                  command=lambda: open_folder(Path(st.data_dir) / "log.txt")).pack(side="left")
        tb.Button(btns, text="Open tool's files folder", bootstyle="secondary-outline",
                  command=lambda: open_folder(st.data_dir)).pack(side="left", padx=6)
        names = {c: r.get("customer_name", "") for c, r in tab.rows.items()}
        try:
            made = DocRecord(st.data_dir).load()
        except Exception as e:
            made = []
            ttk.Label(self.body, text=f"Cannot read the record: {e}", foreground=RED).pack(anchor="w")
        by_customer = {}
        for e in made:
            by_customer.setdefault(e.get("consumer_no", ""), []).append(e)
        box = ttk.LabelFrame(self.body, text=f"Documents made: {len(made)} for {len(by_customer)} customers",
                             padding=(12, 6))
        box.pack(fill="x", pady=(0, 10))
        tf = ttk.Frame(box)
        tf.pack(fill="x")
        tree = ttk.Treeview(tf, columns=("name", "what", "when", "by"), show="tree headings",
                            style="Modern.Treeview", height=12)
        for c, h, w in [("#0", "Consumer no", 190), ("name", "Customer", 200), ("what", "Documents", 260),
                        ("when", "Last made / made on", 170), ("by", "By", 90)]:
            tree.heading(c, text=h, anchor="w")
            tree.column(c, width=w, anchor="w", stretch=c == "what")
        pdfs = {}
        newest_first = sorted(by_customer.items(), key=lambda kv: max(x.get("created_at", "") for x in kv[1]),
                              reverse=True)
        for cno, entries in newest_first:
            last = max(x.get("created_at", "") for x in entries)
            parent = tree.insert("", "end", text=cno, open=False,
                                 values=(names.get(cno, ""), f"{len(entries)} document(s)", last, ""))
            for x in sorted(entries, key=lambda x: x.get("created_at", ""), reverse=True):
                iid = tree.insert(parent, "end", text="",
                                  values=("", f"{x.get('doc_id', '')} v{x.get('version', '')}",
                                          x.get("created_at", ""), x.get("created_by", "")))
                pdfs[iid] = x.get("pdf", "")
        ys = ttk.Scrollbar(tf, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=ys.set)
        tree.pack(side="left", fill="x", expand=True)
        ys.pack(side="right", fill="y")
        tree.bind("<Double-1>", lambda e: open_folder(pdfs[tree.focus()]) if tree.focus() in pdfs else None)
        ttk.Label(box, text="Click ▸ next to a customer to see the documents made. Double-click a document "
                  "to open its PDF.", foreground=MUTED).pack(anchor="w", pady=(4, 0))
        try:
            skipped = ExceptionList(st.data_dir).load()
        except Exception:
            skipped = []
        box = ttk.LabelFrame(self.body, text=f"Customers skipped ({len(skipped)})", padding=(12, 6))
        box.pack(fill="x")
        _table(box, [("when", "When"), ("cno", "Consumer no"), ("name", "Customer"), ("stage", "Stage"),
                     ("why", "Why")],
               [(e.get("when", ""), e.get("consumer_no", ""), e.get("customer_name", ""), e.get("stage", ""),
                 e.get("reason", "")) for e in reversed(skipped)][:300], height=6,
               widths={"when": 140, "cno": 120, "name": 170, "stage": 140})


class GeneratedPage(ttk.Frame):
    """What is really in the output folder: one row per customer folder, its PDFs under it.
    Double-click a customer to open the folder, a PDF to open the file."""

    def __init__(self, parent, app):
        super().__init__(parent, padding=(18, 14))
        self.app, self.body = app, None
        self.search = tk.StringVar()

    def refresh(self):
        st = self.app.current_tab().state
        out = Path(st.output_dir)
        if self.body:
            self.body.destroy()
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        _page_title(self.body, f"Generated documents - {st.label}",
                    f"The customer folders in {out}. Double-click a customer to open its folder; "
                    "click ▸ to see the PDFs and double-click one to open it.")
        bar = ttk.Frame(self.body)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Search").pack(side="left")
        ent = ttk.Entry(bar, textvariable=self.search, width=30)
        ent.pack(side="left", padx=6)
        tb.Button(bar, text="Open output folder", bootstyle="secondary-outline",
                  command=lambda: open_folder(out)).pack(side="right")
        folders = sorted((p for p in out.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime,
                         reverse=True) if out.is_dir() else []
        q = self.search.get().strip().lower()
        if q:
            folders = [p for p in folders if q in p.name.lower()]
        total = 0
        tf = ttk.Frame(self.body)
        tf.pack(fill="both", expand=True)
        tree = ttk.Treeview(tf, columns=("files", "when"), show="tree headings", style="Modern.Treeview",
                            height=16)
        for c, h, w in [("#0", "Customer folder", 480), ("files", "Documents", 140), ("when", "Last changed", 180)]:
            tree.heading(c, text=h, anchor="w")
            tree.column(c, width=w, anchor="w", stretch=c == "#0")
        self.paths = {}
        for f in folders:
            pdfs = sorted(f.glob("*.pdf"), key=lambda p: p.name.lower())
            total += len(pdfs)
            when = dt.datetime.fromtimestamp(f.stat().st_mtime).strftime("%d-%m-%Y %H:%M")
            parent = tree.insert("", "end", text=f.name, values=(f"{len(pdfs)} PDF(s)", when))
            self.paths[parent] = f
            for p in pdfs:
                iid = tree.insert(parent, "end", text=p.name, values=(
                    "", dt.datetime.fromtimestamp(p.stat().st_mtime).strftime("%d-%m-%Y %H:%M")))
                self.paths[iid] = p
        ys = ttk.Scrollbar(tf, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=ys.set)
        tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")
        tree.bind("<Double-1>", lambda e: open_folder(self.paths.get(tree.focus())))
        ttk.Label(self.body, text=f"{len(folders)} customer folder(s), {total} PDF(s)"
                  + ("" if out.is_dir() else " - the output folder does not exist yet"),
                  foreground=MUTED).pack(anchor="w", pady=(6, 0))
        ent.bind("<Return>", lambda e: self.refresh())
        ent.focus_set() if q else None
        ent.icursor("end")
        self.search_entry = ent


class ImportPage(ttk.Frame):
    """Bring customers into the sheet: from a CRM export file, or straight from Zoho."""

    def __init__(self, parent, app):
        super().__init__(parent, padding=(18, 14))
        self.app, self.body = app, None

    def refresh(self):
        app = self.app
        tab = app.current_tab()
        if self.body:
            self.body.destroy()
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        _page_title(self.body, "Import customers",
                    "New customers and changed values go into the customer sheet only after you check them in "
                    "the preview. Nothing is ever written to the CRM.")
        grid = ttk.Frame(self.body)
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1, uniform="imp")
        grid.columnconfigure(1, weight=1, uniform="imp")

        crm = ttk.LabelFrame(grid, text="", padding=(16, 12))
        crm.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        ttk.Label(crm, text=ICONS["sheet"], font=(ICON_FONT, 22), foreground=MUTED).pack(anchor="w")
        ttk.Label(crm, text="CRM export file", font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(6, 2))
        ttk.Label(crm, text="An Excel or CSV export from the CRM. Columns are matched with a saved mapping; "
                  "you can edit the mapping in the wizard.", foreground=MUTED, wraplength=420,
                  justify="left").pack(anchor="w")
        try:
            names = sorted(load_profiles(app.cfg.mapping_dir))
        except Exception:
            names = []
        ttk.Label(crm, text="Saved mappings: " + (", ".join(names) if names else "none yet (made at the first import)"),
                  foreground=MUTED, wraplength=420, justify="left").pack(anchor="w", pady=(8, 0))
        tb.Button(crm, text="Choose a file and import...", bootstyle="primary", padding=(14, 8),
                  command=lambda: ImportWizard(app)).pack(anchor="w", pady=(12, 0))

        zo = ttk.LabelFrame(grid, text="", padding=(16, 12))
        zo.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        ttk.Label(zo, text=ICONS["zoho"], font=(ICON_FONT, 22), foreground=MUTED).pack(anchor="w")
        ttk.Label(zo, text="Zoho", font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(6, 2))
        ttk.Label(zo, text="Reads the customers straight from Zoho (and downloads the sales invoices), then "
                  "opens the same preview as a file import.", foreground=MUTED, wraplength=420,
                  justify="left").pack(anchor="w")
        conf, text = zoho.load_config(app.cfg)
        ttk.Label(zo, text="Connected: ready to sync" if conf else text, foreground=GREEN if conf else ORANGE,
                  wraplength=420, justify="left").pack(anchor="w", pady=(8, 0))
        ttk.Label(zo, textvariable=tab.zoho_status, foreground=MUTED, wraplength=420,
                  justify="left").pack(anchor="w")
        tb.Button(zo, text="Sync from Zoho now", bootstyle="primary" if conf else "secondary-outline",
                  padding=(14, 8), command=tab.sync_zoho).pack(anchor="w", pady=(12, 0))
        if not conf:
            ttk.Label(zo, text="To turn it on: copy config\\zoho_config.example.json to config\\zoho_config.json "
                      "and fill it in (the file explains how).", foreground=MUTED, wraplength=420,
                      justify="left").pack(anchor="w", pady=(6, 0))


class SettingsPage(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=(18, 14))
        self.app, self.body = app, None

    def refresh(self):
        app = self.app
        if self.body:
            self.body.destroy()
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        _page_title(self.body, "Settings and help")
        look = ttk.LabelFrame(self.body, text="Look", padding=(12, 8))
        look.pack(fill="x", pady=(0, 10))
        tb.Checkbutton(look, text="Dark mode (remembered on this laptop)", variable=app.dark,
                       bootstyle="round-toggle", command=app._mode_changed).pack(anchor="w")
        sign = ttk.LabelFrame(self.body, text="Signature on sales invoices", padding=(12, 8))
        sign.pack(fill="x", pady=(0, 10))
        ttk.Label(sign, text="One image (png or jpg) of whoever signs now. To change the signer, replace that "
                  "image in the signature folder.", foreground=MUTED).pack(anchor="w")
        tb.Button(sign, text="Open signature folder", bootstyle="secondary-outline",
                  command=lambda: open_folder(app.cfg.signature_dir)).pack(anchor="w", pady=(6, 0))
        helpbox = ttk.LabelFrame(self.body, text="Help", padding=(12, 8))
        helpbox.pack(fill="x", pady=(0, 10))
        root = Path(app.cfg.root)
        for text, path in [("Tool rules and limitations (PDF)", root / "Tool rules and limitations.pdf"),
                           ("Where the data comes from (PDF)", root / "Where the data comes from.pdf"),
                           ("Settings and templates folder (config)", root / "config")]:
            r = ttk.Frame(helpbox)
            r.pack(fill="x", pady=2)
            ttk.Label(r, text=text).pack(side="left")
            tb.Button(r, text="Open", bootstyle="secondary-outline",
                      command=lambda p=path: open_folder(p)).pack(side="right")
        ttk.Label(self.body, text="Changes to the customer sheet, folders, templates, the catalog or library files are picked up by "
                  "themselves within a few seconds. Only an update of the tool's program needs a restart.",
                  foreground=MUTED).pack(anchor="w")


# ---------------------------------------------------------------- import wizard

class ImportWizard(tk.Toplevel):
    def __init__(self, app, source=None):
        super().__init__(app)
        self.app, self.cfg = app, app.cfg
        self.title("Import CRM export")
        self.geometry("980x680")
        self.transient(app)
        self.grab_set()
        self.profiles = load_profiles(self.cfg.mapping_dir)
        self.page = ttk.Frame(self, padding=10)
        self.page.pack(fill="both", expand=True)
        if source:
            self.use_source(*source)
        else:
            self.page_file()

    def use_source(self, name, headers, rows):
        """Records already read (Zoho): same mapping and change review as a file."""
        self.title(f"Sync from {name}")
        self.file, self.sheet = tk.StringVar(value=name), tk.StringVar(value="")
        self.headers, self.rows, self.hr = headers, rows, 1
        if not rows:
            messagebox.showinfo(name, "No records came back.", parent=self)
            self.destroy()
            return
        prof = self.profiles.get(name)
        problems = layout_problems(prof, headers, self.cfg.crm_fields) if prof else []
        if prof and not problems:
            self.profile = prof
            self.page_preview()
        else:
            self.page_mapping(prof or Profile(name=name), problems)

    def clear(self):
        for w in self.page.winfo_children():
            w.destroy()

    # page 1: file
    def page_file(self):
        self.clear()
        p = self.page
        ttk.Label(p, text="1. Choose the export file (Excel or CSV). It is only read, never changed.",
                  font=("", 10, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
        self.file = tk.StringVar()
        ttk.Entry(p, textvariable=self.file, width=90).grid(row=1, column=0, columnspan=2, sticky="we", pady=4)
        ttk.Button(p, text="Browse...", command=self.browse).grid(row=1, column=2)
        ttk.Label(p, text="Mapping:").grid(row=2, column=0, sticky="w")
        names = list(self.profiles) + ["(new mapping)"]
        self.profile_name = tk.StringVar(value=names[0])
        ttk.Combobox(p, textvariable=self.profile_name, values=names, state="readonly", width=40
                     ).grid(row=2, column=1, sticky="w")
        ttk.Label(p, text="Sheet:").grid(row=3, column=0, sticky="w")
        self.sheet = tk.StringVar()
        self.sheet_box = ttk.Combobox(p, textvariable=self.sheet, state="readonly", width=40)
        self.sheet_box.grid(row=3, column=1, sticky="w")
        ttk.Label(p, text="Header row:").grid(row=4, column=0, sticky="w")
        self.header_row = tk.IntVar(value=0)
        ttk.Spinbox(p, from_=0, to=50, textvariable=self.header_row, width=6).grid(row=4, column=1, sticky="w")
        ttk.Label(p, text="(0 = find it automatically)", foreground=MUTED).grid(row=5, column=1, sticky="w")
        ttk.Button(p, text="Next >", command=self.read_file).grid(row=6, column=2, pady=12)

    def browse(self):
        f = filedialog.askopenfilename(parent=self, filetypes=[("Excel or CSV", "*.xlsx *.xlsm *.csv"),
                                                                ("All files", "*.*")])
        if f:
            self.file.set(f)
            try:
                sheets = importer.list_sheets(f)
            except Exception as e:
                messagebox.showerror("Cannot open", str(e), parent=self)
                return
            self.sheet_box.configure(values=sheets)
            prof = self.profiles.get(self.profile_name.get())
            self.sheet.set(prof.sheet if prof and prof.sheet in sheets else (sheets[0] if sheets else ""))

    def read_file(self):
        path = self.file.get()
        if not path or not Path(path).is_file():
            messagebox.showinfo("Import", "Choose a file first.", parent=self)
            return
        try:
            raw = importer.read_raw(path, self.sheet.get() or None)
        except Exception as e:
            messagebox.showerror("Cannot read file", str(e), parent=self)
            return
        prof = self.profiles.get(self.profile_name.get())
        hr = self.header_row.get() or (prof.header_row if prof else 0) or importer.guess_header_row(raw)
        self.headers, self.rows = importer.table(raw, hr)
        if not self.rows:
            messagebox.showinfo("Import", f"No data rows found below header row {hr}.", parent=self)
            return
        self.hr = hr
        if prof:
            problems = layout_problems(prof, self.headers, self.cfg.crm_fields)
            if not problems and (prof.sheet or None) == (self.sheet.get() or None):
                self.profile = prof
                self.page_preview()
                return
            self.page_mapping(prof, problems)
        else:
            self.page_mapping(Profile(name=""), [])

    # page 2: mapping
    def page_mapping(self, prof, problems):
        self.clear()
        p = self.page
        ttk.Label(p, text="2. Match our fields to the export's columns", font=("", 10, "bold")).pack(anchor="w")
        if problems:
            ttk.Label(p, text="The export layout has changed since this mapping was saved. Please check:\n- "
                      + "\n- ".join(problems), foreground=RED, wraplength=900, justify="left").pack(anchor="w")
        top = ttk.Frame(p)
        top.pack(fill="x", pady=4)
        ttk.Label(top, text="Mapping name (e.g. GrowSmart):").pack(side="left")
        self.new_name = tk.StringVar(value=prof.name)
        ttk.Entry(top, textvariable=self.new_name, width=30).pack(side="left", padx=4)
        ttk.Label(top, text="* = needed for import", foreground=MUTED).pack(side="right")

        sc = Scrollable(p)
        sc.pack(fill="both", expand=True)
        g = sc.inner
        choices = [""] + self.headers
        self.col_vars, self.samples = {}, {}
        for r, f in enumerate(self.cfg.crm_fields):
            ttk.Label(g, text=f.label + (" *" if f.import_required else "")).grid(row=r, column=0, sticky="nw", pady=2)
            cell = ttk.Frame(g)
            cell.grid(row=r, column=1, sticky="w")
            self.col_vars[f.id] = []
            sample = tk.StringVar()
            self.samples[f.id] = sample
            ttk.Label(g, textvariable=sample, foreground=MUTED, width=45).grid(row=r, column=3, sticky="nw")
            preset = [c for c in prof.columns.get(f.id, []) if c in self.headers] or self.suggest(f)
            for c in (preset or [""]):
                self.add_combo(cell, f, choices, c)
            if f.multi:
                ttk.Button(g, text="+ column", width=9,
                           command=lambda cell=cell, f=f: self.add_combo(cell, f, choices, "")
                           ).grid(row=r, column=2, sticky="nw")
        self.state_frame = ttk.LabelFrame(p, text="State values in this export", padding=6)
        self.state_frame.pack(fill="x", pady=4)
        self.prof_draft = prof
        self.state_vars = {}
        self.fill_state_values()
        ttk.Button(p, text="Save mapping and preview >", command=self.save_mapping).pack(anchor="e", pady=6)

    def suggest(self, f):
        norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
        for h in self.headers:
            if norm(h) in (norm(f.label), norm(f.id)):
                return [h]
        return []

    def add_combo(self, cell, f, choices, value):
        v = tk.StringVar(value=value)
        cb = ttk.Combobox(cell, textvariable=v, values=choices, state="readonly", width=38)
        cb.pack(anchor="w")
        v.trace_add("write", lambda *a: self.update_sample(f))
        self.col_vars[f.id].append(v)
        self.update_sample(f)

    def update_sample(self, f):
        cols = [v.get() for v in self.col_vars[f.id] if v.get()]
        sample = ""
        for _, rec in self.rows[:50]:
            vals = [V.clean_text(rec.get(c)) for c in cols]
            if any(vals):
                sample = " | ".join(vals)
                break
        self.samples[f.id].set(("e.g. " + sample[:60]) if sample else "")
        if f.type == "state" and hasattr(self, "state_frame"):
            self.fill_state_values()

    def fill_state_values(self):
        for w in self.state_frame.winfo_children():
            w.destroy()
        cols = [v.get() for v in self.col_vars.get("state", []) if v.get()]
        if not cols:
            ttk.Label(self.state_frame, text="Choose the State column above.").pack(anchor="w")
            return
        seen = sorted({V.clean_text(rec.get(cols[0])) for _, rec in self.rows})
        labels = {sid: st.label for sid, st in self.cfg.states.items()}
        opts = list(labels.values()) + [UNKNOWN]
        old = dict(self.state_vars)
        self.state_vars = {}
        for i, val in enumerate(seen):
            ttk.Label(self.state_frame, text=repr(val) if val else "(empty)").grid(row=i // 3, column=(i % 3) * 2, sticky="w")
            if old.get(val.lower()):
                pre = old[val.lower()].get()
            else:
                sid = resolve_state(val, self.prof_draft, self.cfg.states)
                pre = labels.get(sid, UNKNOWN)
            v = tk.StringVar(value=pre)
            cb = ttk.Combobox(self.state_frame, textvariable=v, values=opts, state="readonly", width=22)
            cb.grid(row=i // 3, column=(i % 3) * 2 + 1, sticky="w", padx=(2, 16))
            if not val:
                cb.state(["disabled"])
            self.state_vars[val.lower()] = v

    def save_mapping(self):
        name = self.new_name.get().strip()
        if not name:
            messagebox.showinfo("Mapping", "Give the mapping a name, e.g. GrowSmart.", parent=self)
            return
        columns = {}
        for fid, vars_ in self.col_vars.items():
            cols = list(dict.fromkeys(v.get() for v in vars_ if v.get()))
            if cols:
                columns[fid] = cols
        missing = [f.label for f in self.cfg.crm_fields if f.import_required and f.id not in columns]
        if missing:
            messagebox.showinfo("Mapping", "Please choose a column for: " + ", ".join(missing), parent=self)
            return
        by_label = {st.label: sid for sid, st in self.cfg.states.items()}
        state_values = dict(self.prof_draft.state_values)
        for val, v in self.state_vars.items():
            if val:
                state_values[val] = by_label.get(v.get(), "")
        self.profile = Profile(name=name, columns=columns, state_values=state_values,
                               known_headers=self.headers, sheet=self.sheet.get() or None, header_row=self.hr)
        try:
            save_profile(self.cfg.mapping_dir, self.profile)
        except OSError as e:
            messagebox.showerror("Mapping", f"Could not save the mapping: {e}", parent=self)
            return
        self.page_preview()

    # page 3: preview and changes
    def page_preview(self):
        self.clear()
        p = self.page
        try:
            self.plan = importer.plan_import(self.cfg, self.profile, self.rows, Path(self.file.get()).name)
        except Exception as e:
            messagebox.showerror("Import", str(e), parent=self)
            return
        ttk.Label(p, text=f"3. Check and import  (mapping: {self.profile.name})",
                  font=("", 10, "bold")).pack(anchor="w")
        ttk.Label(p, text=self.plan.summary(self.cfg.states), justify="left").pack(anchor="w", pady=4)
        ttk.Button(p, text="Edit mapping", command=lambda: self.page_mapping(self.profile, [])).pack(anchor="w")

        self.accepted = {c.key for c in self.plan.changes if c.default_accept}
        if self.plan.changes:
            ttk.Label(p, text="Changed values (double-click a line to switch between keeping ours and "
                              "taking the export's):").pack(anchor="w", pady=(8, 0))
            cols = ("use", "state", "consumer_no", "customer", "field", "current", "export")
            self.ctree = ttk.Treeview(p, columns=cols, show="headings", height=10)
            for c, w in zip(cols, (90, 80, 110, 150, 140, 180, 180)):
                self.ctree.heading(c, text=c.replace("_", " ").capitalize())
                self.ctree.column(c, width=w)
            for i, c in enumerate(self.plan.changes):
                label = self.cfg.field_by_id[c.field].label if c.field in self.cfg.field_by_id else c.field
                self.ctree.insert("", "end", iid=str(i), values=(
                    "", self.cfg.states[c.state].label, c.consumer_no, c.customer_name, label,
                    c.old or "(empty)", c.new or "(empty)"))
            self.ctree.bind("<Double-1>", self.toggle_change)
            self.ctree.pack(fill="both", expand=True)
            self.show_choices()
            b = ttk.Frame(p)
            b.pack(fill="x")
            ttk.Button(b, text="Take all from export", command=lambda: self.set_all(True)).pack(side="left")
            ttk.Button(b, text="Keep all current", command=lambda: self.set_all(False)).pack(side="left", padx=4)
        if self.plan.problems:
            ttk.Label(p, text="Rows not imported:", foreground=RED).pack(anchor="w", pady=(8, 0))
            t = tk.Text(p, height=6, wrap="word")
            t.insert("end", "\n".join(self.plan.problems))
            t.configure(state="disabled")
            t.pack(fill="x")
        ttk.Button(p, text="Import", command=self.do_import).pack(anchor="e", pady=8)

    def show_choices(self):
        for i, c in enumerate(self.plan.changes):
            self.ctree.set(str(i), "use", "export" if c.key in self.accepted else "keep current")

    def toggle_change(self, _e):
        for iid in self.ctree.selection():
            key = self.plan.changes[int(iid)].key
            self.accepted.symmetric_difference_update({key})
        self.show_choices()

    def set_all(self, take):
        self.accepted = {c.key for c in self.plan.changes} if take else set()
        self.show_choices()

    def do_import(self):
        try:
            summary = importer.apply_import(self.cfg, self.plan, self.accepted)
        except StoreError as e:
            messagebox.showerror("Import", str(e), parent=self)
            return
        messagebox.showinfo("Import done", summary, parent=self)
        self.destroy()
        self.app.refresh_all()


# ---------------------------------------------------------------- main window

class App(tb.Window):
    def __init__(self, cfg=None):
        cfg = cfg or AppConfig()
        self._ui_file = Path(cfg.root) / "data" / "ui_settings.json"     # per laptop, not shared
        super().__init__(themename=THEMES[self._load_mode()])
        self.cfg = cfg
        self.title("KathirVault - Customer Documents")
        self.geometry(f"{min(1500, self.winfo_screenwidth())}x{min(860, self.winfo_screenheight() - 80)}+0+0")
        try:
            self.state("zoomed")                    # full screen on laptops (1366 x 768)
        except tk.TclError:
            pass
        self.dark = tk.BooleanVar(value=self._load_mode() == "dark")
        self.sid = next(iter(self.cfg.states))
        self._set_icon()
        self._table_style()
        self._build_sidebar()
        host = ttk.Frame(self)
        host.pack(side="left", fill="both", expand=True)
        page = self._scrollable_page(host)
        self.pages = {"dashboard": DashboardPage(page, self), "libraries": LibrariesPage(page, self),
                      "records": RecordsPage(page, self), "settings": SettingsPage(page, self),
                      "import": ImportPage(page, self), "generated": GeneratedPage(page, self)}
        self.tabs = []
        self.state_tabs = {}
        for sid in self.cfg.states:                 # the same screen as before, one per state
            tab = StateTab(page, self, sid)
            self.tabs.append(tab)
            self.state_tabs[sid] = tab
        self.unassigned = UnassignedTab(page, self)
        self.pages["unassigned"] = self.unassigned
        self._page = page
        self.current = None
        self.show("dashboard")
        _navy_title_bar(self)
        self._cfp = watch.config_fp(self.cfg)
        self._dfp = {t.sid: watch.data_fp(t.state) for t in self.tabs}
        self.after(self.WATCH_MS, self._watch)

    # ---- automatic refresh: no need to close and reopen after changing files
    WATCH_MS = 3000

    def _watch(self):
        try:
            if not any(t.busy for t in self.tabs) and not self._dialog_open():
                cfp = watch.config_fp(self.cfg)
                if cfp != self._cfp:
                    self._cfp = cfp
                    self._reload_config()
                else:
                    changed = False
                    for t in self.tabs:
                        if watch.data_fp(t.state) != self._dfp.get(t.sid):
                            t.refresh(quiet=True)
                            self._dfp[t.sid] = watch.data_fp(t.state)    # after EB values were saved
                            changed = True
                    if changed:
                        if self.current in LIVE_PAGES and self.current not in ("settings", "import"):
                            self.pages[self.current].refresh()
                        self._note(f"Updated {dt.datetime.now():%H:%M:%S}")
        except Exception as e:                  # never stop the window because of a check
            self._note(f"Auto refresh: {e}"[:60])
        finally:
            self.after(self.WATCH_MS, self._watch)

    def _dialog_open(self):
        return any(isinstance(w, tk.Toplevel) and w.winfo_exists() for w in self.winfo_children())

    def _note(self, text):
        self.status_note.set(text)

    def _reload_config(self):
        """Templates, catalog, state rules or library files changed: read them again and rebuild
        the state pages. Ticks, search, filter and selection are kept."""
        try:
            new = AppConfig(self.cfg.root)
        except Exception as e:
            self._note("Settings not reloaded: a file has an error")
            messagebox.showerror("Settings changed", f"The changed settings could not be read, so the tool "
                                 f"keeps the previous ones until the file is fixed:\n\n{e}")
            return
        for sid, st in new.states.items():      # folders chosen for this session stay
            if sid in self.cfg.states:
                for k in ("eb_pdf_dir", "invoice_pdf_dir", "geotag_dir", "post_kseb_dir"):
                    setattr(st, k, getattr(self.cfg.states[sid], k))
        self.cfg = new
        kept = {}
        for t in self.tabs:
            kept[t.sid] = ({k: v.get() for k, v in t.doc_vars.items()}, t.search.get(), t.only.get(),
                           t.tree.selection(), t.new_version.get())
            t.files_page.destroy()
            t.destroy()
        self.tabs, self.state_tabs = [], {}
        for sid in self.cfg.states:
            tab = StateTab(self._page, self, sid)
            self.tabs.append(tab)
            self.state_tabs[sid] = tab
            if sid in kept:
                ticks, search, only, sel, nv = kept[sid]
                tab._muted = True
                for k, v in ticks.items():
                    d = tab.state.doc(k) if k in tab.doc_vars else None
                    if d and not d.error:
                        tab.doc_vars[k].set(v)
                tab._muted = False
                tab.new_version.set(nv)
                tab.search.set(search)
                tab.only.set(only)
                tab.fill_table()
                keep = [i for i in sel if tab.tree.exists(i)]
                if keep:
                    tab.tree.selection_set(keep)
        self._dfp = {t.sid: watch.data_fp(t.state) for t in self.tabs}
        self.show(self.current or "dashboard")
        self._note(f"Settings reloaded {dt.datetime.now():%H:%M:%S}")

    def show_customers(self, only):
        """Customers page with the filter set, e.g. from a dashboard card ('Ready to make')."""
        self.show("docs")
        tab = self.current_tab()
        tab.search.set("")
        tab.only.set(only)

    def _set_icon(self):
        """KathirVault logo (K with sun) on the window and the taskbar. Inside the .exe the
        assets are packed with it; run from Python they are in the assets folder."""
        import sys
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "assets"
        try:
            self.iconbitmap(default=str(base / "kathirvault.ico"))
        except Exception:
            pass
        try:
            self._logo = tk.PhotoImage(file=str(base / "kathirvault_logo.png")).subsample(32, 32)  # 32 px
        except Exception:
            self._logo = None

    def _table_style(self):
        """Taller rows, larger text and bold headings for every table (set again after a theme switch)."""
        s = self.style
        s.configure("Modern.Treeview", rowheight=30, font=("Segoe UI", 10), borderwidth=0)
        s.configure("Modern.Treeview.Heading", font=("Segoe UI", 10, "bold"), padding=(6, 8))

    # ---- sidebar and pages
    def _paint(self, widget, **colours):
        """Fixed colours (sidebar) that the theme must not change: put back after a theme switch."""
        widget.configure(**colours)
        self._painted.append((widget, colours))
        return widget

    def _build_sidebar(self):
        self._painted = []
        sb = self._paint(tk.Frame(self, width=210, padx=8, pady=12), bg=NAVY)
        sb.pack(side="left", fill="y")
        sb.pack_propagate(False)
        self._paint(tk.Label(sb, text="  KathirVault", font=("Segoe UI", 16, "bold"), anchor="w",
                             image=self._logo or "", compound="left"),
                    bg=NAVY, fg="#ffffff").pack(fill="x", padx=6, pady=(0, 14))
        self.nav = {}
        for key, text in [("dashboard", "Dashboard"), ("docs", "Customers"), ("import", "Import"),
                          ("unassigned", "Unassigned"), ("libraries", "Libraries"), ("files", "Files and folders"),
                          ("generated", "Generated documents"), ("records", "Records and logs")]:
            self.nav[key] = self._nav_item(sb, text, lambda k=key: self.show(k), ICONS[key])
        self._paint(tk.Label(sb, text="STATE", font=("Segoe UI", 8, "bold"), anchor="w"),
                    bg=NAVY, fg=NAVY_TEXT).pack(fill="x", padx=8, pady=(18, 2))
        self.state_nav = {}
        for sid, st in self.cfg.states.items():
            self.state_nav[sid] = self._nav_item(sb, st.label, lambda s=sid: self.set_state(s), ICONS["state"])
        bottom = self._paint(tk.Frame(sb), bg=NAVY)
        bottom.pack(side="bottom", fill="x")
        self.nav["settings"] = self._nav_item(bottom, "Settings and help", lambda: self.show("settings"),
                                              ICONS["settings"])
        self.mode_item = self._nav_item(bottom, "", self._toggle_mode)
        self._mode_text()
        self._paint(tk.Label(bottom, text=f"{dt.date.today():%d-%m-%Y}", anchor="w", font=("Segoe UI", 9)),
                    bg=NAVY, fg=NAVY_TEXT).pack(fill="x", padx=12, pady=(6, 0))
        self.status_note = tk.StringVar(value="Auto refresh on")
        self._paint(tk.Label(bottom, textvariable=self.status_note, anchor="w", font=("Segoe UI", 8),
                             wraplength=165, justify="left"),
                    bg=NAVY, fg=NAVY_TEXT).pack(fill="x", padx=12, pady=(2, 0))

    def _nav_item(self, parent, text, command, icon=""):
        w = NavItem(parent, text, icon, command)
        self._painted.append((w, {}))       # NavItem.paint() puts its own colours back
        return w

    def _mark(self, items, chosen):
        for k, w in items.items():
            w.set_on(k == chosen)

    def current_tab(self):
        return self.state_tabs[self.sid]

    def show(self, key):
        """Show one page. 'docs' and 'files' are the chosen state's Customers and Files pages."""
        for w in list(self.pages.values()) + self.tabs + [t.files_page for t in self.tabs]:
            w.pack_forget()
        tab = self.current_tab()
        target = tab if key == "docs" else tab.files_page if key == "files" else self.pages[key]
        if key in LIVE_PAGES:
            target.refresh()
        target.pack(fill="both", expand=True)
        self.current = key
        self._mark(self.nav, key)
        self._mark(self.state_nav, self.sid)
        self.update_idletasks()                  # the scroll area takes the new page's height
        self._fit_page()
        for c in self.winfo_children():          # start each page at the top
            for cc in c.winfo_children():
                if cc.winfo_class() == "Canvas":
                    cc.yview_moveto(0)

    def set_state(self, sid):
        self.sid = sid
        self.show(self.current if self.current not in (None, "unassigned") else "dashboard")

    def open_customer(self, cno):
        """From the dashboard: the customer's row in the table, selected, with its full status."""
        self.show("docs")
        tab = self.current_tab()
        if not tab.tree.exists(cno):
            tab.search.set("")
            tab.only.set("All")
            tab.fill_table()
        if tab.tree.exists(cno):
            tab.tree.selection_set(cno)
            tab.tree.see(cno)

    def _toggle_mode(self):
        self.dark.set(not self.dark.get())
        self._mode_changed()

    def _mode_changed(self):
        """self.dark already holds the new choice (sidebar item or the Settings switch)."""
        self._switch_mode()
        self._mode_text()
        self._table_style()
        self.after(60, self._repaint)

    def _repaint(self):
        """The theme recolours plain widgets; put the sidebar and dashboard colours back."""
        for w, colours in self._painted:
            if not w.winfo_exists():
                continue
            if isinstance(w, NavItem):
                w.paint()
            else:
                w.configure(**colours)
        self._mark(self.nav, self.current)
        self._mark(self.state_nav, self.sid)
        self._table_style()
        if self.current in LIVE_PAGES:
            self.pages[self.current].refresh()

    def _mode_text(self):
        dark = self.dark.get()
        self.mode_item.set_text("Light mode" if dark else "Dark mode", ICONS["light"] if dark else ICONS["dark"])

    def _load_mode(self) -> str:
        try:
            mode = json.loads(self._ui_file.read_text(encoding="utf-8")).get("mode", "light")
        except (OSError, ValueError):
            mode = "light"
        return mode if mode in THEMES else "light"

    def _switch_mode(self):
        mode = "dark" if self.dark.get() else "light"
        self.style.theme_use(THEMES[mode])
        try:                                   # remembered on this laptop only; failing to save is harmless
            self._ui_file.parent.mkdir(parents=True, exist_ok=True)
            self._ui_file.write_text(json.dumps({"mode": mode}), encoding="utf-8")
        except OSError:
            pass

    MIN_W, MIN_H = 1150, 680     # below this the page scrolls instead of squeezing the layout

    def _scrollable_page(self, host):
        """The page area scrolls when it is smaller than the layout (small screens, laptop).
        The sidebar stays where it is."""
        canvas = tk.Canvas(host, highlightthickness=0)
        ys = ttk.Scrollbar(host, orient="vertical", command=canvas.yview)
        xs = ttk.Scrollbar(host, orient="horizontal", command=canvas.xview)
        canvas.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        ys.pack(side="right", fill="y")
        xs.pack(side="bottom", fill="x")
        canvas.pack(side="left", fill="both", expand=True)
        page = ttk.Frame(canvas)
        win = canvas.create_window((0, 0), window=page, anchor="nw")

        def fit(e):
            # tall enough for everything inside (the document list grows with warnings)
            w = max(e.width, self.MIN_W)
            h = max(e.height, self.MIN_H, page.winfo_reqheight())
            canvas.itemconfigure(win, width=w, height=h)
            canvas.configure(scrollregion=(0, 0, w, h))
        canvas.bind("<Configure>", fit)
        self._fit_page = lambda *a: fit(type("E", (), {"width": canvas.winfo_width(),
                                                       "height": canvas.winfo_height()})())
        page.bind("<Configure>", self._fit_page)

        def wheel(e):       # the table and the results box keep their own scrolling
            if e.widget.winfo_class() not in ("Treeview", "Text", "TCombobox", "Listbox"):
                canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
        self.bind_all("<MouseWheel>", wheel, add="+")
        return page

    def refresh_all(self):
        for t in self.tabs:
            t.refresh()
        self.unassigned.refresh()
        if self.current in LIVE_PAGES:
            self.pages[self.current].refresh()
        if hasattr(self, "_dfp"):
            self._dfp = {t.sid: watch.data_fp(t.state) for t in self.tabs}


def main():
    App().mainloop()
