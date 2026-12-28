"""Signed sales invoice for loan customers. Fake invoices only."""
import fitz
import pytest
from PIL import Image

from kvdocs import generate, invoice
from tests.conftest import HEADERS, FakePdf, customer, import_file, set_eb, write_export
from tests.test_checks_generate import status

K1 = "1000000000001"
LOAN_HEADERS = HEADERS
PAGE1 = """KathirVault Automation Pvt Ltd
Original For Recipient
Billing Address
{name}
12 FAKE STREET
Consumer No: {cno}
Invoice No {inv}
Payment Terms {terms}
E-way Bill No 0000
Microinverter - {serial}
For KathirVault Automation Pvt Ltd
Authorized Signatory"""


def write_invoice(path, name="Loan Test", cno=K1, inv="KMNRE/26-27/0001", terms="5000 ADVANCE PAID,1 LOAN AMOUNT RECEIVED",
                  serial=f"INV{K1[-6:]}", pages=6):
    doc = fitz.open()
    for i in range(pages):
        p = doc.new_page()
        p.insert_text((40, 60), PAGE1.format(name=name, cno=cno, inv=inv, terms=terms, serial=serial) if i % 2 == 0
                      else "Customer Signature", fontsize=9)
    doc.save(str(path))


@pytest.fixture
def ready(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, "Loan Test", **{"Payment Mode": "Bank Loan"})],
                                           headers=LOAN_HEADERS))
    set_eb(cfg, "kerala", K1)
    st = cfg.states["kerala"]
    st.invoice_pdf_dir = tmp_path / "invoices"
    st.invoice_pdf_dir.mkdir()
    cfg.signature_dir = tmp_path / "signature"
    cfg.signature_dir.mkdir()
    Image.new("RGB", (120, 70), "blue").save(cfg.signature_dir / "sign.png")
    invoice._memo.clear()
    return cfg


@pytest.fixture
def profile(profile):
    return profile


def test_page_one_only_with_sign(ready):
    write_invoice(ready.states["kerala"].invoice_pdf_dir / "whatever name.pdf")
    res = generate.run_batch(ready, "kerala", [K1], ["sales_invoice"], pdf_maker=FakePdf())[0]
    assert res.ok, res.problems
    doc = fitz.open(res.created[0])
    assert len(doc) == 1 and len(doc[0].get_images()) == 1
    assert res.created[0].endswith(f"{K1}-Sales Invoice.pdf")


def test_not_a_loan_customer_gets_nothing(cfg, profile, tmp_path):
    import_file(cfg, profile, write_export(tmp_path / "e.xlsx", [customer(K1, **{"Payment Mode": "Cash"})],
                                           headers=LOAN_HEADERS))
    set_eb(cfg, "kerala", K1)
    res = generate.run_batch(cfg, "kerala", [K1], ["sales_invoice"], pdf_maker=FakePdf())[0]
    assert not res.created and "does not apply" in res.skipped[0]


def test_checks_against_the_sheet(ready):
    folder = ready.states["kerala"].invoice_pdf_dir
    assert "no sales invoice PDF found" in status(ready, K1)
    write_invoice(folder / "a.pdf", name="Someone Else", terms="FULL PAYMENT", serial="OTHER1")
    invoice._memo.clear()
    s = status(ready, K1)
    assert "name on invoice is 'Someone Else'" in s and "do not mention a loan" not in s
    assert f"inverter serial(s) not on the invoice: INV{K1[-6:]}" in s


def test_loan_in_the_sheet_is_enough(ready):
    """19 Nov 2026: payment terms without the word LOAN do not stop the invoice of a loan customer."""
    write_invoice(ready.states["kerala"].invoice_pdf_dir / "a.pdf", terms="2000 ADVANCE PAID")
    invoice._memo.clear()
    res = generate.run_batch(ready, "kerala", [K1], ["sales_invoice"], pdf_maker=FakePdf())[0]
    assert res.created and res.created[0].endswith(f"{K1}-Sales Invoice.pdf"), (res.not_made, res.problems)


def test_two_different_invoices_stop(ready):
    folder = ready.states["kerala"].invoice_pdf_dir
    write_invoice(folder / "a.pdf")
    write_invoice(folder / "b.pdf", inv="KMNRE/26-27/0002")
    assert "more than one invoice" in status(ready, K1)


def test_exactly_one_signature_image(ready):
    write_invoice(ready.states["kerala"].invoice_pdf_dir / "a.pdf")
    Image.new("RGB", (10, 10)).save(ready.signature_dir / "old.jpg")
    invoice._memo.clear()
    assert "more than one image in the signature folder" in status(ready, K1)
    for p in ready.signature_dir.iterdir():
        p.unlink()
    assert "no signature image" in status(ready, K1)
