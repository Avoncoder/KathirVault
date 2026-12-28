import hashlib

from kvdocs.store import UnassignedList, WorkingSheet
from tests.conftest import customer, import_file, write_export

K1, K2, T1 = "1000000000001", "1000000000002", "0900000000003"


def sheet(cfg, sid):
    return WorkingSheet(cfg.states[sid].data_dir, [f.id for f in cfg.fields], cfg.states[sid].sheet_path()).load()


def test_first_import_splits_states_and_unassigned(cfg, profile, tmp_path):
    path = write_export(tmp_path / "export.xlsx", [
        customer(K1, "Anil Test"), customer(K2, "Beena Test"),
        customer(T1, "Chitra Test", state="Tamil Nadu"),
        customer("1000000000009", "Unknown State", state=""),
    ])
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    plan = import_file(cfg, profile, path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before      # export never changed
    k, t = sheet(cfg, "kerala"), sheet(cfg, "tamil_nadu")
    assert set(k) == {K1, K2} and set(t) == {T1}
    assert k[K1]["address"] == "12 Fake Street, Testpuram"
    assert k[K1]["completion_date"] == "01-10-2026"
    assert k[K1]["module_serials"].count("AS26") == 6
    assert set(UnassignedList(cfg.unassigned_file).load()) == {"1000000000009"}
    assert not plan.problems


def test_reimport_never_duplicates_and_asks_about_changes(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "a.xlsx", [customer(K1, "Anil Test")]))
    path = write_export(tmp_path / "b.xlsx", [customer(K1, "Anil Test", Mobile="9000000002"),
                                              customer(K2, "Beena Test")])
    plan = import_file(cfg, profile, path, accept_all=False)
    assert [(c.field, c.old, c.new) for c in plan.changes] == [("phone", "9000000001", "9000000002")]
    k = sheet(cfg, "kerala")
    assert len(k) == 2 and k[K1]["phone"] == "9000000001"           # kept, as chosen
    import_file(cfg, profile, path, accept_all=True)
    assert sheet(cfg, "kerala")[K1]["phone"] == "9000000002"


def test_unchanged_reimport_is_quiet(cfg, profile, tmp_path):
    path = write_export(tmp_path / "a.xlsx", [customer(K1)])
    import_file(cfg, profile, path)
    plan = import_file(cfg, profile, path)
    assert not plan.changes and plan.unchanged["kerala"] == 1 and not plan.new


def test_kerala_only_import_does_not_touch_tamil_nadu(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "a.xlsx", [customer(T1, state="TN")]))
    tn_file = cfg.states["tamil_nadu"].data_dir / "Tamil Nadu working sheet.xlsx"
    stamp = tn_file.stat().st_mtime_ns
    import_file(cfg, profile, write_export(tmp_path / "b.xlsx", [customer(K1)]))
    assert tn_file.stat().st_mtime_ns == stamp


def test_state_conflict_is_reported_not_moved(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "a.xlsx", [customer(K1)]))
    plan = import_file(cfg, profile, write_export(tmp_path / "b.xlsx", [customer(K1, state="Tamil Nadu")]))
    assert any("not imported" in p for p in plan.problems)
    assert K1 in sheet(cfg, "kerala") and K1 not in sheet(cfg, "tamil_nadu")


def test_rows_split_per_panel_are_combined(cfg, profile, tmp_path):
    a = customer(K1, n_panels=0)
    rows = [dict(a, **{"Panel Serials": f"AS26ROW{i}"}) for i in range(3)]
    import_file(cfg, profile, write_export(tmp_path / "a.xlsx", rows))
    assert sheet(cfg, "kerala")[K1]["module_serials"] == "AS26ROW0, AS26ROW1, AS26ROW2"


def test_repeated_rows_that_disagree_are_not_imported(cfg, profile, tmp_path):
    rows = [customer(K1, "Anil Test"), customer(K1, "Another Name")]
    plan = import_file(cfg, profile, write_export(tmp_path / "a.xlsx", rows))
    assert K1 not in sheet(cfg, "kerala")
    assert any("different 'Customer name'" in p for p in plan.problems)


def test_unreadable_consumer_number_is_reported(cfg, profile, tmp_path):
    plan = import_file(cfg, profile, write_export(tmp_path / "a.xlsx", [customer("1.00000E+12")]))
    assert any("scientific notation" in p for p in plan.problems)


def test_unassigned_customer_moves_once_state_is_known(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "a.xlsx", [customer(K1, state="")]))
    assert K1 in UnassignedList(cfg.unassigned_file).load()
    import_file(cfg, profile, write_export(tmp_path / "b.xlsx", [customer(K1)]))
    assert K1 not in UnassignedList(cfg.unassigned_file).load()
    assert K1 in sheet(cfg, "kerala")


def test_csv_export(cfg, profile, tmp_path):
    import csv
    from tests.conftest import HEADERS
    p = tmp_path / "export.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADERS)
        rec = customer(K1)
        rec["Installed On"] = "01/10/2026"
        w.writerow([rec[h] for h in HEADERS])
    from kvdocs import importer
    raw = importer.read_raw(p)
    assert importer.guess_header_row(raw) == 1
    _, rows = importer.table(raw, 1)
    plan = importer.plan_import(cfg, profile, rows, p.name)
    assert plan.new["kerala"][K1]["completion_date"] == "01-10-2026"
