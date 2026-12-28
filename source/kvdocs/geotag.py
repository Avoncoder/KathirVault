"""Geotag PDF (loan customers): the staff's geotag photos of the panels and the
inverter, merged into one PDF, one photo per A4 page.

Photos are kept in the state's Geotag folder, one subfolder per customer whose
name contains the consumer number (e.g. "1000000000001" or "A_KUMAR_1000000000001").
Every photo in that subfolder is used, in file-name order; one photo is enough. The tool
does not look at what a photo shows: staff put only the geotag photos there.
"""
from pathlib import Path

IMAGE_TYPES = {".jpg", ".jpeg", ".png"}
A4 = (595, 842)          # points
MARGIN = 20


def find(folder, consumer_no) -> tuple:
    """-> ([photo paths], problem text)."""
    if not folder or not Path(folder).is_dir():
        return [], "Geotag folder not chosen or not found (Files > Geotag photos)"
    subs = [p for p in Path(folder).iterdir() if p.is_dir() and consumer_no and consumer_no in p.name]
    if not subs:
        return [], f"no subfolder for consumer {consumer_no} in the Geotag folder"
    if len(subs) > 1:
        return [], "more than one Geotag subfolder for this consumer: " + ", ".join(p.name for p in subs)
    photos = sorted((p for p in subs[0].iterdir() if p.suffix.lower() in IMAGE_TYPES), key=lambda p: p.name.lower())
    if not photos:                    # 19 Nov 2026: one photo is enough (was: at least two)
        return [], (f"Geotag subfolder '{subs[0].name}' has no photos; "
                    "put the geotag photo(s) in it (jpg/png)")
    return photos, ""


def make_pdf(photos, out_pdf):
    """One photo per A4 page, fitted inside the margins, centred, not stretched."""
    import fitz
    from PIL import Image, ImageOps
    import io
    doc = fitz.open()
    for p in photos:
        im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")   # phone photos: keep them upright
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        page = doc.new_page(width=A4[0], height=A4[1])
        page.insert_image(fitz.Rect(MARGIN, MARGIN, A4[0] - MARGIN, A4[1] - MARGIN),
                          stream=buf.getvalue(), keep_proportion=True)
    doc.save(str(out_pdf), garbage=3, deflate=True)
