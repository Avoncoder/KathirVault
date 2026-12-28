"""Numbers and lists for the Dashboard page. Read-only: worked out from the same checks
and records the customer table uses; nothing is written.
"""
import datetime as dt

from . import checks


def _made_keys(made_for_customer: dict, doc_id: str) -> list:
    return [k for k in made_for_customer if k == doc_id or k.startswith(doc_id + ":")]


def service_copy_made(state, ctx, doc) -> bool:
    """Service Details (kind eb_pdf) is copied, not recorded: made = its file is in the customer folder."""
    from .generate import customer_folder
    from .values import safe_filename
    try:
        return (customer_folder(state, ctx) / (safe_filename(doc.output_name.format_map(ctx)) + ".pdf")).exists()
    except Exception:
        return False


def still_to_make(state, row, ev, made_for_customer, d) -> bool:
    """A ticked document that applies and is not made yet."""
    if ev["docs"].get(d.id) != []:
        return False
    if d.kind == "eb_pdf" and state is not None:
        if (row or {}).get("eb_status") == "no EB PDF":
            return False                     # nothing to copy: does not hold the customer back
        return not service_copy_made(state, ev["ctx"], d)
    return not _made_keys(made_for_customer, d.id)


def ready_customers(rows: dict, evals: dict, made: dict, ticked: list, state=None) -> set:
    """Consumer numbers that will get at least one ticked document not made yet
    (OK, or OK except some documents)."""
    out = set()
    for cno in rows:
        ev = evals.get(cno)
        if not ev:
            continue
        status = checks.status_text(ev, ticked)
        if status != "OK" and not status.startswith(checks.PARTLY):
            continue
        mine = made.get(cno, {})
        if any(still_to_make(state, rows.get(cno), ev, mine, d) for d in ticked):
            out.add(cno)
    return out


def summary(rows: dict, evals: dict, made: dict, catalog: list, ticked: list, today=None, state=None) -> dict:
    """-> {ready, attention, made_week, per_day, library, alerts}

    ready      customers who will get at least one ticked document not made yet
    attention  [(consumer no, name, kind 'stopped' | 'partly', first reason)]
    made_week  customers who got documents in the last 7 days; per_day = [(date, customers)] oldest first
    library    [(document name, text, level 'ok' | 'warn' | 'error')] for SLD, datasheet,
               BIS and the fixed certificates; alerts = lines that are not ok
    """
    today = today or dt.date.today()
    ready = len(ready_customers(rows, evals, made, ticked, state))
    attention = []
    # Match the Customers page: the last customer added to the sheet appears first.
    for cno, row in reversed(list(rows.items())):
        ev = evals.get(cno)
        if not ev:
            continue
        status = checks.status_text(ev, ticked)
        name = ev["ctx"].get("customer_name") or row.get("customer_name", "")
        if status.startswith(checks.PARTLY):
            attention.append((cno, name, "partly", status[len(checks.PARTLY):].split(" | ")[0]))
        elif status != "OK":
            attention.append((cno, name, "stopped", status.split(" | ")[0]))

    # Customers who got documents (not the number of documents): one customer counts once a day,
    # and once in the week however many days documents were made for them.
    days = [today - dt.timedelta(days=i) for i in range(6, -1, -1)]
    who = {d: set() for d in days}
    for cno, docs in made.items():
        for entries in docs.values():
            for e in entries:
                try:
                    when = dt.datetime.strptime(e.get("created_at", "")[:10], "%Y-%m-%d").date()
                except ValueError:
                    continue
                if when in who:
                    who[when].add(cno)
    counts = {d: len(who[d]) for d in days}
    week_customers = set().union(*who.values())

    library = []
    for d in catalog:
        if d.kind not in ("sld", "library", "fixed"):
            continue
        if d.error:
            library.append((d.name, d.error.split(":")[0], "error"))
            continue
        lines = [(d.name, n, "warn") for n in d.notes]
        if d.warning:
            lines.append((d.name, d.warning, "warn"))
        if d.ignored:
            lines.append((d.name, f"{len(d.ignored)} file(s) not used: name not readable", "warn"))
        library += lines or [(d.name, "ready", "ok")]

    return {"ready": ready, "attention": attention, "made_week": len(week_customers),
            "per_day": [(d, counts[d]) for d in days], "library": library,
            "alerts": sum(1 for _, _, lv in library if lv != "ok")}
