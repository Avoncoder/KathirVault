"""Entry point for KathirVault.exe (see build_exe.bat).

KathirVault.exe                      the window (HTML look, kvdocs/webui; engine in kvdocs)
KathirVault.exe --classic            the earlier Tkinter window (kept as a backup)
KathirVault.exe --import             the CRM import wizard on its own (opened from the Import page)
KathirVault.exe --zoho               read from Zoho, then the same wizard
KathirVault.exe --selftest <consumer no> [document id ...]
    makes those documents (default: wcr) for one customer without opening the window and writes
    the result to selftest.txt next to the exe: a quick check that the .exe works on this laptop.
"""
import sys


def selftest(args):
    from pathlib import Path
    from kvdocs import generate
    from kvdocs.config import APP_ROOT, AppConfig
    out = Path(APP_ROOT) / "selftest.txt"
    try:
        cfg = AppConfig()
        sid = next(iter(cfg.states))
        cno, docs = args[0], args[1:] or ["wcr"]
        r = generate.run_batch(cfg, sid, [cno], docs, True)[0]
        out.write_text(f"ok={r.ok}\ncreated={r.created}\ncopied={r.copied}\nproblems={r.problems}\n"
                       f"not_made={r.not_made}\n", encoding="utf-8")
    except Exception:
        import traceback
        out.write_text("ERROR\n" + traceback.format_exc(), encoding="utf-8")


def import_window(zoho_first=False):
    """The Tkinter import wizard on its own: the main window notices the changed sheet by itself."""
    import json
    import tkinter as tk
    from tkinter import messagebox
    import ttkbootstrap as tb
    from kvdocs import gui, zoho
    from kvdocs.config import AppConfig
    cfg = AppConfig()
    try:
        mode = json.loads((cfg.root / "data" / "ui_settings.json").read_text(encoding="utf-8")).get("mode")
    except Exception:
        mode = "light"
    host = tb.Window(themename=gui.THEMES.get(mode, gui.THEMES["light"]))
    host.withdraw()
    host.cfg = cfg
    host.refresh_all = lambda: None
    source = None
    if zoho_first:
        conf, text = zoho.load_config(cfg)
        if not conf:
            messagebox.showinfo("Sync Zoho", text + "\n\nTo turn it on, copy config\\zoho_config.example.json to "
                                "config\\zoho_config.json and fill it in (the file explains how).")
            host.destroy()
            return
        try:
            headers, rows = zoho.fetch(conf)
            try:
                zoho.download_invoices(cfg, conf)
            except Exception:
                pass                                   # invoices are extra; never block the customer sync
            source = ("Zoho", headers, rows)
        except Exception as e:
            messagebox.showerror("Sync Zoho", str(e))
            host.destroy()
            return
    w = gui.ImportWizard(host, source=source)
    if not w.winfo_exists():
        host.destroy()
        return
    w.tk.call("wm", "transient", w._w, "")             # a normal window, not tied to the hidden host
    w.deiconify()
    w.lift()
    w.focus_force()
    host.wait_window(w)
    host.destroy()


def web_window():
    import webview
    from pathlib import Path
    from kvdocs.webapi import Api
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    api = Api()
    import importlib.util
    merged = importlib.util.find_spec("kvdocs.applications") is not None     # KathirVaultSolar: with Applications
    title = "KathirVault Solar - Applications and Customer Documents" if merged else "KathirVault - Customer Documents"
    window = webview.create_window(title, str(base / "kvdocs" / "webui" / "index.html"),
                                   js_api=api, width=1400, height=860, min_size=(1100, 680), maximized=True)
    api._window = window

    def navy_title_bar():
        try:
            import ctypes
            hwnd = window.native.Handle.ToInt32()

            def colour(h):
                return ctypes.c_int(int(h[1:3], 16) | int(h[3:5], 16) << 8 | int(h[5:7], 16) << 16)
            for attr, value in ((35, colour("#0C2F5A")), (36, colour("#FFFFFF")), (34, colour("#0C2F5A"))):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
        except Exception:
            pass
    window.events.shown += navy_title_bar
    # Each start serves the page on its own free port. A fixed port let a second KathirVault tool (or a second copy)
    # show the page of the one opened first.
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    webview.start(private_mode=False, storage_path=str(Path(api._root) / "data" / "webview"), http_port=port)


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) > 1 and args[0] == "--selftest":
        selftest(args[1:])
    elif args[:1] == ["--import"]:
        import_window()
    elif args[:1] == ["--zoho"]:
        import_window(zoho_first=True)
    elif args[:1] == ["--classic"]:
        from kvdocs.gui import main
        main()
    else:
        web_window()
