"""Optional: read customers straight from Zoho CRM instead of an export file.

Off until config/zoho_config.json exists (copy zoho_config.example.json and
fill it in). Only reads from Zoho (GET); nothing is ever written back.
The records then go through the same mapping and change review as an
export file, so the customer sheet stays the master.
"""
import json
import urllib.parse
import urllib.request
from pathlib import Path

CONFIG_NAME = "zoho_config.json"
# Which Zoho fields to read can live in config\zoho_fields.json, which the shared settings folder copies to
# every laptop. The login (below) is only ever read from this laptop's own zoho_config.json.
FIELDS_NAME = "zoho_fields.json"
LOGIN = ("accounts_url", "api_domain", "client_id", "client_secret", "refresh_token")
NEEDED = ["accounts_url", "api_domain", "client_id", "client_secret", "refresh_token", "module", "fields"]


class ZohoError(Exception):
    pass


def config_path(cfg) -> Path:
    return cfg.root / "config" / CONFIG_NAME


def load_config(cfg):
    """-> (config dict or None, status text for the UI)."""
    p = config_path(cfg)
    if not p.exists():
        return None, f"Zoho not set up ({CONFIG_NAME} missing)"
    try:
        conf = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        return None, f"Zoho: {CONFIG_NAME} is not valid JSON ({e})"
    shared = p.with_name(FIELDS_NAME)
    if shared.exists():                       # module, fields, Books ...: the same on every laptop
        try:
            extra = json.loads(shared.read_text(encoding="utf-8"))
        except ValueError as e:
            return None, f"Zoho: {FIELDS_NAME} is not valid JSON ({e})"
        conf.update({k: v for k, v in extra.items() if k not in LOGIN and not k.startswith("_")})
    empty = [k for k in NEEDED if not conf.get(k)]
    if empty:
        return None, f"Zoho: fill {', '.join(empty)} in {CONFIG_NAME}"
    return conf, f"Zoho ready ({conf['module']})"


def _http(url, data=None, headers=None, timeout=30):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        raise ZohoError(f"Zoho answered {e.code}: {e.read()[:300]!r}")
    except OSError as e:
        raise ZohoError(f"cannot reach Zoho: {e}")


def access_token(conf) -> str:
    q = urllib.parse.urlencode({"refresh_token": conf["refresh_token"], "client_id": conf["client_id"],
                                "client_secret": conf["client_secret"], "grant_type": "refresh_token"})
    res = _http(conf["accounts_url"].rstrip("/") + "/oauth/v2/token", data=q.encode())
    if "access_token" not in res:
        raise ZohoError(f"Zoho login failed: {res.get('error', res)}")
    return res["access_token"]


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dict):                  # lookup fields: {"name": ..., "id": ...}
        return str(v.get("name") or v.get("display_value") or "")
    if isinstance(v, list):
        return ", ".join(_text(x) for x in v if _text(x))
    return str(v)


def _http_bytes(url, headers, timeout=60) -> bytes:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise ZohoError(f"Zoho answered {e.code}: {e.read()[:300]!r}")
    except OSError as e:
        raise ZohoError(f"cannot reach Zoho: {e}")


def download_invoices(cfg, conf, token=None) -> list:
    """Zoho Books: saves invoice PDFs into each state's invoice folder, exactly
    where staff would put them by hand. Optional ("books" in the config).
    A file already there is never overwritten. -> text lines for the UI."""
    books = conf.get("books") or {}
    if not books.get("organization_id"):
        return []
    token = token or access_token(conf)
    auth = {"Authorization": f"Zoho-oauthtoken {token}"}
    base = books.get("api_domain", conf["api_domain"]).rstrip("/") + "/books/v3/invoices"
    org = books["organization_id"]
    supply = {sid: code.upper() for sid, code in books.get("place_of_supply", {}).items() if code}
    from .values import safe_filename
    saved, page, lines = {sid: 0 for sid in supply}, 1, []
    while True:
        q = {"organization_id": org, "page": page, "per_page": 200}
        if books.get("date_start"):
            q["date_start"] = books["date_start"]
        res = _http(base + "?" + urllib.parse.urlencode(q), headers=auth)
        for inv in res.get("invoices", []):
            if inv.get("status") in ("draft", "void"):
                continue
            sid = next((s for s, code in supply.items()
                        if (inv.get("place_of_supply") or "").upper() == code), None)
            folder = cfg.states[sid].invoice_pdf_dir if sid else None
            if not folder:
                continue
            number = str(inv.get("invoice_number") or inv["invoice_id"]).replace("/", "_")
            target = Path(folder) / (safe_filename(number) + ".pdf")
            if target.exists():
                continue
            pdf = _http_bytes(f"{base}/{inv['invoice_id']}?" + urllib.parse.urlencode(
                {"organization_id": org, "accept": "pdf"}), auth)
            Path(folder).mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".part")
            tmp.write_bytes(pdf)
            tmp.replace(target)
            saved[sid] += 1
        if not res.get("page_context", {}).get("has_more_page"):
            break
        page += 1
    for sid, n in saved.items():
        if not cfg.states[sid].invoice_pdf_dir:
            lines.append(f"{cfg.states[sid].label}: invoice folder not chosen, no invoices saved")
        else:
            lines.append(f"{cfg.states[sid].label}: {n} new invoice PDF(s) saved")
    return lines


def fetch(conf) -> tuple:
    """-> (headers, rows) like an export file: one dict per Zoho record,
    keyed by the Zoho field API names listed in the config."""
    token = access_token(conf)
    fields = list(conf["fields"])
    base = f"{conf['api_domain'].rstrip('/')}/crm/v6/{conf['module']}"
    rows, page = [], 1
    while True:
        q = {"fields": ",".join(fields), "per_page": 200, "page": page}
        if conf.get("custom_view_id"):
            q["cvid"] = conf["custom_view_id"]
        res = _http(base + "?" + urllib.parse.urlencode(q),
                    headers={"Authorization": f"Zoho-oauthtoken {token}"})
        for rec in res.get("data", []):      # (record number, values), like rows of a file
            rows.append((len(rows) + 1, {f: _text(rec.get(f)) for f in fields}))
        if not res.get("info", {}).get("more_records"):
            break
        page += 1
    return fields, rows
