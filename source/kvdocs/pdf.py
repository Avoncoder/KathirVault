"""DOCX -> PDF. Microsoft Word first (its own hidden instance, so staff's open
Word windows are not touched), LibreOffice if Word is not available or fails."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


class ConversionError(Exception):
    pass


class WordConverter:
    name = "Word"

    def __init__(self):
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        self._pythoncom = pythoncom
        self.app = win32com.client.DispatchEx("Word.Application")
        self.app.Visible = False
        self.app.DisplayAlerts = 0

    def convert(self, docx: Path, pdf: Path):
        doc = self.app.Documents.Open(str(Path(docx).resolve()), ConfirmConversions=False,
                                      ReadOnly=False, AddToRecentFiles=False, Visible=False)
        try:
            doc.ExportAsFixedFormat(str(Path(pdf).resolve()), 17)   # 17 = PDF
        finally:
            doc.Close(SaveChanges=0)

    def close(self):
        try:
            self.app.Quit(SaveChanges=0)
        finally:
            self._pythoncom.CoUninitialize()


def find_soffice():
    for p in [shutil.which("soffice"),
              r"C:\Program Files\LibreOffice\program\soffice.exe",
              r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"]:
        if p and Path(p).is_file():
            return p
    return None


class LibreOfficeConverter:
    name = "LibreOffice"

    def __init__(self):
        self.exe = find_soffice()
        if not self.exe:
            raise ConversionError("LibreOffice is not installed")

    def convert(self, docx: Path, pdf: Path):
        with tempfile.TemporaryDirectory() as out:
            r = subprocess.run([self.exe, "--headless", "--convert-to", "pdf", "--outdir", out, str(docx)],
                               capture_output=True, timeout=180)
            made = Path(out) / (Path(docx).stem + ".pdf")
            if r.returncode != 0 or not made.exists():
                raise ConversionError(f"LibreOffice could not convert {Path(docx).name}")
            shutil.move(str(made), str(pdf))

    def close(self):
        pass


class PdfMaker:
    """Opened once per batch. Tries each engine in order for every document."""

    def __init__(self, engines=("word", "libreoffice")):
        self.engines = list(engines)
        self._open = {}
        self.notes = []

    def _get(self, name):
        if name not in self._open:
            try:
                self._open[name] = {"word": WordConverter, "libreoffice": LibreOfficeConverter}[name]()
            except Exception as e:
                self._open[name] = None
                self.notes.append(f"{name} not available: {e}")
        return self._open[name]

    def convert(self, docx: Path, pdf: Path) -> str:
        errors = []
        for name in self.engines:
            conv = self._get(name)
            if conv is None:
                continue
            try:
                conv.convert(docx, pdf)
                if Path(pdf).exists() and os.path.getsize(pdf) > 0:
                    return conv.name
                errors.append(f"{conv.name}: no PDF produced")
            except Exception as e:
                errors.append(f"{conv.name}: {e}")
        raise ConversionError("PDF not made. " + ("; ".join(errors + self.notes) or "no PDF engine available"))

    def close(self):
        for conv in self._open.values():
            if conv:
                try:
                    conv.close()
                except Exception:
                    pass
        self._open.clear()
