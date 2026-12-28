"""Shared settings folder: the same templates, library files, rules, mappings and signature on every laptop.

Off until "shared_settings" in config\\app.json names a folder (a shared drive, a synced cloud folder ...).
The tool never guesses this folder.

What is shared (both ways):
  config\\fields.json, config\\states\\ (rules, catalogs, Word templates, SLD / datasheet / BIS / fixed PDFs),
  config\\mappings\\ (CRM and Zoho column mappings), config\\zoho_fields.json (which Zoho fields to read),
  signature\\ (the invoice signature image).
Never shared: config\\app.json (this laptop's folders and choices) and config\\zoho_config.json (the Zoho login).

How it works: every laptop keeps working on its OWN copy (fast, and it keeps working when the drive is not
connected). At start and then every minute the copy is compared with the shared folder:
  - a file changed or added on this laptop  -> copied to the shared folder (so it reaches every laptop)
  - a file changed or added in the shared folder -> copied to this laptop
  - a file removed on one side -> removed on the other (kept in a "removed" folder, never deleted)
  - the same file changed on both sides -> the shared one wins; this laptop's version is kept in
    data\\settings_conflicts so nothing is lost
A small record (data\\shared_settings_sync.json) remembers what both sides looked like after the last sync;
that is how "changed here" is told from "changed there".

Safety:
  - one laptop syncs at a time (a lock file in the shared folder, the same lock the customer sheet uses)
  - files are copied to a temporary name first, then swapped in: nobody ever reads half a file
  - the first time a laptop joins a folder that already has settings, the shared settings win; this
    laptop's own differing or extra files are kept in data\\settings_removed\\<time> first-join
  - if a run would remove many files at once (an emptied or wrongly chosen folder), nothing is done and
    the reason is shown
  - catalogs and rules (.json) are copied last, so a new document's PDF or template is there before its entry
"""
import datetime as dt
import hashlib
import json
import os
import shutil
import threading
import time
from pathlib import Path

CONFIG_ITEMS = ["fields.json", "states", "mappings", "zoho_fields.json"]     # inside config\
NEVER = {"app.json", "zoho_config.json", "desktop.ini", "thumbs.db"}          # lower case
SKIP_SUFFIXES = (".tmp", ".lock", ".sync-tmp")
RECORD_NAME = "shared_settings_sync.json"
INTERVAL_S = 60
MASS_REMOVE_MIN = 5            # more than this many removals in one run ...
MASS_REMOVE_SHARE = 0.5        # ... and more than half of all files: stop and say why


def _skip(name: str) -> bool:
    low = name.lower()
    return low in NEVER or low.startswith("~$") or low.endswith(SKIP_SUFFIXES) or low.startswith(".~")


def _stat(p: Path):
    try:
        st = p.stat()
        return [st.st_size, st.st_mtime_ns]       # compared only with the same side's own earlier value
    except OSError:
        return None


