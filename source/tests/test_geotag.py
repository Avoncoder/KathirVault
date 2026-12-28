"""Geotag PDF: the customer's photos merged, one per A4 page. Fake photos only."""
from pathlib import Path

from PIL import Image

from kvdocs import generate
from tests.conftest import FakePdf, customer, import_file, set_eb, write_export

K1 = "1000000000001"


def photo(path, size=(300, 200), color="red"):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)


def ready(cfg, profile, tmp_path, mode="Bank loan"):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, **{"Payment Mode": mode})]))
    set_eb(cfg, "kerala", K1)


def test_photos_merged_one_per_page(cfg, profile, tmp_path):
    import fitz
    sub = cfg.states["kerala"].geotag_dir / f"FAKE NAME_{K1}"
    photo(sub / "b panel.jpg")
    photo(sub / "a inverter.png", (200, 400), "blue")
    (sub / "notes.txt").write_text("ignored")
    ready(cfg, profile, tmp_path)
    res = generate.run_batch(cfg, "kerala", [K1], ["geotag"], pdf_maker=FakePdf())[0]
    assert not res.not_made and not res.problems, (res.not_made, res.problems)
    pdf = [p for p in res.created if p.endswith(f"{K1}-Geotag.pdf")]
    assert pdf
    d = fitz.open(pdf[0])
    assert len(d) == 2 and round(d[0].rect.width) == 595 and round(d[0].rect.height) == 842


def test_missing_photos_skip_only_geotag_and_one_photo_is_enough(cfg, profile, tmp_path):
    import fitz
    ready(cfg, profile, tmp_path)
    res = generate.run_batch(cfg, "kerala", [K1], ["wcr", "geotag"], pdf_maker=FakePdf())[0]
    assert [Path(p).name for p in res.created] == [f"{K1}-WCR.pdf"]
    assert any("no subfolder for consumer" in n for n in res.not_made), res.not_made
    (cfg.states["kerala"].geotag_dir / K1).mkdir(parents=True, exist_ok=True)
    res = generate.run_batch(cfg, "kerala", [K1], ["geotag"], pdf_maker=FakePdf())[0]
    assert any("has no photos" in n for n in res.not_made), res.not_made
    photo(cfg.states["kerala"].geotag_dir / K1 / "panel.jpg")              # 19 Nov 2026: one photo is enough
    res = generate.run_batch(cfg, "kerala", [K1], ["geotag"], pdf_maker=FakePdf())[0]
    pdf = [p for p in res.created if p.endswith(f"{K1}-Geotag.pdf")]
    assert pdf and len(fitz.open(pdf[0])) == 1, (res.not_made, res.problems)


def test_cash_customer_gets_no_geotag(cfg, profile, tmp_path):
    sub = cfg.states["kerala"].geotag_dir / K1
    photo(sub / "1.jpg")
    photo(sub / "2.jpg")
    ready(cfg, profile, tmp_path, mode="Cash")
    res = generate.run_batch(cfg, "kerala", [K1], ["geotag"], pdf_maker=FakePdf())[0]
    assert not any("Geotag" in p for p in res.created)
