"""Sync Zoho, with a pretend Zoho (no internet). Only reads; goes through the normal import."""
import json

import pytest

from kvdocs import importer, zoho
from kvdocs.mapping import Profile
from kvdocs.store import WorkingSheet

CONF = {"accounts_url": "https://accounts.example", "api_domain": "https://api.example", "client_id": "c",
        "client_secret": "s", "refresh_token": "r", "module": "Deals",
        "fields": ["Consumer_Number", "Deal_Name", "State", "Owner"]}


def fake_http(url, data=None, headers=None, timeout=30):
    assert data is not None or "token" not in url
    if "oauth" in url:
        return {"access_token": "T"}
    assert headers["Authorization"] == "Zoho-oauthtoken T"
    if "page=1" in url:
        return {"data": [{"Consumer_Number": "1000000000001", "Deal_Name": "Zoho Test", "State": "Kerala",
                          "Owner": {"name": "Staff A", "id": "9"}}], "info": {"more_records": True}}
    return {"data": [{"Consumer_Number": "1000000000002", "Deal_Name": "Zoho Two", "State": "Kerala",
                      "Owner": None}], "info": {"more_records": False}}


def test_not_set_up_until_config_exists(cfg):
    conf, text = zoho.load_config(cfg)
    assert conf is None and "zoho_config.json missing" in text
    zoho.config_path(cfg).write_text(json.dumps({**CONF, "client_secret": ""}), encoding="utf-8")
    assert "fill client_secret" in zoho.load_config(cfg)[1]


def test_records_go_through_normal_import(cfg, monkeypatch):
    monkeypatch.setattr(zoho, "_http", fake_http)
    headers, rows = zoho.fetch(CONF)
    assert len(rows) == 2 and rows[0][1]["Owner"] == "Staff A" and rows[1][1]["Owner"] == ""
    prof = Profile(name="Zoho", columns={"consumer_no": ["Consumer_Number"], "customer_name": ["Deal_Name"],
                                         "state": ["State"]}, known_headers=headers)
    plan = importer.plan_import(cfg, prof, rows, "Zoho")
    importer.apply_import(cfg, plan, {c.key for c in plan.changes})
    st = cfg.states["kerala"]
    got = WorkingSheet(st.data_dir, [f.id for f in cfg.fields], st.sheet_path()).load()
    assert got["1000000000002"]["customer_name"] == "Zoho Two"


def test_books_invoices_go_into_the_invoice_folder(cfg, tmp_path, monkeypatch):
    folder = tmp_path / "invoices"
    folder.mkdir()
    (folder / "KMNRE_26-27_0001.pdf").write_bytes(b"by hand")       # already there: kept
    cfg.states["kerala"].invoice_pdf_dir = folder
    conf = {**CONF, "books": {"organization_id": "1", "place_of_supply": {"kerala": "KL", "tamil_nadu": "TN"}}}
    invoices = [{"invoice_id": "a", "invoice_number": "KMNRE/26-27/0001", "status": "paid", "place_of_supply": "KL"},
                {"invoice_id": "b", "invoice_number": "KMNRE/26-27/0002", "status": "sent", "place_of_supply": "KL"},
                {"invoice_id": "c", "invoice_number": "KMNRE/26-27/0003", "status": "void", "place_of_supply": "KL"},
                {"invoice_id": "d", "invoice_number": "TN/0001", "status": "paid", "place_of_supply": "TN"}]
    monkeypatch.setattr(zoho, "_http", lambda url, data=None, headers=None, timeout=30:
                        {"invoices": invoices, "page_context": {"has_more_page": False}})
    monkeypatch.setattr(zoho, "_http_bytes", lambda url, headers, timeout=60: b"%PDF " + url.encode())
    lines = zoho.download_invoices(cfg, conf, token="T")
    assert sorted(p.name for p in folder.iterdir()) == ["KMNRE_26-27_0001.pdf", "KMNRE_26-27_0002.pdf"]
    assert (folder / "KMNRE_26-27_0001.pdf").read_bytes() == b"by hand"
    assert "Kerala: 1 new invoice PDF(s) saved" in lines
    tn = cfg.states["tamil_nadu"].invoice_pdf_dir                    # default folder inside the tool
    assert tn.name == "Tamil Nadu" and tn.parent.name == "Sales Invoices" and (tn / "TN_0001.pdf").exists()


def test_books_off_when_not_configured(cfg):
    assert zoho.download_invoices(cfg, CONF, token="T") == []


def test_login_failure_is_explained(monkeypatch):
    monkeypatch.setattr(zoho, "_http", lambda *a, **k: {"error": "invalid_code"})
    with pytest.raises(zoho.ZohoError, match="invalid_code"):
        zoho.fetch(CONF)
