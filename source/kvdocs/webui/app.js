/* KathirVault Customer Documents - the window. Everything is read from and done by the Python engine
   through window.pywebview.api (kvdocs/webapi.py); this file only draws the pages. */
"use strict";

const I = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const ICON = {
  dashboard: I('<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>'),
  customers: I('<circle cx="9" cy="8" r="4"/><path d="M2 21v-1a7 7 0 0 1 14 0v1"/><path d="M16 4a4 4 0 0 1 0 8M22 21v-1a7 7 0 0 0-4-6"/>'),
  import: I('<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/>'),
  unassigned: I('<circle cx="12" cy="8" r="4"/><path d="M4 21v-1a8 8 0 0 1 16 0v1"/>'),
  libraries: I('<path d="M4 19V5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M8 7h7M8 11h5"/>'),
  files: I('<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'),
  generated: I('<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 14l2 2 4-4"/>'),
  records: I('<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v5l3 3"/>'),
  settings: I('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>'),
  moon: I('<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>'),
  sun: I('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
  pin: I('<path d="M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12z"/><circle cx="12" cy="9" r="2.5"/>'),
  doc: I('<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>'),
  warn: I('<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>'),
  check: I('<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>'),
  bell: I('<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0"/>'),
  sheet: I('<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18"/>'),
  photo: I('<rect x="3" y="5" width="18" height="15" rx="2"/><circle cx="12" cy="12.5" r="3.5"/><path d="M8 5l1.5-2h5L16 5"/>'),
  sign: I('<path d="M3 17c3-3 4.5-9 6.5-9S10 15 12 15s2.5-4 4-4 1.5 3 5 3"/><path d="M3 21h18"/>'),
  cloud: I('<path d="M17.5 19H7a5 5 0 1 1 1-9.9A6 6 0 0 1 19.5 11 4 4 0 0 1 17.5 19z"/>'),
  play: I('<path d="m6 4 14 8-14 8z"/>'),
  save: I('<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><path d="M17 21v-8H7v8M7 3v5h8"/>'),
  folder: I('<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'),
};
const PAGES = [["dashboard", "Dashboard"], ["customers", "Customers"], ["import", "Import"], ["unassigned", "Unassigned"],
  ["libraries", "Libraries"], ["files", "Files and folders"], ["generated", "Generated documents"], ["records", "Records and logs"]];
const FOLDER_ICON = { sheet_file: "sheet", eb_pdf_dir: "doc", invoice_pdf_dir: "doc", geotag_dir: "photo", post_kseb_dir: "doc",
  output_dir: "folder", data_dir: "records" };

const S = { states: [], sid: null, page: "dashboard", mode: "light", docs: {}, ticks: {}, only: "All", q: "",
  sel: new Set(), focus: null, open: new Set(), job: null, jobSid: null, results: {}, settingsTab: "general",
  genQ: "" };
let api;

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const $ = (sel) => document.querySelector(sel);
const badge = (level, text) => `<span class="badge ${esc(level)}">${esc(text)}</span>`;
const levelOf = (k) => ({ ok: "ok", part: "warn", bad: "error", partly: "warn", stopped: "error", warn: "warn", error: "error" }[k] || k);

function toast(text, ms = 3500) {
  const t = $("#toast"); t.textContent = text; t.style.display = "block";
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.style.display = "none"), ms);
}
function modal(title, body, buttons = [["Close", null]]) {
  return new Promise((resolve) => {
    const root = $("#modal-root");
    root.innerHTML = `<div class="modal-back"><div class="modal"><h2>${esc(title)}</h2><div>${body}</div>
      <div class="actions">${buttons.map(([t, v, p], i) => `<button data-i="${i}" class="${p ? "primary" : ""}">${esc(t)}</button>`).join("")}</div></div></div>`;
    root.querySelectorAll(".actions button").forEach((b) => b.onclick = () => {
      const v = buttons[+b.dataset.i][1];
      const keep = typeof v === "function" ? v() : false;
      if (keep === true) return;
      root.innerHTML = ""; resolve(typeof v === "function" ? null : v);
    });
  });
}
const modalOpen = () => !!$("#modal-root").innerHTML;
const ask = (title, text) => modal(title, `<p class="status-box">${esc(text)}</p>`, [["Cancel", false], ["Yes", true, true]]);
async function openPath(p) { const r = await api.open_path(p); if (!r.ok) toast(r.error); }

/* ---------------------------------------------------------------- sidebar */
function navItem(key, label, icon, on, act) {
  return `<div class="nav-item ${on ? "on" : ""}" data-act="${act}" data-key="${key}">${ICON[icon] || ""}<span>${esc(label)}</span></div>`;
}
function drawSidebar() {
  $("#nav").innerHTML = PAGES.map(([k, l]) => navItem(k, l, k, S.page === k, "page")).join("");
  $("#states").innerHTML = S.states.map((s) => navItem(s.id, s.label, "pin", S.sid === s.id, "state")).join("");
  $("#nav-bottom").innerHTML = navItem("settings", "Settings and help", "settings", S.page === "settings", "page")
    + navItem("mode", S.mode === "dark" ? "Light mode" : "Dark mode", S.mode === "dark" ? "sun" : "moon", false, "mode");
  document.querySelectorAll(".side .nav-item").forEach((n) => n.onclick = () => {
    if (n.dataset.act === "page") go(n.dataset.key);
    else if (n.dataset.act === "state") { S.sid = n.dataset.key; S.tab = "main"; S.sel.clear(); loadDocs().then(render); drawSidebar(); }
    else { S.mode = S.mode === "dark" ? "light" : "dark"; applyMode(); api.set_mode(S.mode); drawSidebar(); }
  });
}
function applyMode() { document.documentElement.classList.toggle("dark", S.mode === "dark"); }
function go(page) { S.page = page; render.last = null; drawSidebar(); render(); $("#main").scrollTop = 0; }

/* ---------------------------------------------------------------- data helpers */
async function loadDocs() {
  const d = await api.documents(S.sid);
  S.docs[S.sid] = d;
  const t = (S.ticks[S.sid] = S.ticks[S.sid] || {});
  for (const doc of d.docs) {
    if (doc.error) t[doc.id] = false;
    else if (!(doc.id in t)) t[doc.id] = doc.default_on;
  }
}
const onTab = () => S.page === "customers" && S.tab === "tab";
const ticks = () => onTab() ? (S.ticks[S.sid + "#tab"] = S.ticks[S.sid + "#tab"] || {}) : (S.ticks[S.sid] || {});
const tickedIds = () => Object.entries(ticks()).filter(([, v]) => v).map(([k]) => k);
const label = () => (S.states.find((s) => s.id === S.sid) || {}).label || "";

/* ---------------------------------------------------------------- pages */
async function render() {
  const main = $("#main");
  const active = document.activeElement && document.activeElement.id;
  const caret = active && document.activeElement.selectionStart;
  const page = S.page, top = main.scrollTop;
  const inner = [...main.querySelectorAll(".table-wrap")].map((w) => w.scrollTop);
  try {
    const html = await PAGE[page]();
    if (page !== S.page) return;                       // the user moved on meanwhile
    main.innerHTML = html;
    (BIND[page] || (() => {}))();
  } catch (e) {
    main.innerHTML = `<div class="card"><h2>Something went wrong</h2><p class="mono">${esc(e && (e.message || e))}</p></div>`;
  }
  if (render.last === page) {                          // same page redrawn: keep where the user was
    main.scrollTop = top;
    main.querySelectorAll(".table-wrap").forEach((w, i) => (w.scrollTop = inner[i] || 0));
  }
  render.last = page;
  if (active && document.getElementById(active)) {
    const el = document.getElementById(active); el.focus();
    try { el.setSelectionRange(caret, caret); } catch (_) {}
  }
}
const head = (title, sub, right = "") =>
  `<div class="page-head"><div><h1>${esc(title)}</h1>${sub ? `<p class="sub">${esc(sub)}</p>` : ""}</div><div class="row">${right}</div></div>`;

const PAGE = {}, BIND = {};

