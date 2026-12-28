"""Each state's customer sheet is named after the state (17 Nov 2026). Fake data only."""
import json

from openpyxl import load_workbook

from kvdocs.config import AppConfig
from kvdocs.store import WorkingSheet

ROW = {"consumer_no": "1000000000001", "customer_name": "ANIL KUMAR TEST", "state": "Kerala"}


def test_sheet_is_named_after_the_state(cfg):
    assert cfg.states["kerala"].sheet_path().name == "Kerala working sheet.xlsx"
    assert cfg.states["tamil_nadu"].sheet_path().name == "Tamil Nadu working sheet.xlsx"
    st = cfg.states["tamil_nadu"]
    WorkingSheet(st.data_dir, [f.id for f in cfg.fields], st.sheet_path()).save({"01234567890": dict(ROW, consumer_no="01234567890")})
    assert load_workbook(st.sheet_path()).worksheets[0].title == "Tamil Nadu"


def test_old_sheet_name_is_renamed_once(cfg):
    kl = cfg.states["kerala"]
    kl.data_dir.mkdir(parents=True, exist_ok=True)
    old = kl.data_dir / "working_sheet.xlsx"
    WorkingSheet(kl.data_dir, [f.id for f in cfg.fields], old).save({ROW["consumer_no"]: dict(ROW)})
    (kl.data_dir / "working_sheet.backup.xlsx").write_bytes(old.read_bytes())
    app_file = cfg.root / "config" / "app.json"
    a = json.loads(app_file.read_text(encoding="utf-8"))
    a["use_shared"] = True                                         # shared drive: never renamed, still used
    a["shared_paths"] = {"kerala": {"data_dir": str(kl.data_dir), "output_dir": str(kl.output_dir)}}
    app_file.write_text(json.dumps(a), encoding="utf-8")
    assert AppConfig(cfg.root).states["kerala"].sheet_path() == old and old.exists()
    a["use_shared"] = False
    a["paths"]["kerala"]["sheet_file"] = str(old)                  # chosen file = the old default: follows
    app_file.write_text(json.dumps(a), encoding="utf-8")
    st = AppConfig(cfg.root).states["kerala"]
    new = kl.data_dir / "Kerala working sheet.xlsx"
    assert st.sheet_path() == new and new.exists() and not old.exists()
    assert (kl.data_dir / "Kerala working sheet.backup.xlsx").exists()
    assert ROW["consumer_no"] in WorkingSheet(st.data_dir, [f.id for f in cfg.fields], st.sheet_path()).load()
    a["paths"]["kerala"]["sheet_file"] = str(cfg.root / "elsewhere.xlsx")   # a real chosen sheet stays
    app_file.write_text(json.dumps(a), encoding="utf-8")
    assert AppConfig(cfg.root).states["kerala"].sheet_path() == cfg.root / "elsewhere.xlsx"
