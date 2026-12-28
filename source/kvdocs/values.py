"""Reading and formatting single values from a CRM export.

Rules: never invent a value. If something cannot be read with certainty,
raise Unclear so the caller can stop and tell staff why.
"""
import datetime as dt
import re


class Unclear(ValueError):
    pass


def clean_text(v) -> str:
    """Cell value -> trimmed single-line text. Whole floats lose their '.0'."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, dt.datetime):
        if v.time() == dt.time(0, 0):
            return v.strftime("%d-%m-%Y")
        return v.strftime("%d-%m-%Y %H:%M")
    if isinstance(v, dt.date):
        return v.strftime("%d-%m-%Y")
    s = str(v).replace(" ", " ")
    return re.sub(r"\s+", " ", s).strip()


def consumer_no(v) -> str:
    """Key of a customer. Raises Unclear if digits were lost (e.g. 1.14556E+12)."""
    if isinstance(v, float):
        if not v.is_integer():
            raise Unclear(f"consumer number is not a whole number: {v!r}")
        v = int(v)
    s = clean_text(v)
    if re.fullmatch(r"\d+\.0+", s):
        s = s.split(".")[0]
    if re.fullmatch(r"[\d.]+[eE][+-]?\d+", s):
        raise Unclear(f"consumer number is in scientific notation, digits are lost: {s}")
    return re.sub(r"\s+", "", s)


_NUMBER = re.compile(r"(\d+(?:\.\d+)?)\s*(kw|kwp|w|wp|watts?|v|volts?|kva|kv)?\.?", re.I)


def number(v):
    """'3.24', '3.24 kW', 540, '540Wp' -> float. Empty -> None. Anything else -> Unclear."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        raise Unclear(f"not a number: {v!r}")
    if isinstance(v, (int, float)):
        return float(v)
    s = clean_text(v).replace(",", "")
    if not s:
        return None
    m = _NUMBER.fullmatch(s)
    if not m:
        raise Unclear(f"not a number: {s!r}")
    return float(m.group(1))


_WATT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:wp|w|watts?)?\.?", re.I)


def watts_list(v) -> list:
    """Watts per panel, one or several (state.json "several_watts", Tamil Nadu, 24 Dec 2026):
    '610', '610Wp', '610/615/620', '610 Wp, 615 wp' -> [610.0, 615.0, ...]. Empty -> [].
    Anything else (e.g. '610/abc') -> Unclear. The text is printed as typed; this is only for checks."""
    if v is None or v == "":
        return []
    if isinstance(v, bool):
        raise Unclear(f"not a number: {v!r}")
    if isinstance(v, (int, float)):
        return [float(v)]
    s = clean_text(v)
    parts = [p.strip() for p in re.split(r"[/,]", s)]
    if not s or any(not p for p in parts):
        raise Unclear(f"watts not understood: {s!r} (write e.g. 610/615/620)")
    out = []
    for p in parts:
        m = _WATT.fullmatch(p)
        if not m:
            raise Unclear(f"watts not understood: {s!r} (write e.g. 610/615/620)")
        out.append(float(m.group(1)))
    return out


def fmt_number(x: float) -> str:
    if x is None:
        return ""
    if float(x).is_integer():
        return str(int(x))
    return f"{x:.3f}".rstrip("0").rstrip(".")


_DATE_FORMATS = ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d",
                 "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y", "%d %B %Y", "%d-%b-%y",
                 "%d-%m-%y", "%d/%m/%y")


def date(v):
    """Day-first dates (Indian convention) or real Excel dates. Empty -> None."""
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    s = clean_text(v)
    if not s:
        return None
    s = re.sub(r"[ T]00:00(:00)?(\.0+)?$", "", s)
    for fmt in _DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise Unclear(f"not a date: {s!r}")


def fmt_date(d) -> str:
    return d.strftime("%d-%m-%Y") if d else ""


_LAT = re.compile(r"(-?\d{1,2}\.\d{4,})\s*°?\s*([NS])?", re.I)


def latitude(v):
    """'10.0159', '10.0159 N', 10.0159 -> float. Empty -> None."""
    s = clean_text(v)
    if not s:
        return None
    m = _LAT.fullmatch(s)
    if not m:
        raise Unclear(f"not a latitude (expected e.g. 10.0159): {s!r}")
    lat = float(m.group(1))
    return -abs(lat) if (m.group(2) or "").upper() == "S" else lat


def fmt_latitude(x) -> str:
    return f"{x:.4f}" if x is not None else ""


def serials(cells) -> list:
    """One or more cells, each holding one or many serials separated by
    commas, semicolons, pipes, spaces or new lines."""
    out = []
    for v in cells:
        if v is None:
            continue
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        for part in re.split(r"[,;|\s]+", str(v)):
            part = part.strip().upper()
            if part:
                out.append(part)
    return out


_INVERTER = re.compile(r"([A-Z0-9]+)\s*(?:[-:(]?\s*(\d+(?:\.\d+)?)\s*KW\)?)?", re.I)


def inverters(s: str) -> list:
    """'SN1 -2kw, SN2 - 1kw' -> [(serial, kW or None)]. Without any 'kw' the text
    is read as plain serials. An entry that cannot be read -> Unclear."""
    s = clean_text(s)
    if not s:
        return []
    if "KW" not in s.upper():
        return [(x, None) for x in serials([s])]
    out = []
    for part in re.split(r"[,;|\n]+", s):
        part = part.strip()
        if not part:
            continue
        m = _INVERTER.fullmatch(part)
        if not m:
            raise Unclear(f"inverter entry not understood (expected e.g. SN123 - 2kw): {part!r}")
        out.append((m.group(1).upper(), float(m.group(2)) if m.group(2) else None))
    return out


def split_serial_text(s: str) -> list:
    return serials([s]) if s else []


def safe_filename(name: str) -> str:
    """Windows-safe file or folder name."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name)
    s = re.sub(r"\s+", " ", s).strip().rstrip(". ")
    return s[:120] or "unnamed"