/* Dashboard */
PAGE.dashboard = async () => {
  const d = await api.dashboard(S.sid, tickedIds());
  const h = new Date().getHours();
  const hello = h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  const stat = (cls, lbl, val, icon, go) =>
    `<div class="stat ${cls}" data-go="${go}" style="background:var(--${cls})">${ICON[icon]}<div class="label">${lbl}</div><div class="value">${val}</div><div class="open">Open &rsaquo;</div></div>`;
  const top = Math.max(1, ...d.per_day.map((x) => x.n));
  return head(`${hello}, ${d.label}`, "", `<button class="primary" data-go="customers">${ICON.play}Create documents</button>`)
    + `<div class="grid4">${stat("blue", "Ready to make", d.ready, "doc", "ready")}${stat("orange", "Needs attention", d.attention.length, "warn", "attention")}${stat("green", "Customers done this week", d.made_week, "check", "records")}${stat("red", "Library alerts", d.alerts, "bell", "libraries")}</div>`
    + `<div class="card"><h2>Needs attention</h2>${d.attention.length ? d.attention.slice(0, 10).map((a) =>
      `<div class="list-row click" data-cno="${esc(a.cno)}"><div><b>${esc(a.name)}</b><div class="muted small">${esc(a.reason)}</div></div>${badge(levelOf(a.kind), a.kind === "stopped" ? "Stopped" : "OK except")}</div>`).join("")
      : `<p class="muted">Nothing needs attention.</p>`}${d.attention.length > 10 ? `<p class="muted small">and ${d.attention.length - 10} more</p>` : ""}</div>`
    + `<div class="grid3"><div class="card"><h2>Library health</h2>${d.library.map((l) =>
      `<div class="list-row click" data-go="libraries"><span>${esc(l.name)}</span>${badge(l.level, l.text)}</div>`).join("")}</div>`
    + `<div class="card"><h2>Folders</h2>${d.folders.map((f) =>
      `<div class="list-row click" data-go="files"><span>${esc(f.name)}</span>${badge(f.level, f.status)}</div>`).join("")}</div>`
    + `<div class="card"><h2>This week: customers who got documents</h2>${d.per_day.map((x) =>
      `<div class="row" style="margin:7px 0"><span class="small" style="width:56px">${esc(x.day)}</span><div class="bar"><div style="width:${(x.n * 100) / top}%"></div></div><span class="small" style="width:22px;text-align:right">${x.n}</span></div>`).join("")}</div></div>`;
};
BIND.dashboard = () => {
  document.querySelectorAll("[data-go]").forEach((el) => el.onclick = () => {
    const g = el.dataset.go;
    if (g === "ready") { S.only = "Ready to make"; go("customers"); }
    else if (g === "attention") { S.only = "With problems"; go("customers"); }
    else go(g);
  });
  document.querySelectorAll("[data-cno]").forEach((el) => el.onclick = () => {
    S.only = "All"; S.q = ""; S.sel = new Set([el.dataset.cno]); S.focus = el.dataset.cno; go("customers");
  });
};

