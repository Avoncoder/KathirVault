"""Fixed PDFs: the same file copied into every customer's folder, once. Fake data only."""
import datetime as dt
from pathlib import Path

from kvdocs import generate
from kvdocs.config import AppConfig, expiry_date, fixed_file_problems
from tests.conftest import FakePdf, customer, import_file, set_eb, write_export

K1 = "1000000000001"
FIXED = [f"{K1}-MCB Test Certificate.pdf", f"{K1}-KSEB Agreement Stamp Paper.pdf"]


def ready(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1)]))
    set_eb(cfg, "kerala", K1)


def test_fixed_docs_copied_once(cfg, profile, tmp_path):
    ready(cfg, profile, tmp_path)
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr"], pdf_maker=FakePdf())[0]
    assert res.ok, res.problems
    folder = Path(res.folder)
    for name in FIXED:
        assert (folder / name).read_bytes() == (cfg.states["kerala"].fixed_docs[FIXED.index(name)][0]).read_bytes()
    again = generate.run_batch(cfg, "kerala", [K1], ["wcr"], pdf_maker=FakePdf())[0]
    assert len(res.copied) == 2 and not again.copied           # not copied twice


def test_optional_fixed_docs_unticked_and_copied_when_ticked(cfg, profile, tmp_path):
    st = cfg.states["kerala"]
    assert not st.doc("spd_certificates").default_on and not st.doc("annexures").default_on
    ready(cfg, profile, tmp_path)
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr"], pdf_maker=FakePdf())[0]
    assert not any("SPD" in p or "Annexure" in p for p in res.copied)
    res = generate.run_batch(cfg, "kerala", [K1], ["spd_certificates", "annexures"], pdf_maker=FakePdf())[0]
    assert res.ok, res.problems
    names = sorted(Path(p).name for p in res.copied)
    assert names == sorted(f"{K1}-{n}.pdf" for n in [
        "AC SPD CE Certificate", "DC SPD CE Certificate", "Elmex AC SPD Test Report",
        "Elmex DC SPD Test Report", "Annexure 1", "Annexure 2", "Annexure 3"])


def test_spd_expiry_read_from_certificate(cfg):
    doc = cfg.states["kerala"].doc("spd_certificates")
    assert expiry_date(doc.files[0]["file"]) == dt.date(2027, 4, 10)
    assert fixed_file_problems(doc, today=dt.date(2026, 10, 29)) == ("", "")
    err, warn = fixed_file_problems(doc, today=dt.date(2027, 3, 20))
    assert not err and "expires on 10-04-2027" in warn
    err, _ = fixed_file_problems(doc, today=dt.date(2027, 4, 11))
    assert "AC SPD CE Certificate.pdf EXPIRED on 10-04-2027" in err


def test_expired_certificate_stops_it(cfg, profile, tmp_path, monkeypatch):
    import kvdocs.config as C
    real = C.fixed_file_problems
    monkeypatch.setattr(C, "fixed_file_problems", lambda d, today=None: real(d, dt.date(2028, 1, 1)))
    ready(cfg, profile, tmp_path)
    res = generate.run_batch(cfg, "kerala", [K1], ["spd_certificates"], pdf_maker=FakePdf())[0]
    assert not res.copied and "EXPIRED" in "; ".join(res.not_made)
    assert not cfg.states["kerala"].doc("annexures").error      # annexures have no expiry
