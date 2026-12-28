"""Shared settings folder (settings_sync.py): two fake laptops and a fake shared folder, small dummy files only."""
import json
import os
import time
from pathlib import Path

from kvdocs import settings_sync as SS
from kvdocs import zoho


def laptop(tmp_path, name, rule=20):
    """A tool folder with just enough settings: rules, catalog, template, SLD, mapping, signature, login."""
    r = tmp_path / name
    c = r / "config"
    (c / "states" / "kerala" / "templates").mkdir(parents=True)
    (c / "states" / "kerala" / "sld").mkdir()
    (c / "mappings").mkdir()
    (r / "signature").mkdir(parents=True)
    (c / "app.json").write_text(json.dumps({"laptop": name}), encoding="utf-8")
    (c / "zoho_config.json").write_text(json.dumps({"client_secret": f"secret-{name}"}), encoding="utf-8")
    (c / "fields.json").write_text('{"fields": []}', encoding="utf-8")
    (c / "states" / "kerala" / "state.json").write_text(json.dumps({"capacity_check": {"below_pct": rule}}),
                                                        encoding="utf-8")
    (c / "states" / "kerala" / "catalog.json").write_text('{"documents": []}', encoding="utf-8")
    (c / "states" / "kerala" / "templates" / "WCR.docx").write_bytes(b"fake template v1")
    (c / "states" / "kerala" / "sld" / "3 KW 6 PANELS 3KW INVERTER 1 PHASE.pdf").write_bytes(b"%PDF fake sld")
    (c / "mappings" / "FakeCRM.json").write_text('{"name": "FakeCRM"}', encoding="utf-8")
    (r / "signature" / "signature.jpg").write_bytes(b"fake signature A")
    return r


def sync(root, shared):
    return SS.SettingsSync(root, shared).run()


def edit(p: Path, text):
    p.write_text(text, encoding="utf-8")
    t = time.time() + 2                       # a clearly newer time, whatever the clock resolution
    os.utime(p, (t, t))


def test_off_and_unreachable(tmp_path):
    a = laptop(tmp_path, "A")
    r = sync(a, None)
    assert not r["ok"] and r["error"].startswith("off")
    r = sync(a, tmp_path / "Z" / "not there")
    assert not r["ok"] and "not reachable" in r["error"]
    assert (a / "config" / "states" / "kerala" / "state.json").exists()        # nothing touched
    r = sync(a, a / "config")
    assert "different folder" in r["error"]


def test_first_laptop_fills_the_folder_but_never_shares_login_or_app_json(tmp_path):
    a, shared = laptop(tmp_path, "A"), tmp_path / "shared"
    shared.mkdir()
    r = sync(a, shared)
    assert r["ok"], r
    assert (shared / "config" / "states" / "kerala" / "templates" / "WCR.docx").read_bytes() == b"fake template v1"
    assert (shared / "config" / "mappings" / "FakeCRM.json").exists()
    assert (shared / "signature" / "signature.jpg").exists()
    assert not (shared / "config" / "app.json").exists()
    assert not (shared / "config" / "zoho_config.json").exists()
    assert (shared / "settings_changes.log").exists() and not (shared / "settings.lock").exists()


def test_joining_laptop_takes_the_shared_settings_and_keeps_its_own_aside(tmp_path):
    a, b, shared = laptop(tmp_path, "A", rule=20), laptop(tmp_path, "B", rule=99), tmp_path / "shared"
    shared.mkdir()
    sync(a, shared)
    (b / "config" / "states" / "kerala" / "sld" / "only on B.pdf").write_bytes(b"%PDF b")
    r = sync(b, shared)
    assert r["ok"], r
    rule = json.loads((b / "config" / "states" / "kerala" / "state.json").read_text(encoding="utf-8"))
    assert rule["capacity_check"]["below_pct"] == 20                     # the folder's value
    assert not (b / "config" / "states" / "kerala" / "sld" / "only on B.pdf").exists()
    kept = Path(r["kept_aside"])
    assert (kept / "config" / "states" / "kerala" / "sld" / "only on B.pdf").exists()        # never deleted
    assert json.loads((kept / "config" / "states" / "kerala" / "state.json").read_text())["capacity_check"][
        "below_pct"] == 99
    assert json.loads((b / "config" / "app.json").read_text()) == {"laptop": "B"}            # untouched
    assert "secret-B" in (b / "config" / "zoho_config.json").read_text()


