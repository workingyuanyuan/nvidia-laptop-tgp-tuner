"""tkinter window. Runs unelevated; Apply and Revert start an elevated child (`tgp_tuner.pyw apply|revert`)."""
from __future__ import annotations

import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import __version__, core, winapi
from .i18n import set_language, t
from .nvml import NVML, decode_reasons

STATE_COLORS = {"stock": "#444444", "active": "#1a7f37", "foreign": "#9a6700", "pending-restart": "#0969da",
                "removal-pending": "#0969da", "not-active": "#cf222e", "missing": "#cf222e", "unknown": "#9a6700"}
LIVE_KEYS = ("power", "limit", "defmax", "source", "sm", "mem", "temp", "reasons")


def _autowrap(label):
    """Wrap a label's text at its current width (wraplength is in pixels, which DPI scaling breaks)."""
    label.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(e.width - 4, 100)))
    return label


def _w(v) -> str:
    return "-" if v is None else f"{v:g}"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = core.load_config()
        set_language(self.cfg.get("language") or winapi.ui_language())
        self.tools = core.Tools(self.cfg)
        self.missing = self.tools.missing()
        self.q: queue.Queue = queue.Queue()
        self.nv = NVML.open()
        self.gpu: dict | None = None
        self.handle = None
        self.vbios: str | None = None
        self.stock = core.load_stock()
        self.busy = False
        root.title(f"NVIDIA Laptop TGP Tuner {__version__}")
        self._build()
        if self.missing:
            self.log(t("missing_tools", m="\n".join(self.missing)))
        self._update_stock()
        self.refresh()
        root.after(100, self._pump)
        root.after(500, self._tick)

    # ------------------------------------------------------------ layout
    def _build(self):
        pad = {"padx": 10, "pady": 4}
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        self.v_gpu = tk.StringVar(value="...")
        ttk.Label(top, textvariable=self.v_gpu, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.lbl_state = tk.Label(top, anchor="w", justify="left", font=("Segoe UI", 10, "bold"))
        self.lbl_state.pack(anchor="w", fill="x")
        _autowrap(self.lbl_state)

        live = ttk.LabelFrame(self.root, text=t("live"))
        live.pack(fill="x", **pad)
        self.live = {}
        for i, k in enumerate(LIVE_KEYS):
            r, c = i % 4, i // 4
            ttk.Label(live, text=t(k)).grid(row=r, column=c * 2, sticky="w", padx=(10, 6), pady=1)
            self.live[k] = tk.StringVar(value="-")
            ttk.Label(live, textvariable=self.live[k], width=30).grid(row=r, column=c * 2 + 1, sticky="w")

        st = ttk.LabelFrame(self.root, text=t("stock"))
        st.pack(fill="x", **pad)
        self.v_stock = tk.StringVar()
        stock_lbl = _autowrap(ttk.Label(st, textvariable=self.v_stock, justify="left"))
        stock_lbl.pack(side="left", fill="x", expand=True, padx=10, pady=6)
        self.b_import = ttk.Button(st, text=t("import"), command=self.on_import)
        self.b_import.pack(side="right", padx=10, pady=6)

        tg = ttk.LabelFrame(self.root, text=t("target"))
        tg.pack(fill="x", **pad)
        row = ttk.Frame(tg)
        row.pack(fill="x", padx=10, pady=(6, 2))
        self.v_target = tk.StringVar(value="")
        self.scale = ttk.Scale(row, orient="horizontal", command=self._on_scale)
        self.scale.pack(side="left", fill="x", expand=True)
        self.spin = ttk.Spinbox(row, width=5, textvariable=self.v_target, command=self._on_spin)
        self.spin.pack(side="left", padx=(8, 2))
        self.spin.bind("<KeyRelease>", lambda e: self._on_spin())
        ttk.Label(row, text="W").pack(side="left")
        self.presets = ttk.Frame(tg)
        self.presets.pack(fill="x", padx=10)
        self.v_preview = tk.StringVar()
        ttk.Label(tg, textvariable=self.v_preview, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10, pady=2)
        self.v_note = tk.StringVar()
        note = ttk.Label(tg, textvariable=self.v_note, justify="left", foreground="#555555")
        note.pack(anchor="w", fill="x", padx=10, pady=(0, 4))
        _autowrap(note)
        self.v_ack = tk.BooleanVar()
        self.chk_ack = ttk.Checkbutton(tg, variable=self.v_ack, command=self._update_buttons)

        act = ttk.Frame(self.root)
        act.pack(fill="x", **pad)
        self.b_apply = ttk.Button(act, text=t("apply"), command=self.on_apply)
        self.b_revert = ttk.Button(act, text=t("revert"), command=self.on_revert)
        self.b_restart = ttk.Button(act, text=t("restart"), command=self.on_restart)
        for b in (self.b_apply, self.b_revert, self.b_restart):
            b.pack(side="left", padx=(0, 6))
        self.b_refresh = ttk.Button(act, text=t("refresh"), command=self.refresh)
        self.b_refresh.pack(side="right")

        self.txt = ScrolledText(self.root, height=9, state="disabled", font=("Consolas", 9))
        self.txt.pack(fill="both", expand=True, **pad)

    # ------------------------------------------------------------ helpers
    def log(self, msg: str):
        self.txt.configure(state="normal")
        self.txt.insert("end", msg.rstrip() + "\n")
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def _bg(self, fn, *args):
        def run():
            try:
                fn(*args)
            except Exception as e:  # report every failure in the log, never lose it in a thread
                self.q.put(("error", str(e)))
        threading.Thread(target=run, daemon=True).start()

    def _pump(self):
        try:
            while True:
                kind, *rest = self.q.get_nowait()
                getattr(self, f"_on_{kind.replace('-', '_')}")(*rest)
        except queue.Empty:
            pass
        self.root.after(100, self._pump)

    def _on_log(self, msg):
        self.log(msg)

    def _on_error(self, msg):
        self.busy = False
        self.log("ERROR: " + msg)
        self._update_buttons()

    def _range(self):
        mx = float(self.stock["fields"]["power_max_w"])
        return mx, core.target_cap(mx, self.cfg.get("max_extra_w"))

    def _target(self) -> int | None:
        try:
            return int(float(self.v_target.get()))
        except ValueError:
            return None

    def _tested(self) -> bool:
        return bool(self.gpu) and core.is_tested(self.gpu.get("pci_id"))

    # ------------------------------------------------------------ status
    def refresh(self):
        if self.missing:
            return
        self._bg(self._load_status)

    def _load_status(self):
        gpus = [g for g in self.tools.gpus() if g.get("family") == core.FAMILY] or self.tools.gpus()
        idx = self.cfg.get("gpu")
        gpu = next((g for g in gpus if g["index"] == idx), gpus[0] if gpus else None)
        if gpu is None:
            self.q.put(("status", None, "unknown", t("gpu_none"), None, None))
            return
        code, detail = core.evaluate(gpu, self.tools.verify(gpu["index"]), core.load_state(), winapi.boot_time())
        h = self.nv.handle_for_location(gpu.get("location", "")) if self.nv else None
        vb = self.nv.vbios_version(h) if h else None
        self.q.put(("status", gpu, code, detail, h, vb))

    def _on_status(self, gpu, code, detail, handle, vbios):
        self.gpu, self.handle, self.vbios = gpu, handle, vbios
        if gpu:
            self.v_gpu.set(f"{gpu['name']}  ·  {gpu['pci_id']}  ·  driver {gpu.get('nvidia_driver_version')}"
                           f"  ·  VBIOS {vbios or '?'}")
        else:
            self.v_gpu.set(t("gpu_none"))
        self.lbl_state.configure(text=t("state") + t(f"st_{code}", d=detail),
                                 fg=STATE_COLORS.get(code, "#444444"))
        self._update_stock()

    def _tick(self):
        if self.nv and self.handle:
            try:
                s = self.nv.sample(self.handle)
                self.live["power"].set(f"{s['power_w']:.1f} W" if s["power_w"] is not None else "-")
                self.live["limit"].set(f"{_w(s['limit_w'])} W")
                self.live["defmax"].set(f"{_w(s['default_w'])} / {_w(s['max_w'])} W")
                self.live["sm"].set(f"{_w(s['sm_mhz'])} MHz")
                self.live["mem"].set(f"{_w(s['mem_mhz'])} MHz")
                self.live["temp"].set(f"{_w(s['temp_c'])} °C")
                self.live["reasons"].set(decode_reasons(s["reasons"]))
            except OSError:
                pass
        ac, pct = winapi.power_source()
        src = t("ac") if ac else t("battery", p=pct if pct is not None else "?")
        if ac and pct is not None:
            src += f"  ({t('battery', p=pct)})"
        self.live["source"].set(src)
        self.root.after(1000, self._tick)

    # ------------------------------------------------------------ stock and target
    def _update_stock(self):
        self.stock = core.load_stock()
        for w in self.presets.winfo_children():
            w.destroy()
        if not self.stock:
            self.v_stock.set(t("stock_none"))
            self.v_preview.set("")
        else:
            f = self.stock["fields"]
            self.v_stock.set(t("stock_info", pci=self.stock["pci_device"], ver=", ".join(self.stock["versions"]),
                               mx=_w(f["power_max_w"]), df=_w(f["power_default_w"]),
                               base=_w(f["notebook_base_tgp_w"])))
            lo, hi = self._range()
            self.scale.configure(from_=lo, to=hi)
            self.spin.configure(from_=lo, to=hi, increment=1)
            if self._target() is None:
                st = core.load_state()
                want = st.get("target") if st.get("action") == "apply" else lo + 10
                self._set_target(want)
            for label, v in ((t("preset_stock"), lo), ("+10 W", lo + 10), ("+20 W", lo + 20), ("+30 W", lo + 30)):
                if v <= hi:
                    ttk.Button(self.presets, text=label, width=8,
                               command=lambda v=v: self._set_target(v)).pack(side="left", padx=(0, 4))
        tested = self._tested()
        if self.gpu and tested:
            self.v_note.set(t("tested_note", name=core.TESTED_PCI_IDS[self.gpu["pci_id"]]))
        else:
            self.v_note.set("")
        if self.gpu and not tested:
            self.chk_ack.configure(text=t("untested", pci=self.gpu.get("pci_id")))
            self.chk_ack.pack(anchor="w", padx=10, pady=(0, 6))
        else:
            self.chk_ack.pack_forget()
        self._update_preview()

    def _set_target(self, v):
        lo, hi = self._range()
        v = int(min(max(float(v), lo), hi))
        self.v_target.set(str(v))
        self.scale.set(v)
        self._update_preview()

    def _on_scale(self, val):
        self.v_target.set(str(int(round(float(val)))))
        self._update_preview()

    def _on_spin(self):
        v = self._target()
        if v is not None and self.stock:
            lo, hi = self._range()
            if lo <= v <= hi:
                self.scale.set(v)
        self._update_preview()

    def _update_preview(self):
        v = self._target()
        if self.stock and v is not None:
            p = core.plan(self.stock["fields"], v)
            self.v_preview.set(t("preview", mx=_w(p["power_max_w"]), df=_w(p["power_default_w"]),
                                 base=_w(p["notebook_base_tgp_w"])))
        self._update_buttons()

    def _update_buttons(self):
        ready = not self.busy and not self.missing and self.gpu is not None
        v = self._target()
        in_range = bool(self.stock) and v is not None and self._range()[0] < v <= self._range()[1]
        ack = self._tested() or self.v_ack.get()
        stored = bool(self.gpu and (self.gpu.get("override") or {}).get("vbios"))

        def en(b, on):
            b.state(["!disabled"] if on else ["disabled"])
        en(self.b_apply, ready and in_range and ack)
        en(self.b_revert, ready and stored)
        en(self.b_import, not self.busy and not self.missing)
        en(self.b_refresh, not self.busy)

    def on_import(self):
        path = filedialog.askopenfilename(filetypes=[(t("filetypes"), "*.rom *.bin"), ("*", "*.*")])
        if not path:
            return
        self.busy = True
        self._update_buttons()

        def work():
            core.import_stock(self.tools, Path(path), self.gpu, self.vbios, lambda m: self.q.put(("log", m)))
            self.q.put(("imported",))
        self._bg(work)

    def _on_imported(self):
        self.busy = False
        self.v_target.set("")
        self._update_stock()

    # ------------------------------------------------------------ elevated actions
    def on_apply(self):
        v = self._target()
        p = core.plan(self.stock["fields"], v)
        f = self.stock["fields"]
        lines = "\n".join(f"{k}: {_w(f[k])} -> {_w(p[k])} W" for k in core.FIELDS)
        if not messagebox.askyesno(t("apply"), t("confirm_apply", t=v, plan=lines)):
            return
        args = ["apply", "--target", str(v), "--gpu", str(self.gpu["index"])]
        if not self._tested():
            args.append("--ack-untested")
        self._run_worker("apply", args)

    def on_revert(self):
        if messagebox.askyesno(t("revert"), t("confirm_revert")):
            self._run_worker("revert", ["revert", "--gpu", str(self.gpu["index"])])

    def on_restart(self):
        if messagebox.askyesno(t("restart"), t("ask_restart")):
            winapi.restart_windows()

    def _run_worker(self, kind: str, args: list[str]):
        core.LOG_DIR.mkdir(parents=True, exist_ok=True)
        logpath = core.LOG_DIR / f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}.log"
        argv = [sys.executable, "-I", str(core.APP_DIR / "tgp_tuner.pyw"), *args, "--log", str(logpath)]
        try:
            proc = winapi.start_admin(argv)
        except winapi.UacCancelled:
            self.log(t("uac_cancelled"))
            return
        self.busy = True
        self._update_buttons()
        self.log(t("busy"))

        def tail():
            pos = 0
            while True:
                rc = proc.poll()
                if logpath.exists():
                    with open(logpath, encoding="utf-8", errors="replace") as fh:
                        fh.seek(pos)
                        chunk = fh.read()
                        pos = fh.tell()
                    for line in chunk.splitlines():
                        self.q.put(("log", line))
                if rc is not None:
                    self.q.put(("worker_done", kind, rc))
                    return
                time.sleep(0.25)
        threading.Thread(target=tail, daemon=True).start()

    def _on_worker_done(self, kind, rc):
        self.busy = False
        self.refresh()
        if rc == 0:
            if messagebox.askyesno(t("restart"), t("ask_restart")):
                winapi.restart_windows()
        else:
            self.log(t("failed", rc=rc))
        self._update_buttons()


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use("vista")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()
