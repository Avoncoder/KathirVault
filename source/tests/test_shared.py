"""Shared drive: one laptop writes the customer sheet at a time; the Z: paths switch. Fake data only."""
import json
import os
import threading
import time

import pytest

from kvdocs import store
from kvdocs.config import AppConfig
from kvdocs.store import StoreError, WorkingSheet, write_lock

ROW = {"1000000000001": {"consumer_no": "1000000000001", "customer_name": "TEST ONE"}}


def sheet(cfg):
    st = cfg.states["kerala"]
    return WorkingSheet(st.data_dir, [f.id for f in cfg.fields], st.sheet_path())


def test_second_writer_waits_then_saves(cfg):
    ws = sheet(cfg)
    ws.save(ROW)
    done = threading.Event()
    holder_ready = threading.Event()

    def other_laptop():                       # holds the lock for a moment, like a slow save elsewhere
        with write_lock(ws.path):
            holder_ready.set()
            time.sleep(0.8)
    t = threading.Thread(target=other_laptop)
    t.start()
    holder_ready.wait(2)
    w = threading.Thread(target=lambda: (ws.save(ROW), done.set()))
    w.start()
    assert not done.wait(0.4)                 # waits its turn
    assert done.wait(5)                       # then saves
    t.join()
    assert not os.path.exists(str(ws.path) + ".lock")


def test_no_turn_means_nothing_written_and_a_clear_message(cfg, monkeypatch):
    ws = sheet(cfg)
    ws.save(ROW)
    before = ws.path.read_bytes()
    lock = str(ws.path) + ".lock"
    with open(lock, "w") as f:
        f.write("staff on LAPTOP-2 at now")
    monkeypatch.setattr(store, "LOCK_WAIT_S", 0.5)
    with pytest.raises(StoreError) as e:
        with write_lock(ws.path, wait=0.5):
            pass
    assert "LAPTOP-2" in str(e.value) and "Nothing was changed" in str(e.value)
    assert ws.path.read_bytes() == before
    os.remove(lock)


def test_lock_left_by_a_crashed_laptop_is_cleared(cfg):
    ws = sheet(cfg)
    ws.save(ROW)
    lock = str(ws.path) + ".lock"
    with open(lock, "w") as f:
        f.write("old")
    old = time.time() - store.LOCK_STALE_S - 5
    os.utime(lock, (old, old))
    rows = ws.load()
    rows["1000000000001"]["customer_name"] = "TEST ONE CHANGED"
    ws.save(rows)
    assert ws.load()["1000000000001"]["customer_name"] == "TEST ONE CHANGED"
    assert not os.path.exists(lock)


def test_same_thread_can_lock_again(cfg):
    ws = sheet(cfg)
    with write_lock(ws.path):
        ws.save(ROW)                          # save takes the lock again inside: no wait
    assert not os.path.exists(str(ws.path) + ".lock")


def test_shared_paths_only_when_switched_on(cfg, tmp_path):
    app_file = cfg.root / "config" / "app.json"
    a = json.loads(app_file.read_text(encoding="utf-8"))
    shared = tmp_path / "Z" / "Kerala"
    a["paths"]["kerala"]["sheet_file"] = str(tmp_path / "local.xlsx")
    a["shared_paths"] = {"kerala": {"data_dir": str(shared / "data"), "output_dir": str(shared / "docs")}}
    a["use_shared"] = False
    app_file.write_text(json.dumps(a), encoding="utf-8")
    st = AppConfig(cfg.root).states["kerala"]
    assert st.sheet_path() == tmp_path / "local.xlsx"
    a["use_shared"] = True
    app_file.write_text(json.dumps(a), encoding="utf-8")
    st = AppConfig(cfg.root).states["kerala"]
    assert st.data_dir == shared / "data" and st.output_dir == shared / "docs"
    assert st.sheet_path() == shared / "data" / "Kerala working sheet.xlsx"      # the local sheet does not win