def test_a_change_on_any_laptop_reaches_the_others(tmp_path):
    a, b, shared = laptop(tmp_path, "A"), laptop(tmp_path, "B"), tmp_path / "shared"
    shared.mkdir()
    sync(a, shared)
    sync(b, shared)
    # B changes the rule, adds an SLD and replaces the signature
    edit(b / "config" / "states" / "kerala" / "state.json", json.dumps({"capacity_check": {"below_pct": 25}}))
    (b / "config" / "states" / "kerala" / "sld" / "5 KW 9 PANELS 5KW INVERTER 1 PHASE.pdf").write_bytes(b"%PDF new")
    edit(b / "signature" / "signature.jpg", "new signer")
    r = sync(b, shared)
    assert len(r["sent"]) == 3, r
    r = sync(a, shared)
    assert len(r["received"]) == 3, r
    assert json.loads((a / "config" / "states" / "kerala" / "state.json").read_text())["capacity_check"][
        "below_pct"] == 25
    assert (a / "config" / "states" / "kerala" / "sld" / "5 KW 9 PANELS 5KW INVERTER 1 PHASE.pdf").exists()
    assert (a / "signature" / "signature.jpg").read_text() == "new signer"
    # and A's change goes back to B
    edit(a / "config" / "states" / "kerala" / "templates" / "WCR.docx", "fake template v2")
    sync(a, shared)
    r = sync(b, shared)
    assert r["received"] == ["config/states/kerala/templates/WCR.docx"]
    assert (b / "config" / "states" / "kerala" / "templates" / "WCR.docx").read_text() == "fake template v2"
    assert sync(b, shared)["sent"] == [] and sync(a, shared)["received"] == []               # settled


def test_a_removed_file_is_removed_everywhere_but_kept_aside(tmp_path):
    a, b, shared = laptop(tmp_path, "A"), laptop(tmp_path, "B"), tmp_path / "shared"
    shared.mkdir()
    sync(a, shared)
    sync(b, shared)
    sld = Path("config", "states", "kerala", "sld", "3 KW 6 PANELS 3KW INVERTER 1 PHASE.pdf")
    (a / sld).unlink()
    r = sync(a, shared)
    assert r["removed"] == [sld.as_posix()]
    assert not (shared / sld).exists() and list((shared / "_removed").rglob(sld.name))      # kept in _removed
    r = sync(b, shared)
    assert not (b / sld).exists() and list((b / "data" / "settings_removed").rglob(sld.name))


def test_changed_on_two_laptops_at_once_the_shared_one_wins_and_nothing_is_lost(tmp_path):
    a, b, shared = laptop(tmp_path, "A"), laptop(tmp_path, "B"), tmp_path / "shared"
    shared.mkdir()
    sync(a, shared)
    sync(b, shared)
    tpl = Path("config", "states", "kerala", "templates", "WCR.docx")
    edit(a / tpl, "edited on A")
    edit(b / tpl, "edited on B")
    sync(a, shared)                                       # A synced first
    r = sync(b, shared)
    assert r["conflicts"] == [tpl.as_posix()]
    assert (b / tpl).read_text() == "edited on A"
    assert [p.read_text() for p in (b / "data" / "settings_conflicts").rglob("WCR.docx")] == ["edited on B"]


def test_an_emptied_shared_folder_removes_nothing(tmp_path):
    import shutil
    a, shared = laptop(tmp_path, "A"), tmp_path / "shared"
    shared.mkdir()
    sync(a, shared)
    for i in range(10):                                   # enough files for the guard to matter
        (a / "config" / "states" / "kerala" / "sld" / f"{i} KW.pdf").write_bytes(b"%PDF")
    sync(a, shared)
    shutil.rmtree(shared / "config")
    (shared / "config").mkdir()
    r = sync(a, shared)
    assert not r["ok"] and "would be removed" in r["error"]
    assert len(list((a / "config" / "states" / "kerala" / "sld").glob("*.pdf"))) == 11


def test_a_wrong_folder_with_other_files_is_refused(tmp_path):
    a, wrong = laptop(tmp_path, "A"), tmp_path / "wrong"
    (wrong / "config").mkdir(parents=True)
    (wrong / "config" / "something.txt").write_text("x")
    (wrong / "config" / "mappings").mkdir()
    (wrong / "config" / "mappings" / "x.json").write_text("{}")
    r = sync(a, wrong)
    assert not r["ok"] and "no complete settings" in r["error"]
    assert (a / "config" / "mappings" / "FakeCRM.json").exists()


