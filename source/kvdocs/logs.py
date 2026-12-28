"""Per-state log file with sensitive values masked.

Names are written as initials, and any long number or serial-like token
(consumer numbers, phone numbers, panel serials) keeps only its last 4 characters.
"""
import getpass
import re
from pathlib import Path

from .store import now_text

_LONG_TOKEN = re.compile(r"\b(?=[A-Za-z0-9]*\d{4})[A-Za-z0-9]{8,}\b")


def mask_token(s: str) -> str:
    s = str(s)
    return "*" * max(len(s) - 4, 0) + s[-4:]


def mask_name(name: str) -> str:
    return " ".join(w[0] + "." for w in str(name).split() if w) or "?"


def scrub(text: str) -> str:
    return _LONG_TOKEN.sub(lambda m: mask_token(m.group(0)), text)


def who(consumer_no, name="") -> str:
    return f"{mask_name(name)} [{mask_token(consumer_no)}]" if name else f"[{mask_token(consumer_no)}]"


class StateLog:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "log.txt"

    def write(self, message: str):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = f"{now_text()}  {getpass.getuser()}  {scrub(message)}\n"
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line)