def _sha1(p: Path) -> str:
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _copy(src: Path, dst: Path):
    """Copy to a temporary name next to the target, then swap it in (keeps the file's time)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name("." + dst.name + ".sync-tmp")
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def _set_aside(src: Path, folder: Path, key: str):
    """Moves a file out of the way into folder\\<key> (never deletes)."""
    dst = folder / Path(*key.split("/"))
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst = dst.with_name(f"{dst.stem}-{int(time.time() * 1000)}{dst.suffix}")
    shutil.move(str(src), str(dst))


class SettingsSync:
    """Two-way copy between this tool's settings and one shared folder."""

    def __init__(self, root, shared, signature_dir=None):
        self.root = Path(root)
        self.shared = Path(shared) if shared else None
        self.signature_dir = Path(signature_dir) if signature_dir else self.root / "signature"
        self.record_file = self.root / "data" / RECORD_NAME
        self.laptop = os.environ.get("COMPUTERNAME", "this laptop")
        try:
            import getpass
            self.user = getpass.getuser()          # the Windows sign-in of whoever uses this laptop
        except Exception:  # noqa
            self.user = "unknown user"
        self.last = {"on": bool(shared), "folder": str(shared or ""), "when": "", "ok": None,
                     "sent": [], "received": [], "removed": [], "conflicts": [], "error": "", "kept_aside": ""}

    # ---- where things are
    def _sides(self):
        """(key prefix, local folder, shared folder, only these top-level names or None)."""
        return [("config", self.root / "config", self.shared / "config", CONFIG_ITEMS),
                ("signature", self.signature_dir, self.shared / "signature", None)]

    def _path(self, key, side):
        prefix, rest = key.split("/", 1)
        for p, local, shared, _ in self._sides():
            if p == prefix:
                return (local if side == "l" else shared) / Path(*rest.split("/"))
        raise KeyError(key)

    def _scan(self, side) -> dict:
        out = {}
        for prefix, local, shared, only in self._sides():
            base = local if side == "l" else shared
            if not base.is_dir():
                continue
            tops = [base / n for n in only] if only else [base]
            for top in tops:
                files = [top] if top.is_file() else (sorted(top.rglob("*")) if top.is_dir() else [])
                for f in files:
                    if not f.is_file() or any(_skip(part) for part in f.relative_to(base).parts):
                        continue
                    st = _stat(f)
                    if st:
                        out[prefix + "/" + f.relative_to(base).as_posix()] = st
        return out

    # ---- the record of the last sync
    def _load_record(self):
        try:
            data = json.loads(self.record_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if data.get("folder") != str(self.shared):        # another shared folder: start again (first join)
            return None
        return data.get("files", {})

    def _save_record(self, files):
        self.record_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.record_file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"folder": str(self.shared), "files": files}, indent=0), encoding="utf-8")
        tmp.replace(self.record_file)

    def _same(self, key) -> bool:
        a, b = self._path(key, "l"), self._path(key, "s")
        return a.stat().st_size == b.stat().st_size and _sha1(a) == _sha1(b)

    # ---- one run
    def problem(self) -> str:
        """Why syncing is not possible right now ('' = it is)."""
        if not self.shared:
            return "off: no shared settings folder chosen (shared_settings in config\\app.json)"
        try:
            here = {self.root.resolve(), (self.root / "config").resolve()}
            if self.shared.resolve() in here:
                return "the shared settings folder must be a different folder from this tool's own folder"
        except OSError:
            pass
        if not self.shared.is_dir():
            return f"shared settings folder not reachable: {self.shared}"
        return ""

    def run(self) -> dict:
        from .store import StoreError, write_lock
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        res = {"on": bool(self.shared), "folder": str(self.shared or ""), "when": dt.datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
               "ok": False, "sent": [], "received": [], "removed": [], "conflicts": [], "error": "", "kept_aside": ""}
        why = self.problem()
        if why:
            res["error"] = why
            self.last = res
            return res
        try:
            with write_lock(self.shared / "settings"):           # the lock file: <shared>\settings.lock
                self._run(res, stamp)
            res["ok"] = not res["error"]
        except StoreError as e:
            res["error"] = f"another laptop is syncing settings right now; trying again later ({e})"
        except Exception as e:  # noqa  a sync problem must never stop the tool
            res["error"] = f"settings sync stopped: {type(e).__name__}: {e}"
        self.last = res
        return res

    def _run(self, res, stamp):
        local, shared, record = self._scan("l"), self._scan("s"), self._load_record()
        conflicts_dir = self.root / "data" / "settings_conflicts" / stamp
        removed_here = self.root / "data" / "settings_removed" / stamp
        removed_there = self.shared / "_removed" / f"{stamp} {self.laptop}"
        plan = []                       # (action, key): push, pull, del_local, del_shared, record, keep_local
        if record is None and shared and not ("config/fields.json" in shared
                                              and any(k.startswith("config/states/") for k in shared)):
            res["error"] = (f"not synced: {self.shared} has files but no complete settings (config\\fields.json and "
                            f"config\\states). Choose an empty folder, or the folder another laptop already uses.")
            return
        if record is None and not shared:
            plan = [("push", k) for k in local]                                   # first laptop: fills the folder
        elif record is None:                                                       # joining: the shared folder wins
            removed_here = self.root / "data" / "settings_removed" / f"{stamp} first-join"
            for k in sorted(set(local) | set(shared)):
                if k in local and k in shared:
                    plan.append(("record", k) if self._same(k) else ("pull_keep", k))
                elif k in shared:
                    plan.append(("pull", k))
                else:
                    plan.append(("del_local", k))
        else:
            for k in sorted(set(local) | set(shared) | set(record)):
                L, S, M = local.get(k), shared.get(k), record.get(k)
                if M is None:                                                      # new on one or both sides
                    if L and S:
                        plan.append(("record", k) if self._same(k) else ("pull_keep", k))
                    elif L:
                        plan.append(("push", k))
                    elif S:
                        plan.append(("pull", k))
                    continue
                lch, sch = L != M.get("l"), S != M.get("s")
                if not lch and not sch:
                    continue
                if lch and not sch:
                    plan.append(("push", k) if L else ("del_shared", k))
                elif sch and not lch:
                    plan.append(("pull", k) if S else ("del_local", k))
                elif L and S:                                                      # changed on both sides
                    plan.append(("record", k) if self._same(k) else ("pull_keep", k))
                elif L:                                                            # removed there, changed here
                    plan.append(("push", k))
                elif S:                                                            # removed here, changed there
                    plan.append(("pull", k))
                else:
                    plan.append(("forget", k))

        # an emptied or wrongly chosen folder must not remove a laptop's settings (or the other way round)
        total = max(len(record or {}), len(local), 1)
        for act, where in (("del_local", "this laptop"), ("del_shared", "the shared folder")):
            n = sum(1 for a, _ in plan if a == act)
            if record is not None and n > MASS_REMOVE_MIN and n > total * MASS_REMOVE_SHARE:
                res["error"] = (f"not synced: {n} of {total} settings files would be removed from {where} at once. "
                                f"Check that the shared settings folder is the right one and is complete.")
                return

        # files first, catalogs and rules (.json) last
        plan.sort(key=lambda x: (x[1].endswith(".json"), x[1]))
        new_record = dict(record or {})
        for act, k in plan:
            lp, sp = self._path(k, "l"), self._path(k, "s")
            try:
                if act == "push":
                    _copy(lp, sp)
                    res["sent"].append(k)
                elif act in ("pull", "pull_keep"):
                    if act == "pull_keep" and lp.exists():
                        if record is None:
                            _set_aside(lp, removed_here, k)
                            res["kept_aside"] = str(removed_here)
                        else:
                            _set_aside(lp, conflicts_dir, k)
                            res["conflicts"].append(k)
                    _copy(sp, lp)
                    res["received"].append(k)
                elif act == "del_local":
                    _set_aside(lp, removed_here, k)
                    if record is None:
                        res["kept_aside"] = str(removed_here)
                    else:
                        res["removed"].append(k)
                elif act == "del_shared":
                    _set_aside(sp, removed_there, k)
                    res["removed"].append(k)
            except OSError as e:          # e.g. a template open in Word: tried again at the next run
                res.setdefault("busy", []).append(f"{k}: {e.strerror or e}")
                continue
            ls, ss = _stat(lp), _stat(sp)
            if ls and ss:
                new_record[k] = {"l": ls, "s": ss}
            else:
                new_record.pop(k, None)
        if record is None:                   # first run: remember every file that is now the same on both sides
            for k in set(self._scan("l")) & set(self._scan("s")):
                if k not in new_record:
                    new_record[k] = {"l": _stat(self._path(k, "l")), "s": _stat(self._path(k, "s"))}
        self._save_record(new_record)
        self._log(res)

    def _log(self, res):
        """One line per run in the shared folder: who (Windows user, laptop) sent or removed what (file names only)."""
        if not (res["sent"] or res["removed"]):
            return
        try:
            line = (f"{res['when']}  user {self.user}  laptop {self.laptop}  sent: {', '.join(res['sent']) or '-'}"
                    f"  removed: {', '.join(res['removed']) or '-'}\n")
            with open(self.shared / "settings_changes.log", "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass

    def changes(self, n=15) -> list:
        """The last n lines of settings_changes.log, newest first (for the Settings page)."""
        try:
            lines = (self.shared / "settings_changes.log").read_text(encoding="utf-8").splitlines()
        except (OSError, TypeError):
            return []
        return [x for x in reversed(lines) if x.strip()][:n]


class Runner:
    """Runs SettingsSync at start and then every minute in the background. paused(): True while documents
    are being made, so a template never changes in the middle of a run."""

    def __init__(self, sync: SettingsSync, paused=lambda: False, interval=INTERVAL_S):
        self.sync, self.paused, self.interval = sync, paused, interval
        self._wake = threading.Event()
        self._lock = threading.Lock()
        self._stop = False
        self._thread = None

    def start(self):
        if self.sync.shared and self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True, name="settings-sync")
            self._thread.start()
        return self

    def _loop(self):
        while not self._stop:
            if not self.paused():
                self.run_now()
            self._wake.wait(self.interval)
            self._wake.clear()

    def run_now(self) -> dict:
        with self._lock:
            return self.sync.run()

    def soon(self):
        """Something was saved here (rules, template, signature): sync without waiting a minute."""
        self._wake.set()

    def stop(self):
        self._stop = True
        self._wake.set()


def from_config(cfg) -> SettingsSync:
    return SettingsSync(cfg.root, cfg.shared_settings, cfg.signature_dir)