def test_catalogs_and_rules_are_copied_after_the_files(tmp_path, monkeypatch):
    a, shared = laptop(tmp_path, "A"), tmp_path / "shared"
    shared.mkdir()
    order = []
    real = SS._copy
    monkeypatch.setattr(SS, "_copy", lambda s, d: (order.append(Path(d).name), real(s, d)))
    sync(a, shared)
    jsons = [i for i, n in enumerate(order) if n.endswith(".json")]
    others = [i for i, n in enumerate(order) if not n.endswith(".json")]
    assert others and jsons and max(others) < min(jsons)


def test_a_file_open_in_word_is_tried_again_later(tmp_path, monkeypatch):
    a, b, shared = laptop(tmp_path, "A"), laptop(tmp_path, "B"), tmp_path / "shared"
    shared.mkdir()
    sync(a, shared)
    sync(b, shared)
    tpl = Path("config", "states", "kerala", "templates", "WCR.docx")
    edit(a / tpl, "v2")
    sync(a, shared)
    real = SS._copy

    def locked(s, d):
        if Path(d).name == "WCR.docx":
            raise PermissionError(13, "open in Word")
        return real(s, d)
    monkeypatch.setattr(SS, "_copy", locked)
    r = sync(b, shared)
    assert r["busy"] and (b / tpl).read_text() == "fake template v1"
    monkeypatch.setattr(SS, "_copy", real)
    assert sync(b, shared)["received"] == [tpl.as_posix()] and (b / tpl).read_text() == "v2"


def test_runner_waits_while_documents_are_being_made(tmp_path):
    a, shared = laptop(tmp_path, "A"), tmp_path / "shared"
    shared.mkdir()
    busy = {"on": True}
    runner = SS.Runner(SS.SettingsSync(a, shared), paused=lambda: busy["on"], interval=0.1).start()
    try:
        time.sleep(0.5)
        assert not (shared / "config").exists()                   # nothing while a run is going on
        busy["on"] = False
        for _ in range(50):
            time.sleep(0.1)
            if (shared / "config" / "fields.json").exists():
                break
        assert (shared / "config" / "fields.json").exists()
    finally:
        runner.stop()


def test_zoho_login_stays_local_and_fields_come_from_the_shared_file(tmp_path):
    class Cfg:
        root = tmp_path
    c = tmp_path / "config"
    c.mkdir()
    login = {"accounts_url": "https://accounts.zoho.in", "api_domain": "https://www.zohoapis.in",
             "client_id": "id", "client_secret": "local secret", "refresh_token": "tok",
             "module": "OldModule", "fields": ["Old"]}
    (c / "zoho_config.json").write_text(json.dumps(login), encoding="utf-8")
    (c / "zoho_fields.json").write_text(json.dumps({"module": "Deals", "fields": ["Consumer_Number"],
                                                    "client_secret": "must be ignored"}), encoding="utf-8")
    conf, text = zoho.load_config(Cfg)
    assert conf["module"] == "Deals" and conf["fields"] == ["Consumer_Number"]
    assert conf["client_secret"] == "local secret"
    (c / "zoho_config.json").unlink()
    assert zoho.load_config(Cfg)[0] is None                        # no login here: still off


def test_settings_page_shows_off_by_default(cfg):
    import threading as th
    from kvdocs import webapi
    api = object.__new__(webapi.Api)
    api._cfg, api._root, api._models, api._dfp, api._lock = cfg, cfg.root, {}, {}, th.RLock()
    api._jobs = {}
    api._start_sync()
    s = api.settings_sync_status()
    assert s["on"] is False and "shared_settings" in s["help"]
    assert api.settings_sync_now()["ok"] is False
    assert cfg.shared_settings is None


def test_the_change_log_says_who_and_which_laptop(tmp_path):
    import getpass
    a, shared = laptop(tmp_path, "A"), tmp_path / "shared"
    shared.mkdir()
    s = SS.SettingsSync(a, shared)
    s.run()
    edit(a / "config" / "states" / "kerala" / "state.json", '{"capacity_check": {"below_pct": 21}}')
    s.run()
    lines = s.changes()
    assert len(lines) == 2 and f"user {getpass.getuser()}" in lines[0] and "state.json" in lines[0]
    assert SS.SettingsSync(a, None).changes() == []
