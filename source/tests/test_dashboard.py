"""Dashboard numbers: worked out from the same checks as the customer table. Fake data only."""
import datetime as dt

from kvdocs import checks, dashboard, generate
from kvdocs.store import DocRecord, WorkingSheet
from tests.conftest import FakePdf, customer, import_file, set_eb, write_export

K1, K2, K3 = "1000000000001", "1000000000002", "1000000000003"


def load(cfg):
    st = cfg.states["kerala"]
    rows = WorkingSheet(st.data_dir, [f.id for f in cfg.fields], st.sheet_path()).load()
    index = checks.SerialIndex(rows, st)
    evals = {c: checks.evaluate(r, st, cfg, index, st.catalog) for c, r in rows.items()}
    return st, rows, evals, DocRecord(st.data_dir).by_customer()


def test_counts_attention_and_week(cfg, profile, tmp_path):
    recs = [customer(K1, name="Ready One"), customer(K2, name="Made Two", prefix="BB26TEST"),
            customer(K3, name="Broken Three", prefix="CC26TEST", **{"Customer Name": ""})]
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", recs))
    for k in (K1, K2, K3):
        set_eb(cfg, "kerala", k)
    generate.run_batch(cfg, "kerala", [K2], ["wcr"], pdf_maker=FakePdf())
    st, rows, evals, made = load(cfg)
    wcr = [d for d in st.catalog if d.id == "wcr"]

    s = dashboard.summary(rows, evals, made, st.catalog, wcr)
    assert s["ready"] == 1                                  # K1: WCR not made yet; K2 has it; K3 stopped
    assert [(c, kind) for c, _, kind, _ in s["attention"]] == [(K3, "stopped")]
    assert s["made_week"] == 1 and s["per_day"][-1] == (dt.date.today(), 1) and len(s["per_day"]) == 7
    later = dashboard.summary(rows, evals, made, st.catalog, wcr, today=dt.date.today() + dt.timedelta(days=8))
    assert later["made_week"] == 0


def test_library_lines(cfg):
    st = cfg.states["kerala"]
    s = dashboard.summary({}, {}, {}, st.catalog, [])
    lib = {name: (text, level) for name, text, level in s["library"]}
    assert lib["Datasheets (panel + inverter)"] == ("waiting for files", "error")
    assert lib["SLD (chosen by capacity, panels, inverter, phase)"] == ("ready", "ok")
    assert s["alerts"] == sum(1 for _, _, lv in s["library"] if lv != "ok")
