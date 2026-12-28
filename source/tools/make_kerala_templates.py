"""One-off: turn the blank Kerala samples into templates with {{ placeholders }}.

    python tools/make_kerala_templates.py <WCR sample.docx> <Net Meter agreement sample.docx>

Later templates can be edited directly in Word: type {{ field_id }} where a value goes.
"""
import sys
from pathlib import Path

import docx

OUT = Path(__file__).resolve().parent.parent / "config" / "states" / "kerala" / "templates"


def put(cell, text, like=None):
    """Write text into an empty cell, using the font size of a nearby run."""
    p = cell.paragraphs[-1]
    run = p.add_run(text)
    if like is not None and like.font.size:
        run.font.size = like.font.size
    return run


def before(run, text):
    """Insert text at the start of an existing run (keeps its formatting)."""
    run.text = text + run.text


def make_wcr(src):
    d = docx.Document(src)
    vendor, cust, spec = d.tables[0], d.tables[1], d.tables[2]
    like = cust.cell(1, 0).paragraphs[-1].runs[0]
    for r, text in [(1, "{{ customer_name }}"), (2, "{{ address }}"), (3, "{{ consumer_no }}"),
                    (4, "{{ circle }}"), (5, "{{ section }}"), (6, "{{ phone }}"),
                    (7, "{{ dc_capacity_kw }} kW"), (8, "{{ phase }}")]:
        put(cust.cell(r, 1), text, like)
    make = spec.cell(2, 1)
    make.paragraphs[0].runs[0].text = "{{ module_make }}"
    put(spec.cell(2, 3), "{{ inverter_make }} {{ inverter_capacity }}", like)
    put(spec.cell(3, 1), "{{ module_type }}", like)
    put(spec.cell(3, 3), "{{ inverter_serial }}", like)
    before(spec.cell(4, 1).paragraphs[0].runs[0], "{{ module_watts }} ")
    put(spec.cell(5, 1), "{{ module_serials }} ({{ module_serials_count }} Nos)", like)
    for p in d.paragraphs:
        if p.text.startswith("Installation Work Completed on"):
            dot = next(r for r in p.runs if r.text == ".")
            before(dot, "{{ completion_date }}")
    d.save(OUT / "WCR.docx")


def make_agreement(src):
    d = docx.Document(src)
    t1, t2 = d.tables[0], d.tables[1]
    for r, text in [(0, "{{ customer_name }}"), (1, "{{ address }}"),
                    (2, "{{ consumer_no }}"), (3, "{{ supply_voltage }}")]:
        put(t1.cell(r, 1), text)
    before(t1.cell(4, 1).paragraphs[0].runs[0], "{{ connected_load_w }}")
    # Only what staff fill today; the other rows stay blank.
    for r, text in [(0, "{{ premises_address }}"), (2, "{{ meter_no_make }}"),
                    (7, "{{ section }}"), (11, "{{ gps }}")]:
        put(t2.cell(r, 1), text)
    before(t2.cell(6, 1).paragraphs[0].runs[0], "{{ capacity_kw }} ")
    paras = d.paragraphs
    for i, p in enumerate(paras):
        if p.text.startswith("Assistant Engineer"):
            p.runs[-1].text = " {{ section }}"
        if p.text == "1st Party":
            paras[i - 2].add_run("{{ customer_name }}")
            paras[i - 1].add_run("{{ address }}")
    d.save(OUT / "Net Meter Agreement.docx")


def make_testing_inverter(src):
    d = docx.Document(src)
    t = d.tables[0]
    # Division & Sub Division (row 1) stays blank.
    for r, text in [(2, "{{ section }}"), (3, "{{ consumer_no }}"),
                    (4, "{{ tariff_category }}/{{ supply_voltage }}"), (6, "{{ customer_name }}"),
                    (7, "{{ address }}"), (8, "{{ email }}"), (9, "{{ phone }}"), (10, "{{ alt_phone }}"),
                    (12, "{{ bank_name }}"), (13, "{{ bank_account }}"), (14, "{{ bank_ifsc }}"),
                    (20, "{{ plant_type }}"), (22, "{{ module_serials_count }}"),
                    (24, "{{ inverter_make_serials }}"), (25, "{{ inverter_phase }}")]:
        put(t.cell(r, 2), text)
    for r, text in [(5, "{{ connected_load_w }} "), (21, "{{ capacity_kw }} "),
                    (23, "{{ module_watts }} "), (26, "{{ inverter_total_kw }} ")]:
        before(t.cell(r, 2).paragraphs[0].runs[0], text)
    d.save(OUT / "Testing Solar Inverter.docx")


def make_tsun(src, name):
    d = docx.Document(src)
    put(d.tables[0].cell(0, 6), "{{ item_serial }}")
    d.save(OUT / name)


if __name__ == "__main__":
    # args: WCR, agreement, [Testing solar Inverter, TSUN 2KW, TSUN 1KW]
    OUT.mkdir(parents=True, exist_ok=True)
    make_wcr(sys.argv[1])
    make_agreement(sys.argv[2])
    if len(sys.argv) > 3:
        make_testing_inverter(sys.argv[3])
        make_tsun(sys.argv[4], "TSUN Test Report 2KW.docx")
        make_tsun(sys.argv[5], "TSUN Test Report 1KW.docx")
    print("templates written to", OUT)
