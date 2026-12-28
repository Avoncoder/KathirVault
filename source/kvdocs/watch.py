"""Fingerprints of the files the tool reads, so the window can refresh by itself when something
changes (no need to close and reopen). Only names, sizes and times are read, never contents.

data_fp   one state's customer data: sheet, EB PDFs, sales invoices, geotag photos, output folders,
          and the record of documents made
config_fp the tool's settings: catalog, state rules, templates, SLD / datasheet / BIS / fixed PDFs,
          and the signature image (saved import mappings are left out)
"""
import os
from pathlib import Path


def _stat(path):
    try:
        st = os.stat(path)
        return (st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def folder_fp(folder, depth=1, skip=()) -> tuple:
    """(relative path, size, time) of every entry down to `depth` levels."""
    out = []
    if not folder:
        return ()
    base = Path(folder)

    def walk(p, level):
        try:
            entries = sorted(os.scandir(p), key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            if e.name in skip or e.name.startswith("~$"):        # Excel's lock files
                continue
            rel = os.path.relpath(e.path, base)
            if e.is_dir():               # a folder's own time is updated late by Windows: use what is inside
                out.append((rel, "dir"))
                if level < depth:
                    walk(e.path, level + 1)
                continue
            try:
                st = e.stat()
            except OSError:
                continue
            out.append((rel, st.st_size, st.st_mtime_ns))
    walk(base, 1)
    return tuple(out)


def data_fp(state) -> tuple:
    return (_stat(state.sheet_path()),
            folder_fp(state.eb_pdf_dir), folder_fp(state.invoice_pdf_dir),
            folder_fp(state.geotag_dir, depth=2), folder_fp(state.output_dir, depth=2),
            _stat(Path(state.data_dir) / "documents_created.csv"),
            _stat(Path(state.data_dir) / "exceptions.csv"))


def config_fp(cfg) -> tuple:
    root = Path(cfg.root)
    return (folder_fp(root / "config", depth=6, skip=("mappings",)),
            folder_fp(cfg.signature_dir))
