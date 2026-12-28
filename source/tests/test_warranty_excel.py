"""Tests for on-demand Warranty Card (from Excel) module."""
import json
import shutil
from pathlib import Path

import pytest
from openpyxl import Workbook

from kvdocs import warranty_excel
from kvdocs.config import AppConfig


class FakePdf:
    def convert(self, docx_path, pdf_path):
        Path(pdf_path).write_bytes(b"%PDF-1.4\n%fake\n")

    def close(self):
        pass


def test_warranty_excel_inspect_paginate_and_generate(tmp_path):
    here = Path(__file__).resolve()
    src = next((p / "config" for p in (here.parents[1], here.parents[2])
                if (p / "config" / "states" / "kerala" / "catalog.json").is_file()), None)
    if src is None:
        pytest.skip("company config not next to the source")

    root = tmp_path / "app"
    shutil.copytree(src / "states", root / "config" / "states", ignore=shutil.ignore_patterns("bis", "sld", "datasheet", "fixed", "~$*"))
    shutil.copy(src / "fields.json", root / "config" / "fields.json")
    for sid in ("kerala", "tamil_nadu"):
        for d in ("bis", "sld", "datasheet", "fixed"):
            (root / "config" / "states" / sid / d).mkdir(exist_ok=True)
    (root / "config" / "app.json").write_text(json.dumps({
        "states": ["kerala", "tamil_nadu"],
        "paths": {s: {"data_dir": f"data/{s}", "output_dir": f"output/{s}"} for s in ("kerala", "tamil_nadu")},
    }), encoding="utf-8")
    cfg = AppConfig(root)
    ke = cfg.states["kerala"]

    xl = tmp_path / "wc_source.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Raw Data"
    for _ in range(4):
        ws.append([])
    ws.append(["Consumer Number", "CN Name", "Address", "Panel Make", "Panel Serial Number",
               "Panel Quantity", "Kw", "inverter", "Inverter Serial No", "Invoice Number", "Invoice Date", "Commissioned"])
    ws.append(["1165021017331", "SIVAKUMAR", "PALAKKAD, 678553", "Adani 343", "SN1, SN2",
               "10", "3", "Sofar 3.3 KW", "INV1", "SOU/21-22/0426", "12.11.2021", "15.12.2021"])
    ws.append(["1165021018442", "RAJAN P", "KOCHI, 682001", "Adani 540", "SN3",
               "6", "3", "Deye 3 KW", "INV2", "SOU/21-22/0427", "13.11.2021", ""])
    for i in range(205):
        ws.append([f"116502109{i:04d}", f"Extra {i}", "Addr", "Adani 540", "SNX", "6", "3", "Sofar 3 KW", "INVX", "INV", "01.01.2022", "02.01.2022"])
    wb.save(xl)

    info = warranty_excel.inspect_file(ke, str(xl))
    assert info["sheet"] == "Raw Data"
    assert info["header_row"] == 5
    assert info["mapping"]["customer_name"] == "CN Name"
    assert info["mapping"]["commissioning_date"] == "Commissioned"

    p1 = warranty_excel.load_page(str(xl), "Raw Data", 5, info["mapping"], page=1, page_size=200)
    assert p1["total"] == 207 and p1["pages"] == 2 and len(p1["rows"]) == 200
    assert p1["rows"][0]["cno"] == "1165021090204"  # bottom-to-top order
    p2 = warranty_excel.load_page(str(xl), "Raw Data", 5, info["mapping"], page=2, page_size=200)
    assert len(p2["rows"]) == 7

    ctx = warranty_excel._build_warranty_context({
        "consumer_no": "1165021017331", "customer_name": "SIVAKUMAR", "address": "PALAKKAD",
        "module_make": "ADANI TOPCON 560", "module_type": "", "module_watts": "",
        "inverter_make": "PV Blink 2 Kw", "inverter_capacity": "2",
        "commissioning_date": "04.01.2025",
    }, ke, cfg)
    assert ctx["module_make_type"] == "ADANI TOPCON"
    assert ctx["module_watts"] == "560"
    assert ctx["warranty_card_inverter_make_capacity"] == "PV Blink 2 Kw"

    ctx2 = warranty_excel._build_warranty_context({
        "consumer_no": "1165021017332", "customer_name": "TEST", "address": "KOCHI",
        "module_make": "Adani Topcon 620", "module_type": "", "module_watts": "",
        "inverter_make": "Deye 3Kw", "inverter_capacity": "Kw",
        "commissioning_date": "04.01.2025",
    }, ke, cfg)
    assert ctx2["warranty_card_inverter_make_capacity"] == "Deye 3Kw"

    results = warranty_excel.generate_selected(
        cfg, "kerala", str(xl), "Raw Data", 5, info["mapping"],
        ["1165021017331", "1165021018442"], pdf_maker=FakePdf(),
    )
    ok_res, skip_res = results
    assert ok_res.created == ["1165021017331-Warranty Card.pdf"]
    assert Path(ok_res.folder).parent.name == "Warranty Card"
    assert (Path(ok_res.folder) / "1165021017331-Warranty Card.pdf").is_file()
    assert not skip_res.created
    assert skip_res.not_made == ["Warranty Card: missing: Commissioning date"]