/* Customers */
PAGE.customers = async () => {
  S.tab = S.tab || "main";
  S.pageNum = S.pageNum || 1;
  const c = await api.customers(S.sid, tickedIds(), S.only, S.q, S.tab === "tab" ? "warranty" : "main", S.pageNum);
  if ((S.tab === "tab" || S.tab === "wcexcel") && c.tab !== "warranty" && !c.tab_name) { S.tab = "main"; return PAGE.customers(); }   // this state has no second tab
  const tabBar = c.tab_name ? `<div class="row" style="margin:-4px 0 14px;gap:0"><button data-tab="main" class="${S.tab === "main" ? "primary" : ""}" style="border-radius:8px 0 0 8px">Main sheet (${c.counts.main})</button><button data-tab="tab" class="${S.tab === "tab" ? "primary" : ""}" style="border-radius:0">${esc(c.tab_name)} tab (${c.counts.warranty})</button><button data-tab="wcexcel" class="${S.tab === "wcexcel" ? "primary" : ""}" style="border-radius:0 8px 8px 0">Warranty Card (from Excel)</button><span class="muted small" style="margin-left:12px">${S.tab === "wcexcel" ? "On-demand Excel file (saved into Output\\Warranty Card)" : S.tab === "tab" ? "Customers who need only the " + esc(c.tab_name) : "Customers of the main sheet"}</span></div>` : "";
  if (S.tab === "wcexcel") {
    S.wc = S.wc || {};
    const w = (S.wc[S.sid] = S.wc[S.sid] || { info: null, mapping: {}, pageData: null, page: 1, q: "", sel: new Set(), showMap: true });
    const info = w.info, pd = w.pageData;
    const res = S.results[S.sid + "#wc"] || { lines: [], pct: 0 };
    return head(`Customers - ${c.label}`, "", `<button data-a="wcchoose">${ICON.sheet}Choose Excel file (.xlsx / .xlsm)</button><button class="primary" id="wcstart" data-a="wcstart" ${S.job || !info || !w.sel.size ? "disabled" : ""}>${ICON.play}Create Warranty Cards (${w.sel.size})</button>`)
      + tabBar
      + (!info ? `<div class="card"><h2>Warranty Card (from Excel)</h2><p class="muted">Pick any <b>.xlsx</b> or <b>.xlsm</b> file to create only Warranty Cards. The file is opened read-only, never modified, and never loaded on startup. Saved into <b>${esc(c.label)} output\\Warranty Card</b>.</p><button class="primary" data-a="wcchoose">${ICON.sheet}Choose Excel file (.xlsx / .xlsm)</button></div>`
        : `<div class="card"><div class="row"><b>File:</b> <span class="mono">${esc(info.name)}</span>
            <label style="margin-left:12px">Sheet <select id="wcsheet">${info.sheets.map((s) => `<option ${s === info.sheet ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></label>
            <label style="margin-left:8px">Header row <input type="number" id="wchdr" min="1" value="${esc(info.header_row)}" style="width:70px"></label>
            <button data-a="wcapply">Load</button><span class="spacer"></span><button class="link" data-a="wctogglemap">${w.showMap ? "Hide mapping" : "Show mapping"}</button></div></div>`
        + (w.showMap ? `<div class="card"><h2>Column mapping (auto-matched)</h2><div class="grid2">${info.fields.map((f) => `<label class="field">${esc(f.label)}<select data-wcmap="${esc(f.id)}"><option value="">(skip)</option>${info.headers.map((h) => `<option value="${esc(h)}" ${w.mapping[f.id] === h ? "selected" : ""}>${esc(h)}</option>`).join("")}</select></label>`).join("")}</div><div class="row" style="margin-top:10px"><button class="primary" data-a="wcapply">Apply mapping & load rows</button></div></div>` : "")
        + `<div class="cust"><div><div class="card"><div class="row" style="margin-bottom:12px"><input type="search" id="wcq" placeholder="Search name or consumer no" value="${esc(w.q)}" style="width:260px">
            <button data-a="wcprev" ${!pd || pd.page <= 1 ? "disabled" : ""}>&lt; Prev</button>
            <span class="small">Page ${pd ? pd.page : 1} of ${pd ? pd.pages : 1}</span>
            <button data-a="wcnext" ${!pd || pd.page >= pd.pages ? "disabled" : ""}>Next &gt;</button>
            <span class="spacer"></span><span class="muted small">${pd ? `${pd.total} matching · ${w.sel.size} selected` : ""}</span></div>
          <div class="table-wrap"><table><thead><tr><th style="width:32px"><input type="checkbox" id="wcselall" ${pd && pd.rows.length && pd.rows.every((r) => w.sel.has(r.cno)) ? "checked" : ""}></th><th>Consumer no</th><th>Customer name</th><th>Panel</th><th>Comm. Date</th></tr></thead><tbody>
          ${pd && pd.rows.length ? pd.rows.map((r) => `<tr data-wccno="${esc(r.cno)}" class="${w.sel.has(r.cno) ? "sel" : ""}"><td><input type="checkbox" data-wcsel="${esc(r.cno)}" ${w.sel.has(r.cno) ? "checked" : ""}></td><td class="mono">${esc(r.cno)}</td><td><b>${esc(r.name)}</b></td><td>${esc(r.panel)}</td><td>${r.comm ? esc(r.comm) : '<span class="t-err">(blank - skipped)</span>'}</td></tr>`).join("") : `<tr><td colspan="5" class="muted">No rows loaded.</td></tr>`}</tbody></table></div></div></div>
          <div><div class="card"><h2>Results</h2><p class="muted small">Creates only Warranty Cards in <b>output\\Warranty Card</b>. Blank commissioning date skips only that customer.</p><div class="progress"><div id="prog" style="width:${res.pct}%"></div></div><div class="results" id="results">${esc(res.lines.join("\n")) || '<span class="muted">Results of the last run show here.</span>'}</div></div></div></div>`);
  }
  S.rows = c.rows;
  let docs = S.docs[S.sid] || { docs: [], fixed: [] };
  if (S.tab === "tab") {                 // second tab: only its own document, switched on from the start
    docs = { docs: docs.docs.filter((d) => d.id === c.tab_doc), fixed: [] };
    const tk = (S.ticks[S.sid + "#tab"] = S.ticks[S.sid + "#tab"] || {});
    docs.docs.forEach((d) => { if (!(d.id in tk)) tk[d.id] = !d.error; });
  }
  const t = S.tab === "tab" ? S.ticks[S.sid + "#tab"] : (S.ticks[S.sid] || {});
  const focus = c.rows.find((r) => r.cno === S.focus);
  const allSel = c.rows.length && c.rows.every((r) => S.sel.has(r.cno));
  const note = [c.note, c.eb_unread.length ? `EB PDFs not read: ${c.eb_unread.length}` : ""].filter(Boolean).join(" · ");
  const svc = c.service || { on: false };
  return head(`Customers - ${c.label}`, "", `${svc.on && S.tab !== "tab" ? `<button data-a="getsvc" title="Opens the service details tool with every customer that has no service details PDF">${ICON.doc}Get service details (${svc.missing} missing)</button>` : ""}<button data-a="sheet">${ICON.sheet}Open sheet</button><button data-a="import">${ICON.import}Import</button><button class="primary" id="startbtn" data-a="start" ${S.job ? "disabled" : ""}>${ICON.play}Start: create documents</button>`)
    + tabBar
    + `<div class="cust"><div>`
    + `<div class="card"><div class="row" style="margin-bottom:12px"><input type="search" id="q" placeholder="Search name or consumer no" value="${esc(S.q)}" style="width:240px">
        <select id="only">${["All", "Ready to make", "Not done yet", "Done", "OK only", "With problems", "No documents yet"].map((o) => `<option ${o === S.only ? "selected" : ""}>${o}</option>`).join("")}</select>
        <button data-a="refresh">Refresh</button>
        ${c.pages > 1 ? `<button data-a="cprev" ${c.page <= 1 ? "disabled" : ""}>&lt; Prev</button><span class="small">Page ${c.page} of ${c.pages}</span><button data-a="cnext" ${c.page >= c.pages ? "disabled" : ""}>Next &gt;</button>` : ""}
        <span class="spacer"></span>${note ? `<span class="small t-err" data-a="ebnote" style="cursor:pointer">${esc(note)}</span>` : ""}<span class="muted small">${c.matching} of ${c.total} customers · ${S.sel.size} selected</span></div>
      <div class="table-wrap"><table><thead><tr><th style="width:32px"><input type="checkbox" id="selall" ${allSel ? "checked" : ""}></th><th>Consumer no</th><th>Customer</th><th>kW</th><th>Circle</th><th>Section</th><th>Status</th><th>Documents made</th></tr></thead><tbody>
      ${c.rows.map((r) => `<tr data-cno="${esc(r.cno)}" class="${S.sel.has(r.cno) ? "sel" : ""}"><td><input type="checkbox" data-sel="${esc(r.cno)}" ${S.sel.has(r.cno) ? "checked" : ""}></td><td class="mono">${esc(r.cno)}</td><td><b>${esc(r.name)}</b></td><td>${esc(r.kw)}</td><td>${esc(r.circle)}</td><td>${esc(r.section)}</td><td>${r.done ? badge("ok", "Done") : badge(levelOf(r.kind), r.kind === "ok" ? "OK" : r.kind === "part" ? "OK except" : "Stopped")}</td><td class="cut small muted" title="${esc(r.docs)}">${esc(r.docs)}</td></tr>`).join("")}
      ${c.rows.length ? "" : `<tr><td colspan="8" class="muted">No customers here.</td></tr>`}</tbody></table></div></div>`
    + `<div class="card"><div class="between"><h2 style="margin:0">Selected customer</h2>${focus ? `<button class="link" data-a="details">Details and EB values</button>` : ""}</div>
       <div class="status-box ${focus ? (focus.kind === "ok" ? "t-ok" : focus.kind === "part" ? "t-warn" : "t-err") : "muted"}" style="margin-top:8px">${focus ? `<b>${esc(focus.name)} (${esc(focus.cno)})</b>\n${esc(focus.full)}` : "Click a customer to see the full status here. Double-click for details and EB values."}</div></div>`
    + `</div><div>`
    + `<div class="card"><div class="between" style="margin-bottom:8px"><h2 style="margin:0">Documents to create</h2><button class="link" data-a="tickall">Tick / untick all</button></div>
       ${S.tab === "tab" && !docs.docs.length ? `<p class="muted small">The ${esc(c.tab_name)} is not set up for ${esc(c.label)} yet. Add it to this state's catalog and it appears here.</p>` : ""}
       ${docs.docs.map((d) => `<label class="switch ${d.error ? "disabled" : ""}"><input type="checkbox" data-doc="${esc(d.id)}" ${t[d.id] ? "checked" : ""} ${d.error ? "disabled" : ""}><span class="knob"></span><span>${esc(d.name)}</span></label>
         ${d.error ? `<div class="doc-note t-err">${esc(d.error)}</div>` : d.warning ? `<div class="doc-note t-warn">${esc(d.warning)}</div>` : ""}
         ${d.notes.length && !d.error ? `<div class="doc-note t-warn">${d.notes.length} file(s): validity expired or not readable</div>` : ""}
         ${d.ignored.length ? `<div class="doc-note t-warn">${d.ignored.length} file(s) not used: name not readable</div>` : ""}`).join("")}
       ${docs.fixed.map((f) => `<label class="switch disabled"><input type="checkbox" checked disabled><span class="knob"></span><span>${esc(f)} (always added)</span></label>`).join("")}</div>`
    + `<div class="card"><h2>Options</h2><label class="switch"><input type="checkbox" id="newcopy" ${S.newCopy ? "checked" : ""}><span class="knob"></span><span>If already made, make a new copy (v2, v3...; earlier copies are kept)</span></label>
       ${svc.on ? `<label class="switch" style="margin-top:8px"><input type="checkbox" id="reqeb" ${svc.require_eb_pdf ? "checked" : ""}><span class="knob"></span><span>Require Service PDF (auto-fetch on Start & block if missing)</span></label>` : ""}
       <button style="width:100%;justify-content:center;margin-top:10px" data-a="selok">Select all not done</button></div>`
    + (() => { const res = S.results[S.sid] || { lines: [], pct: 0 };       // this state's last run only
        return `<div class="card"><h2>Results</h2><div class="progress"><div id="prog" style="width:${res.pct}%"></div></div><div class="results" id="results">${esc(res.lines.join("\n")) || '<span class="muted">Results of the last run show here.</span>'}</div></div>`; })()
    + `</div></div>`;
};
BIND.customers = () => {
  document.querySelectorAll("[data-tab]").forEach((b) => b.onclick = () => { S.tab = b.dataset.tab; S.pageNum = 1; S.sel.clear(); S.focus = null; render(); });
  document.querySelectorAll("[data-a]").forEach((b) => b.onclick = () => ACTION[b.dataset.a]());
  if (S.tab === "wcexcel") {
    const w = S.wc[S.sid];
    const wq = $("#wcq"); let wtmr;
    if (wq) wq.oninput = () => { clearTimeout(wtmr); wtmr = setTimeout(async () => { w.q = wq.value; w.page = 1; await wcReloadPage(); }, 250); };
    const ws = $("#wcsheet");
    if (ws) ws.onchange = async () => {
      const r = await api.wc_inspect_file(S.sid, w.info.path, ws.value, null);
      if (r.ok) { w.info = r.info; w.mapping = { ...r.info.mapping }; w.page = 1; w.sel.clear(); await wcReloadPage(); }
    };
    document.querySelectorAll("[data-wcmap]").forEach((sel) => sel.onchange = () => { w.mapping[sel.dataset.wcmap] = sel.value; });
    const wsa = $("#wcselall");
    if (wsa && w.pageData) wsa.onchange = (e) => { w.pageData.rows.forEach((r) => e.target.checked ? w.sel.add(r.cno) : w.sel.delete(r.cno)); render(); };
    document.querySelectorAll("[data-wcsel]").forEach((cb) => cb.onclick = (e) => {
      e.stopPropagation(); cb.checked ? w.sel.add(cb.dataset.wcsel) : w.sel.delete(cb.dataset.wcsel); render();
    });
    return;
  }
  const q = $("#q"); let tmr;
  q.oninput = () => { clearTimeout(tmr); tmr = setTimeout(() => { S.q = q.value; S.pageNum = 1; render(); }, 250); };
  $("#only").onchange = (e) => { S.only = e.target.value; S.pageNum = 1; render(); };
  $("#selall").onchange = (e) => { S.rows.forEach((r) => e.target.checked ? S.sel.add(r.cno) : S.sel.delete(r.cno)); render(); };
  document.querySelectorAll("[data-sel]").forEach((cb) => cb.onclick = (e) => {
    e.stopPropagation(); cb.checked ? S.sel.add(cb.dataset.sel) : S.sel.delete(cb.dataset.sel); render();
  });
  document.querySelectorAll("tbody tr[data-cno]").forEach((tr) => {
    tr.onclick = (e) => { if (e.target.tagName === "INPUT") return; const c = tr.dataset.cno;
      if (e.ctrlKey) { S.sel.has(c) ? S.sel.delete(c) : S.sel.add(c); } else { S.sel = new Set([c]); }
      S.focus = c; render(); };
    tr.ondblclick = () => { S.focus = tr.dataset.cno; showDetails(tr.dataset.cno); };
  });
  document.querySelectorAll("[data-doc]").forEach((cb) => cb.onchange = () => { ticks()[cb.dataset.doc] = cb.checked; render(); });
  $("#newcopy").onchange = (e) => (S.newCopy = e.target.checked);
  const reqeb = $("#reqeb");
  if (reqeb) reqeb.onchange = async () => { await api.set_require_eb_pdf(S.sid, reqeb.checked); render(); toast(reqeb.checked ? "Service PDF required." : "Service PDF optional."); };
};
const ACTION = {
  sheet: async () => { const r = await api.open_key(S.sid, "sheet_file"); if (!r.ok) toast(r.error); },
  import: () => go("import"),
  refresh: async () => { await api.reload_data(S.sid); render(); toast("Read again."); },
  cprev: () => { if ((S.pageNum || 1) > 1) { S.pageNum--; render(); } },
  cnext: () => { S.pageNum = (S.pageNum || 1) + 1; render(); },
  details: () => S.focus && showDetails(S.focus),
  ebnote: async () => { const c = await api.customers(S.sid, tickedIds(), "All", "");
    modal("EB PDFs not read", `<p class="status-box">${esc(c.eb_unread.join("\n") || c.note || "All EB PDFs were read.")}</p>`); },
  tickall: () => { const t = ticks(); const usable = S.docs[S.sid].docs.filter((d) => !d.error && (S.tab !== "tab" || d.id in t));
    const make = !usable.every((d) => t[d.id]); usable.forEach((d) => (t[d.id] = make)); render(); },
  selok: () => { S.rows.filter((r) => r.kind !== "bad" && !r.done).forEach((r) => S.sel.add(r.cno)); render(); },
  start: startRun,
  getsvc: async () => {
    const miss = await api.service_missing(S.sid, null);
    if (!miss.length) return toast("Every customer has a service details PDF.");
    if ((await fetchWait(miss)) === "stop") return;
    await api.reload_data(S.sid); render();
  },
  wcchoose: async () => {
    const r = await api.wc_choose_file(S.sid);
    if (!r.ok) { if (r.error) toast(r.error); return; }
    const w = (S.wc[S.sid] = S.wc[S.sid] || { sel: new Set(), showMap: true });
    w.info = r.info; w.mapping = { ...r.info.mapping }; w.page = 1; w.q = ""; w.sel = new Set(); w.showMap = true;
    await wcReloadPage();
  },
  wcapply: async () => {
    const w = S.wc[S.sid]; if (!w || !w.info) return;
    const hdrEl = $("#wchdr");
    const hdr = hdrEl ? parseInt(hdrEl.value, 10) : w.info.header_row;
    if (hdr && hdr !== w.info.header_row) {
      const r = await api.wc_inspect_file(S.sid, w.info.path, w.info.sheet, hdr);
      if (!r.ok) return toast(r.error);
      w.info = r.info; w.mapping = { ...r.info.mapping };
    }
    w.page = 1; w.sel.clear(); await wcReloadPage();
  },
  wctogglemap: () => { const w = S.wc[S.sid]; if (w) { w.showMap = !w.showMap; render(); } },
  wcprev: async () => { const w = S.wc[S.sid]; if (w && w.page > 1) { w.page--; await wcReloadPage(); } },
  wcnext: async () => { const w = S.wc[S.sid]; if (w && w.pageData && w.page < w.pageData.pages) { w.page++; await wcReloadPage(); } },
  wcstart: async () => {
    const w = S.wc[S.sid]; if (!w || !w.info || !w.sel.size) return;
    const cnos = [...w.sel];
    if (!(await ask("Create Warranty Cards", `Create Warranty Card PDFs for ${cnos.length} customer(s) into output\\Warranty Card?`))) return;
    const r = await api.wc_generate(S.sid, w.info.path, w.info.sheet, w.info.header_row, w.mapping, w.info.headers, cnos);
    if (!r.ok) return toast(r.error);
    const runKey = S.sid + "#wc";
    S.job = r.job; S.jobSid = S.sid; S.results[runKey] = { lines: [], pct: 0 }; render();
    const tick = async () => {
      const j = await api.job(S.job);
      S.results[runKey] = { lines: j.lines, pct: j.n ? Math.round((j.i * 100) / j.n) : 0 };
      const res = $("#results"), prog = $("#prog");
      if (S.sid === S.jobSid && S.page === "customers" && S.tab === "wcexcel") {
        if (res) { res.textContent = S.results[runKey].lines.join("\n"); res.scrollTop = res.scrollHeight; }
        if (prog) prog.style.width = S.results[runKey].pct + "%";
      }
      if (j.done) { S.job = null; S.jobSid = null; if (j.error) modal("Stopped", `<p class="status-box">${esc(j.error)}</p>`); else toast("Done."); render(); }
      else setTimeout(tick, 500);
    };
    tick();
  },
};
async function wcReloadPage() {
  const w = S.wc[S.sid]; if (!w || !w.info) return;
  const r = await api.wc_load_page(w.info.path, w.info.sheet, w.info.header_row, w.mapping, w.page, w.q);
  if (!r.ok) return toast(r.error);
  w.pageData = r.data; render();
}

/* Service details tool (separate program, started hidden): it gets exactly these consumer numbers and starts by
   itself. The TNPDCL login (user id, password, captcha) is asked here in KathirVault and passed to the tool once.
   The tool saves the PDFs into the EB folder and closes itself. Returns "go" (carry on) or "stop". */
async function fetchWait(cnos) {
  const r = await api.fetch_service_details(S.sid, cnos);
  if (!r.ok) return fetchFailed(cnos.map((c) => ({ cno: c, reason: r.error })), cnos);
  let timer = null, shownImg = "", shownAsk = "", user = "", final = null;
  const p = modal("Getting service details", `<div id="fwbody"></div><p class="status-box" id="fwtext">Starting the service details tool for ${cnos.length} customer(s)...</p>
    <div class="small muted" style="margin-top:6px">Service tool activity (also kept in Records and logs):</div>
    <pre id="fwlog" class="small mono" style="max-height:140px;overflow:auto;white-space:pre-wrap;margin:4px 0 0"></pre>`,
    [["Stop", "stop"], ["", "_done"]]);
  const doneBtn = document.querySelector('#modal-root .actions button[data-i="1"]');
  if (doneBtn) doneBtn.style.display = "none";
  const body = () => $("#fwbody");
  const showLogin = (login) => {
    shownImg = login.img; shownAsk = "";
    body().innerHTML = `<div class="card" style="margin:0 0 10px">
        <p class="small"><b>TNPDCL login</b> - type the user id, password and the letters in the picture.</p>
        ${login.msg ? `<p class="small" style="color:var(--bad,#c33)">${esc(login.msg)}</p>` : ""}
        <div class="row" style="align-items:center;gap:10px;margin:6px 0"><img id="fwcap" src="${login.img}" alt="captcha" style="height:48px;border:1px solid #ccc;border-radius:4px;background:#fff">
          <button id="fwnew" type="button">New captcha</button></div>
        <div style="display:grid;gap:6px;max-width:320px">
          <input id="fwuser" placeholder="User Id" autocomplete="off" value="${esc(user)}">
          <input id="fwpass" type="password" placeholder="Password" autocomplete="off">
          <input id="fwcaptcha" placeholder="Captcha" autocomplete="off">
          <button id="fwgo" class="primary" type="button">Login</button>
          <div id="fwmsg" class="small muted"></div></div></div>`;
    const go = async () => {
      user = $("#fwuser").value.trim();
      const pw = $("#fwpass").value, cap = $("#fwcaptcha").value.trim();
      if (!user || !pw || !cap) { $("#fwmsg").textContent = "Fill all three."; return; }
      $("#fwgo").disabled = true; $("#fwmsg").textContent = "Logging in...";
      const res = await api.service_login(S.sid, user, pw, cap);
      if (!res.ok) { $("#fwgo").disabled = false; $("#fwmsg").textContent = res.error || "The tool did not take the login."; }
    };
    $("#fwgo").onclick = go;
    ["fwuser", "fwpass", "fwcaptcha"].forEach((id) => { $("#" + id).onkeydown = (e) => { if (e.key === "Enter") go(); }; });
    $("#fwnew").onclick = () => api.service_new_captcha(S.sid);
    (user ? $("#fwpass") : $("#fwuser")).focus();
  };
  const showAsk = (text) => {
    shownAsk = text; shownImg = "";
    body().innerHTML = `<div class="card" style="margin:0 0 10px"><p class="status-box">${esc(text)}</p>
      <button id="fwcont" class="primary" type="button">Continue</button></div>`;
    $("#fwcont").onclick = () => { api.service_continue(S.sid); body().innerHTML = ""; shownAsk = ""; };
  };
  const poll = async () => {
    try {
      const s = await api.fetch_status(S.sid);
      if (!body()) return;                                  // window closed (Stop)
      if (s.login) { if (s.login.img !== shownImg) showLogin(s.login); }
      else if (s.ask) { if (s.ask !== shownAsk) showAsk(s.ask); }
      else if (shownImg || shownAsk) { body().innerHTML = ""; shownImg = shownAsk = ""; }
      $("#fwtext").textContent = `Service details saved: ${s.arrived} of ${s.total}`
        + `\nWaiting ${Math.floor(s.waited / 60)} min ${s.waited % 60} s.` + (s.login ? " Log in above." : " The tool is working; this window carries on by itself.");
      const lg = $("#fwlog");
      if (lg && s.lines) { lg.textContent = s.lines.join("\n"); lg.scrollTop = lg.scrollHeight; }
      if (s.done) { final = s; if (doneBtn) doneBtn.click(); return; }
    } catch (_) {}
    timer = setTimeout(poll, 2500);
  };
  timer = setTimeout(poll, 1500);
  const res = await p;
  clearTimeout(timer);
  if (res === "stop") { await api.service_stop(S.sid); return "stop"; }
  if (!final || !final.missing.length) { toast(`Service details saved for ${final ? final.total : cnos.length} customer(s).`); return "go"; }
  return fetchFailed(final.failed, final.missing);
}

/* Backup when some service details did not come: try again (those only), the tool's own page, or go on without. */
async function fetchFailed(failed, missing) {
  const rows = failed.map((f) => `<tr><td class="mono">${esc(f.cno)}</td><td>${esc(f.reason)}</td></tr>`).join("");
  const choice = await modal("Service details not saved", `<p class="muted small">These customers have no service details PDF yet. Without it their documents are not made.</p>
    <div class="table-wrap" style="max-height:300px"><table><thead><tr><th>Consumer no</th><th>Why</th></tr></thead><tbody>${rows}</tbody></table></div>`,
    [["Stop", "stop"], ["Open tool page", "page"], ["Continue without them", "go"], ["Try again", "retry", true]]);
  if (choice === "retry") return fetchWait(missing);
  if (choice === "page") {
    const r = await api.open_service_tool_page(S.sid, missing);
    if (!r.ok) { await modal("Service details tool", `<p class="status-box">${esc(r.error)}</p>`); return "go"; }
    const c = await modal("Service details tool page", `<p class="status-box">The service details tool's page is open with these consumer numbers and the EB folder.\nPress Start processing there and log in. Press Continue here when it has finished.</p>`,
      [["Stop", "stop"], ["Continue", "go", true]]);
    return c === "stop" ? "stop" : "go";
  }
  return choice === "stop" ? "stop" : "go";
}
async function startRun() {
  const cnos = S.rows ? S.rows.filter((r) => S.sel.has(r.cno)).map((r) => r.cno) : [];
  const docs = tickedIds();
  if (!cnos.length) return toast("Select one or more customers in the table first.");
  if (!docs.length) return toast("Tick at least one document.");
  const names = S.docs[S.sid].docs.filter((d) => docs.includes(d.id)).map((d) => d.name).join(", ");
  const doneSel = cnos.filter((c) => (S.rows.find((r) => r.cno === c) || {}).done);
  if (!S.newCopy && doneSel.length === cnos.length) return toast("All selected customers are already Done: nothing new would be made. Switch on the new-copy option only if you really want v2, v3 ...");
  const hasDocs = cnos.filter((c) => ((S.rows.find((r) => r.cno === c) || {}).docs || "").length);
  if (S.newCopy && hasDocs.length && !(await ask("New copies?", `${hasDocs.length} of the selected customers already have documents.\nA new copy makes v2, v3 ... of EVERY ticked document that can be made for them. A document with a problem is skipped and its old copy stays.\n\nMake the new copies?`))) return;
  if (!(await ask("Start", `Create ${names}\nfor ${cnos.length} customer(s)?${S.newCopy ? "\nExisting documents get a new copy (v2...)." : ""}`))) return;
  const missSvc = await api.service_missing(S.sid, cnos, docs);     // Tamil Nadu: only when selected docs need EB PDF
  if (missSvc.length) {
    if ((await fetchWait(missSvc)) === "stop") return;
    await api.reload_data(S.sid);
  }
  const r = await api.start(S.sid, cnos, docs, !!S.newCopy);
  if (!r.ok) return toast(r.error);
  S.newCopy = false;           // a new copy is made once, on purpose; never left on for the next Start
  const runSid = S.sid;                    // the run belongs to this state; its lines never show under the other state
  S.job = r.job; S.jobSid = runSid; S.results[runSid] = { lines: [], pct: 0 }; render();
  const tick = async () => {
    const j = await api.job(S.job);
    S.results[runSid] = { lines: j.lines, pct: j.n ? Math.round((j.i * 100) / j.n) : 0 };
    const res = $("#results"), prog = $("#prog");
    if (S.sid === runSid && S.page === "customers") {
      if (res) { res.textContent = S.results[runSid].lines.join("\n"); res.scrollTop = res.scrollHeight; }
      if (prog) prog.style.width = S.results[runSid].pct + "%";
    }
    if (j.ask && !S.askShown) {                          // the run waits for staff: invoice serials differ from the sheet
      S.askShown = true;
      const a = j.ask, list = (x) => (x && x.length ? x.join(", ") : "(none)");
      ask("Invoice serial confirmation", `Customer: ${a.name} (${a.cno})\n\nSerials in the sheet:\n${list(a.sheet)}\n\nSheet serials found on the invoice:\n${list(a.found)}\n\nSheet serials NOT on the invoice:\n${list(a.missing)}\n\nThe invoice serials differ from the sheet. Make the signed invoice anyway?`)
        .then(async (yes) => { await api.answer_ask(S.job, !!yes); S.askShown = false; });
    }
    if (j.done) { S.job = null; S.jobSid = null; if (j.error) modal("Stopped", `<p class="status-box">${esc(j.error)}</p>`); else toast("Done."); render(); }
    else setTimeout(tick, 500);
  };
  tick();
}
async function showDetails(cno) {
  const d = await api.details(S.sid, cno);
  const fld = [["customer_name", "Customer name"], ["address", "Address"], ["circle", "Circle"], ["section", "Section"], ["tariff_category", "Tariff"], ["supply_voltage", "Supply voltage"], ["phase", "Phase"], ["connected_load_w", "Connected load (W)"]].filter(([k]) => k in d.eb);
  const pdfNote = (k) => {                    // Tamil Nadu: what the PDF says, when the box holds something else
    const p = (d.eb_pdf || {})[k];
    return d.master && p !== undefined && String(p) !== String(d.eb[k] || "") ? `<span class="small muted">PDF: ${esc(p || "(blank)")}</span>` : "";
  };
  const confirmed = d.master && d.eb_status === "confirmed";
  const body = `<p class="muted">Customer name (CRM): <b>${esc(d.name)}</b> · Name on EB PDF: <b>${esc(d.eb_name || "-")}</b> · File: ${esc(d.eb_file || "-")} · Status: ${esc(d.eb_status || "-")}</p>
    <div class="card" style="margin:12px 0"><h2>EB details (from the EB PDF; correct if needed, then Confirm)</h2>
      ${d.master ? `<p class="small muted">${confirmed ? "Confirmed by staff: these values are kept and the service details PDF no longer replaces them." : "The service details PDF is the master: correct a wrong value here and press Confirm, so it is kept (a change in the sheet is replaced again)."}</p>` : ""}
      <div class="grid2">${fld.map(([k, l]) => k === "address"
        ? `<label class="field" style="grid-column:1/-1">${l}<textarea data-eb="${k}" rows="2">${esc(d.eb[k])}</textarea>${pdfNote(k)}</label>`
        : `<label class="field">${l}<input type="text" data-eb="${k}" value="${esc(d.eb[k])}">${pdfNote(k)}</label>`).join("")}</div><p class="small t-err" id="eberr"></p></div>
    <p class="status-box"><b>Status:</b> ${esc(d.status)}</p>
    <div class="table-wrap" style="max-height:260px"><table><tbody>${d.fields.map(([k, v]) => `<tr><td class="muted" style="width:40%">${esc(k)}</td><td>${esc(v)}</td></tr>`).join("")}</tbody></table></div>
    <h2 style="margin-top:14px">Documents made</h2>${d.made.length ? d.made.map((m) => `<div class="small">${esc(m.doc)} v${esc(m.version)} · ${esc(m.when)}</div>`).join("") : '<p class="muted small">None yet.</p>'}`;
  const undo = confirmed ? [["Undo confirm (use the PDF again)", () => {
    api.unconfirm_eb(S.sid, cno).then((r) => { if (r.ok) { $("#modal-root").innerHTML = ""; toast("Confirm undone: the service details PDF is used again."); render(); } else $("#eberr").textContent = r.error; });
    return true; }]] : [];
  await modal(`${d.name} - ${cno}`, body, [["Open EB PDF", () => { api.open_eb_pdf(S.sid, cno).then((r) => !r.ok && toast(r.error)); return true; }],
    ...undo, ["Close", null], ["Confirm EB values", () => {
      const vals = {}; document.querySelectorAll("[data-eb]").forEach((i) => (vals[i.dataset.eb] = i.value));
      api.confirm_eb(S.sid, cno, vals).then((r) => { if (r.ok) { $("#modal-root").innerHTML = ""; toast("EB values confirmed."); render(); } else $("#eberr").textContent = r.error; });
      return true; }, true]]);
}

/* Import */
PAGE.import = async () => {
  const d = await api.import_info();
  return head("Import customers", "New customers and changed values go into the customer sheet only after you check them in the preview. Nothing is ever written to the CRM.")
    + `<div class="grid2"><div class="card"><div class="folder-icon">${ICON.sheet}</div><h2 style="margin-top:12px">CRM export file</h2>
      <p class="muted">An Excel or CSV export from the CRM. Columns are matched with a saved mapping; you can edit the mapping in the wizard.</p>
      <p class="muted small">Saved mappings: ${esc(d.mappings.join(", ") || "none yet (made at the first import)")}</p>
      <button class="primary" data-a="file">${ICON.import}Choose a file and import...</button></div>
      <div class="card"><div class="folder-icon">${ICON.cloud}</div><h2 style="margin-top:12px">Zoho</h2>
      <p class="muted">Reads the customers straight from Zoho (and downloads the sales invoices), then opens the same preview as a file import.</p>
      <p class="small ${d.zoho_ready ? "t-ok" : "t-warn"}">${esc(d.zoho_text)}</p>
      <button class="${d.zoho_ready ? "primary" : ""}" data-a="zoho">${ICON.cloud}Sync from Zoho now</button>
      ${d.zoho_ready ? "" : `<p class="muted small">To turn it on: copy config\\zoho_config.example.json to config\\zoho_config.json and fill it in (the file explains how).</p>`}</div></div>
      <p class="muted small">The import wizard opens in its own window. When you finish it, this window updates by itself.</p>`;
};
BIND.import = () => {
  document.querySelector('[data-a="file"]').onclick = () => { api.open_import(); toast("Opening the import wizard..."); };
  document.querySelector('[data-a="zoho"]').onclick = () => { api.sync_zoho(); toast("Reading from Zoho..."); };
};

/* Unassigned */
PAGE.unassigned = async () => {
  const d = await api.unassigned();
  return head("Unassigned customers", "Customers whose state in the export is empty or unknown. Nothing is created for them. Fix the state in the CRM and import again.")
    + `<div class="card"><div class="table-wrap"><table><thead><tr>${d.cols.map((c) => `<th>${esc(c.replace(/_/g, " "))}</th>`).join("")}</tr></thead><tbody>
      ${d.rows.map((r) => `<tr>${r.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`).join("") || `<tr><td colspan="${d.cols.length}" class="muted">None.</td></tr>`}</tbody></table></div></div>`;
};

/* Libraries */
PAGE.libraries = async () => {
  const d = await api.libraries(S.sid);
  return head(`Libraries - ${d.label}`, "Files the tool chooses by name or copies for every customer. To add, rename or replace a file, open its folder; the tool notices the change by itself.")
    + d.items.map((l, i) => {
      const k = "lib" + i, open = S.open.has(k);
      return `<div class="card"><div class="between"><div class="row"><h2 style="margin:0">${esc(l.name)}</h2>${badge(l.level, l.text)}</div>
        <div class="row"><button class="link" data-tog="${k}">${open ? "Hide files ▴" : `Show files (${l.rows.length}) ▾`}</button>${l.folder ? `<button data-path="${esc(l.folder)}">${ICON.folder}Open folder</button>` : ""}</div></div>
        ${open ? `<div class="table-wrap" style="margin-top:12px"><table><thead><tr>${l.cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${l.rows.map((r) =>
          `<tr>${r.map((v, j) => `<td class="${j === r.length - 1 && v !== "ok" && !String(v).startsWith("expires") ? "t-warn" : ""}">${esc(v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : ""}</div>`;
    }).join("");
};
BIND.libraries = () => {
  document.querySelectorAll("[data-tog]").forEach((b) => b.onclick = () => { const k = b.dataset.tog; S.open.has(k) ? S.open.delete(k) : S.open.add(k); render(); });
  document.querySelectorAll("[data-path]").forEach((b) => b.onclick = () => openPath(b.dataset.path));
};

/* Files and folders */
PAGE.files = async () => {
  const d = await api.folders(S.sid);
  const sig = d.signature;
  return head(`Files and folders - ${d.label}`, "Where the tool reads from and saves to. EB PDFs, sales invoices and geotag photos open at the default folder each time; the others are remembered.")
    + d.items.map((f) => `<div class="card folder-card"><div class="folder-icon">${ICON[FOLDER_ICON[f.key]]}</div><div>
      <div class="between"><div><h2 style="margin:0 0 2px">${esc(f.title)}</h2><div class="muted small">${esc(f.sub)}</div></div>${badge(f.level, f.status)}</div>
      <div class="row" style="margin-top:12px"><div class="path" title="${esc(f.path)}">${esc(f.path)}</div><button data-choose="${f.key}">Choose...</button><button data-open="${f.key}">${ICON.folder}Open</button></div></div></div>`).join("")
    + `<div class="card folder-card"><div class="folder-icon">${ICON.sign}</div><div>
      <div class="between"><div><h2 style="margin:0 0 2px">Signature</h2><div class="muted small">The one image put on loan customers' sales invoices. Replacing it keeps the earlier image in signature\\old.</div></div>${badge(sig.problem ? "error" : "ok", sig.problem ? "check" : "ready")}</div>
      <div class="row" style="margin-top:12px;align-items:flex-end">${sig.image ? `<img class="sig" src="${sig.image}" alt="signature">` : ""}<div><div class="muted small">${esc(sig.file || "")}</div>${sig.problem ? `<div class="small t-err">${esc(sig.problem)}</div>` : ""}
      <div class="row" style="margin-top:8px"><button class="primary" data-a="sig">${ICON.sign}Replace signature...</button><button data-path="${esc(sig.folder)}">${ICON.folder}Open folder</button></div></div></div></div></div>`;
};
BIND.files = () => {
  document.querySelectorAll("[data-choose]").forEach((b) => b.onclick = async () => { const r = await api.choose_folder(S.sid, b.dataset.choose); if (r.ok) { render(); toast("Saved."); } });
  document.querySelectorAll("[data-open]").forEach((b) => b.onclick = async () => { const r = await api.open_key(S.sid, b.dataset.open); if (!r.ok) toast(r.error); });
  document.querySelectorAll("[data-path]").forEach((b) => b.onclick = () => openPath(b.dataset.path));
  document.querySelector('[data-a="sig"]').onclick = async () => {
    const r = await api.replace_signature(); if (r.ok) { toast("Signature replaced. The earlier one is kept in signature\\old."); render(); } else if (r.error) toast(r.error);
  };
};

/* Generated documents */
PAGE.generated = async () => {
  const d = await api.generated(S.sid);
  const q = S.genQ.toLowerCase();
  const items = d.items.filter((f) => !q || f.name.toLowerCase().includes(q));
  const n = items.reduce((a, f) => a + f.files.length, 0);
  return head(`Generated documents - ${d.label}`, "The customer folders really in the output folder. Click a customer to see its PDFs; double-click to open the folder.",
    `<button data-path="${esc(d.folder)}">${ICON.folder}Open output folder</button>`)
    + `<div class="card"><div class="row" style="margin-bottom:12px"><input type="search" id="gq" placeholder="Search customer or consumer no" value="${esc(S.genQ)}" style="width:300px"><span class="spacer"></span><span class="muted small">${items.length} customer folder(s), ${n} PDF(s)</span></div>
      <div class="table-wrap" style="max-height:none"><table><thead><tr><th>Customer folder</th><th>Documents</th><th>Last changed</th><th></th></tr></thead><tbody>
      ${items.map((f, i) => { const k = "gen" + f.name, open = S.open.has(k);
        return `<tr class="tree-row" data-tog="${esc(k)}" data-dbl="${esc(f.path)}"><td><span class="caret">${open ? "▾" : "▸"}</span><b>${esc(f.name)}</b></td><td>${f.files.length} PDF(s)</td><td class="muted">${esc(f.when)}</td><td><button class="link" data-path="${esc(f.path)}">Open folder</button></td></tr>`
        + (open ? f.files.map((p) => `<tr><td style="padding-left:40px">${ICON.doc ? "" : ""}${esc(p.name)}</td><td></td><td class="muted">${esc(p.when)}</td><td><button class="link" data-path="${esc(p.path)}">Open PDF</button></td></tr>`).join("") : ""); }).join("")
      || `<tr><td colspan="4" class="muted">${d.exists ? "No customer folders yet." : "The output folder does not exist yet."}</td></tr>`}</tbody></table></div></div>`;
};
BIND.generated = () => {
  const q = $("#gq"); let tmr;
  q.oninput = () => { clearTimeout(tmr); tmr = setTimeout(() => { S.genQ = q.value; render(); }, 250); };
  document.querySelectorAll("[data-tog]").forEach((r) => {
    r.onclick = (e) => { if (e.target.tagName === "BUTTON") return; const k = r.dataset.tog; S.open.has(k) ? S.open.delete(k) : S.open.add(k); render(); };
    r.ondblclick = () => openPath(r.dataset.dbl);
  });
  document.querySelectorAll("[data-path]").forEach((b) => b.onclick = (e) => { e.stopPropagation(); openPath(b.dataset.path); });
};

/* Records and logs */
PAGE.records = async () => {
  const d = await api.records(S.sid);
  return head(`Records and logs - ${d.label}`, "What the tool made and what it skipped.",
    `<button data-path="${esc(d.log)}">Open log</button><button data-path="${esc(d.data_dir)}">${ICON.folder}Tool's files folder</button>`)
    + `<div class="card"><h2>Documents made: ${d.total} for ${d.items.length} customers</h2><div class="table-wrap" style="max-height:none"><table><thead><tr><th>Consumer no</th><th>Customer</th><th>Documents</th><th>Last made</th></tr></thead><tbody>
      ${d.items.map((c) => { const k = "rec" + c.cno, open = S.open.has(k);
        return `<tr class="tree-row" data-tog="${esc(k)}"><td class="mono"><span class="caret">${open ? "▾" : "▸"}</span>${esc(c.cno)}</td><td><b>${esc(c.name)}</b></td><td>${c.count} document(s)</td><td class="muted">${esc(c.last)}</td></tr>`
        + (open ? c.docs.map((x) => `<tr><td></td><td class="muted small">by ${esc(x.by)}</td><td>${esc(x.doc)} v${esc(x.version)} ${x.pdf ? `<button class="link" data-path="${esc(x.pdf)}">Open PDF</button>` : ""}</td><td class="muted">${esc(x.when)}</td></tr>`).join("") : ""); }).join("")
      || '<tr><td colspan="4" class="muted">Nothing made yet.</td></tr>'}</tbody></table></div></div>`
    + `<div class="card"><h2>Customers skipped (${d.skipped.length})</h2><div class="table-wrap"><table><thead><tr><th>When</th><th>Consumer no</th><th>Customer</th><th>Stage</th><th>Why</th></tr></thead><tbody>
      ${d.skipped.map((s) => `<tr><td class="muted">${esc(s.when)}</td><td class="mono">${esc(s.cno)}</td><td>${esc(s.name)}</td><td>${esc(s.stage)}</td><td>${esc(s.why)}</td></tr>`).join("") || '<tr><td colspan="5" class="muted">None.</td></tr>'}</tbody></table></div></div>`;
};
BIND.records = () => {
  document.querySelectorAll("[data-tog]").forEach((r) => r.onclick = (e) => { if (e.target.tagName === "BUTTON") return; const k = r.dataset.tog; S.open.has(k) ? S.open.delete(k) : S.open.add(k); render(); });
  document.querySelectorAll("[data-path]").forEach((b) => b.onclick = (e) => { e.stopPropagation(); openPath(b.dataset.path); });
};

/* Settings and help */
const SET_TABS = [["general", "General"], ["rules", "Rules"], ["templates", "Templates"]];
PAGE.settings = async () => {
  let body = "";
  if (S.settingsTab === "general") {
    const h = await api.help_files();
    const ss = await api.settings_sync_status();
    const n = (a) => (a || []).length;
    const ssLine = !ss.on ? "Off: this laptop uses only its own settings."
      : ss.error ? ss.error
      : ss.when ? `Last sync ${ss.when}: ${n(ss.sent)} sent, ${n(ss.received)} received, ${n(ss.removed)} removed.` : "Starting...";
    const ssCard = `<div class="card"><div class="between"><h2 style="margin:0">Shared settings folder</h2>${badge(!ss.on ? "warn" : ss.error ? "error" : "ok", !ss.on ? "off" : ss.error ? "check" : "on")}</div>
      <p class="muted small">Templates, library files (SLD, datasheet, BIS, fixed PDFs), rules, CRM and Zoho mappings and the signature are kept the same on every laptop: a change on any laptop reaches the others within a minute. The Zoho login and this laptop's folders are never shared.</p>
      ${ss.on ? `<div class="row" style="margin:10px 0"><div class="path" title="${esc(ss.folder)}">${esc(ss.folder)}</div><button data-a="ssnow">Sync now</button><button data-path="${esc(ss.folder)}">${ICON.folder}Open</button></div>` : ""}
      <p class="small ${ss.error ? "t-err" : ""}">${esc(ssLine)}</p>
      ${n(ss.conflicts) ? `<p class="small t-warn">Changed here and on another laptop at the same time, the shared version was kept for: ${esc(ss.conflicts.join(", "))}. This laptop's version is in data\\settings_conflicts.</p>` : ""}
      ${ss.kept_aside ? `<p class="small t-warn">First sync: this laptop's own differing files were kept in ${esc(ss.kept_aside)}.</p>` : ""}
      ${n(ss.changes) ? `<h2 style="margin:14px 0 6px">Recent changes (who, which laptop, what)</h2><div class="results" style="max-height:160px">${esc(ss.changes.join("\n"))}</div>` : ""}
      <p class="muted small">${esc(ss.help)}</p></div>`;
    const st = await api.service_tool_info(S.sid);
    const stCard = st.on ? `<div class="card"><div class="between"><h2 style="margin:0">Service details tool - ${esc(label())}</h2>${badge(st.exists ? "ok" : "error", st.exists ? "found" : "not found")}</div>
      <p class="muted small">The separate TNEB service details program. "Get service details" and Start open it with the customers that have no service details PDF; it saves them into ${esc(st.out)}.</p>
      <div class="row" style="margin:10px 0"><div class="path" title="${esc(st.path)}">${esc(st.path)}</div><button data-a="svctool">Choose...</button></div>
      <label class="switch" style="margin-top:8px"><input type="checkbox" id="reqeb_set" ${st.require_eb_pdf ? "checked" : ""}><span class="knob"></span><span>Require Service PDF (auto-fetch on Start & block if missing)</span></label></div>` : "";
    body = ssCard + stCard + `<div class="card"><h2>Look</h2><label class="switch"><input type="checkbox" id="dark" ${S.mode === "dark" ? "checked" : ""}><span class="knob"></span><span>Dark mode (remembered on this laptop)</span></label></div>
      <div class="card"><h2>Help</h2>${h.map((f) => `<div class="list-row"><span>${esc(f.name)}</span><button data-path="${esc(f.path)}">Open</button></div>`).join("")}</div>
      <p class="muted small">Changes to the customer sheet, folders, templates, rules or library files are picked up by themselves within a few seconds. Only an update of the tool's program needs a restart.</p>`;
  } else if (S.settingsTab === "rules") {
    const c = await api.capacity(S.sid);
    const names = { below_pct: "Capacity below (%)", above_pct: "Capacity above (%)", extra_panels: "Extra panels allowed" };
    body = `<div class="card"><h2>${esc(c.label)} capacity rule</h2>
      <p class="muted small">Panels x watts may be this much below or above the CRM's installed kW (Kerala now: 80% to 130%). Used by the capacity check and the SLD choice.</p>
      <div class="grid3" style="margin:14px 0">${c.fields.map((f) => `<label class="field">${esc(names[f.key] || f.key)}<input type="number" step="1" min="0" max="100" data-cap="${esc(f.key)}" value="${esc(f.value)}"></label>`).join("")
        || '<p class="muted">No number rules for this state.</p>'}</div>
      ${c.fields.length ? `<button class="primary" data-a="savecap">${ICON.save}Save rules</button>` : ""}<p class="small t-err" id="caperr"></p></div>`;
    const wy = await api.warranty_years(S.sid);
    body += `<div class="card"><h2>${esc(wy.label)} inverter warranty (Warranty Card)</h2>
      <p class="muted small">The manufacturer's warranty written on the Warranty Card. A make is matched inside the inverter make in the sheet (capital letters do not matter). Two makes in one plant read like "8 years for SOFAR and 12 years for TSUN".</p>
      <div style="margin:14px 0">${wy.rows.concat([{ make: "", years: "" }]).map((r) => `<div class="row" style="margin-bottom:8px"><input type="text" data-wm placeholder="Inverter make" value="${esc(r.make)}" style="width:200px"><input type="text" data-wy placeholder="e.g. 12 years" value="${esc(r.years)}" style="width:160px"></div>`).join("")}
        <div class="row"><span class="small muted" style="width:200px">All other makes</span><input type="text" id="wydef" value="${esc(wy.default)}" style="width:160px"></div></div>
      <button class="primary" data-a="savewar">${ICON.save}Save warranty years</button><p class="small t-err" id="wyerr"></p></div>`;
  } else {
    const t = await api.templates(S.sid);
    const sp = await api.inverter_specs(S.sid);
    body = (sp.has ? `<div class="card"><div class="between"><h2 style="margin:0">Inverter electrical values - ${esc(sp.doc)}</h2><button data-path="${esc(sp.path)}" ${sp.exists ? "" : "disabled"}>${ICON.sheet}Open specs sheet</button></div>
      <p class="muted small">One row per inverter make and kW range: the six voltage and current lines printed on the ${esc(sp.doc)}. A new inverter is a new row; write yes in Checked once the row matches the datasheet. A model with no checked row still gets the document, with those lines blank and a warning.</p>
      <p class="small ${!sp.exists || sp.unchecked || sp.problems.length ? "t-warn" : ""}">${sp.exists ? `${sp.rows} rows, ${sp.unchecked} not checked yet · changed ${esc(sp.when)}` : "The specs sheet file is missing."}${sp.problems.length ? " · " + esc(sp.problems.join("; ")) : ""}</p></div>` : "")
      + `<div class="card"><div class="between"><h2 style="margin:0">Word templates - ${esc(t.label)}</h2><button data-path="${esc(t.folder)}">${ICON.folder}Open templates folder</button></div>
      <p class="muted small">Replace keeps the earlier template in templates\\old. A template with a wrong field is reported here and that document is greyed out until fixed.</p>
      <div class="table-wrap" style="max-height:none"><table><thead><tr><th>Document</th><th>Template file</th><th>Changed</th><th></th></tr></thead><tbody>
      ${t.items.map((x) => `<tr><td><b>${esc(x.doc)}</b>${x.problem ? `<div class="small t-err">${esc(x.problem)}</div>` : ""}</td><td class="mono">${esc(x.file)}${x.exists ? "" : ' <span class="badge error">missing</span>'}</td><td class="muted">${esc(x.when)}</td>
        <td class="row" style="justify-content:flex-end"><button data-path="${esc(x.path)}">Open</button><button data-rep="${esc(x.rel)}">Replace...</button></td></tr>`).join("")
        || '<tr><td colspan="4" class="muted">No Word templates for this state yet.</td></tr>'}</tbody></table></div></div>`;
  }
  return head(`Settings and help - ${label()}`, "Look, rules and templates. Saved changes are used straight away.")
    + `<div class="tabs">${SET_TABS.map(([k, l]) => `<div class="tab ${S.settingsTab === k ? "on" : ""}" data-tab="${k}">${l}</div>`).join("")}</div>` + body;
};
BIND.settings = () => {
  document.querySelectorAll("[data-tab]").forEach((t) => t.onclick = () => { S.settingsTab = t.dataset.tab; render(); });
  document.querySelectorAll("[data-path]").forEach((b) => b.onclick = () => openPath(b.dataset.path));
  const dark = $("#dark");
  if (dark) dark.onchange = () => { S.mode = dark.checked ? "dark" : "light"; applyMode(); api.set_mode(S.mode); drawSidebar(); };
  const svct = document.querySelector('[data-a="svctool"]');
  if (svct) svct.onclick = async () => { const r = await api.set_service_tool(S.sid); if (r.ok) { toast("Service details tool set."); render(); } };
  const reqebSet = $("#reqeb_set");
  if (reqebSet) reqebSet.onchange = async () => { await api.set_require_eb_pdf(S.sid, reqebSet.checked); render(); toast(reqebSet.checked ? "Service PDF required." : "Service PDF optional."); };
  const ssnow = document.querySelector('[data-a="ssnow"]');
  if (ssnow) ssnow.onclick = async () => { ssnow.disabled = true; const r = await api.settings_sync_now(); toast(r.ok ? "Settings synced." : (r.error || "Not synced.")); render(); };
  const save = document.querySelector('[data-a="savecap"]');
  if (save) save.onclick = async () => {
    const before = (await api.capacity(S.sid)).values, vals = {};
    document.querySelectorAll("[data-cap]").forEach((i) => (vals[i.dataset.cap] = i.value));
    const lines = Object.keys(vals).map((k) => `${k}: ${before[k]}  ->  ${vals[k]}`).join("\n");
    if (!(await ask("Save rules?", `${label()} capacity rule\n\n${lines}\n\nThis changes the check on this laptop, and on every laptop when a shared settings folder is set.`))) return;
    const r = await api.save_capacity(S.sid, vals);
    if (r.ok) { toast("Rules saved."); render(); } else $("#caperr").textContent = r.error;
  };
  const savewar = document.querySelector('[data-a="savewar"]');
  if (savewar) savewar.onclick = async () => {
    const ms = [...document.querySelectorAll("[data-wm]")], ys = [...document.querySelectorAll("[data-wy]")];
    const rows = ms.map((m, i) => ({ make: m.value, years: ys[i].value }));
    const r = await api.save_warranty_years(S.sid, rows, $("#wydef").value);
    if (r.ok) { toast("Warranty years saved."); render(); } else $("#wyerr").textContent = r.error;
  };
  document.querySelectorAll("[data-rep]").forEach((b) => b.onclick = async () => {
    const r = await api.replace_template(S.sid, b.dataset.rep);
    if (r.ok) { r.problem ? modal("Template replaced, but", `<p class="status-box">${esc(r.problem)}</p>`) : toast("Template replaced. The earlier one is kept in templates\\old."); render(); }
    else if (r.error) toast(r.error);
  });
};

/* ---------------------------------------------------------------- automatic refresh */
async function watch() {
  try {
    if (!S.job && !modalOpen()) {
      const r = await api.poll_changes();
      if (r.error) { $("#note").textContent = r.note; modal("Settings changed", `<p class="status-box">The changed settings could not be read, so the tool keeps the previous ones until the file is fixed:\n\n${esc(r.error)}</p>`); }
      else if (r.changed) {
        $("#note").textContent = r.note;
        if (r.config) await loadDocs();
        if (S.page !== "settings" || r.config) render();
      }
    }
    if (!S.job && !modalOpen()) {
      const pc = await api.service_changes(S.sid);
      if (pc.items.length) {
        const rows = pc.items.map((e) => `<tr><td>${esc(e.name || e.cno)}<div class="small muted mono">${esc(e.cno)}</div></td><td>${esc(e.label)}</td><td>${esc(e.old)}</td><td><b>${esc(e.new)}</b></td></tr>`).join("");
        await modal("Replaced from the service details", `<p class="muted small">The service details PDF is the master for ${esc(label())}: these values in the customer sheet were replaced. The old values are kept in the log (Records and logs).</p>
          <div class="table-wrap" style="max-height:360px"><table><thead><tr><th>Customer</th><th>Field</th><th>Was</th><th>Now</th></tr></thead><tbody>${rows}</tbody></table></div>`, [["OK", true, true]]);
        await api.ack_service_changes(S.sid);
        if (S.page === "customers") render();
      }
    }
  } catch (_) {}
  setTimeout(watch, 3000);
}

/* ---------------------------------------------------------------- start */
window.addEventListener("pywebviewready", async () => {
  api = window.pywebview.api;
  const d = await api.init();
  S.states = d.states; S.sid = d.states[0].id; S.mode = d.mode;
  applyMode();
  $("#logo").src = d.logo; $("#today").textContent = d.today;
  await loadDocs();
  drawSidebar();
  render();
  setTimeout(watch, 3000);
});
