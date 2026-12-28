"""Saved column mappings. One profile per export layout (e.g. 'GrowSmart'),
so moving to another CRM only needs a new profile, never code."""
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Profile:
    name: str
    columns: dict = field(default_factory=dict)       # our field id -> [export column, ...]
    state_values: dict = field(default_factory=dict)  # export state value (lower case) -> state id or ""
    known_headers: list = field(default_factory=list)
    sheet: str = None
    header_row: int = 1


def _file(mapping_dir: Path, name: str) -> Path:
    return Path(mapping_dir) / (re.sub(r"[^\w\- ]", "_", name).strip() + ".json")


def load_profiles(mapping_dir: Path) -> dict:
    out = {}
    for p in sorted(Path(mapping_dir).glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            out[data["name"]] = Profile(**data)
        except (ValueError, KeyError, TypeError):
            continue
    return out


def save_profile(mapping_dir: Path, profile: Profile):
    Path(mapping_dir).mkdir(parents=True, exist_ok=True)
    path = _file(mapping_dir, profile.name)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(profile), indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def layout_problems(profile: Profile, headers: list, fields) -> list:
    """Why the saved mapping cannot be used as it is for this export.
    Empty list = same layout, safe to reuse without asking."""
    problems = []
    hs = set(headers)
    for fid, cols in profile.columns.items():
        missing = [c for c in cols if c not in hs]
        if missing:
            problems.append(f"column(s) no longer in the export for '{fid}': {', '.join(missing)}")
    for f in fields:
        if f.import_required and not profile.columns.get(f.id):
            problems.append(f"'{f.label}' is not mapped")
    added = [h for h in headers if h not in profile.known_headers]
    removed = [h for h in profile.known_headers if h not in hs]
    if added:
        problems.append("new columns in the export: " + ", ".join(added))
    if removed:
        problems.append("columns gone from the export: " + ", ".join(removed))
    return problems


def resolve_state(raw: str, profile: Profile, states: dict):
    """Export state value -> state id, or None (unassigned). Saved answers first,
    then each state's aliases. Never a fuzzy guess."""
    key = (raw or "").strip().lower()
    if not key:
        return None
    if key in profile.state_values:
        return profile.state_values[key] or None
    for sid, st in states.items():
        if key == sid.replace("_", " ") or key in st.aliases or key == st.label.lower():
            return sid
    return None
