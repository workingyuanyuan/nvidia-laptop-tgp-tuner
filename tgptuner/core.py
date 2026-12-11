"""Core logic shared by the GUI and the command line.

The two upstream tools do the real work:
  * nvidia-vbios-vix-editor (Python, run as `python -I nvbios ...`) edits the stock ROM offline;
  * nvidia-windows-vbios-vix-loader (`vbios-loader.exe`) stores the edited image as the NVIDIA
    driver's registry override, which the driver uses after a Windows restart.
This module only plans the three TGP fields, checks the inputs, calls the tools and keeps a
small state file so the GUI can tell "active", "pending restart" and "override lost" apart.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = APP_DIR / "data"
STOCK_ROM = DATA_DIR / "stock.rom"
STOCK_JSON = DATA_DIR / "stock.json"
STATE_JSON = DATA_DIR / "state.json"
BUILD_DIR = DATA_DIR / "builds"
BACKUP_DIR = DATA_DIR / "backup"
LOG_DIR = DATA_DIR / "logs"

FAMILY = "blackwell-gb20x"
FIELDS = ("power_max_w", "power_default_w", "notebook_base_tgp_w")
# PCI IDs this tool has been run on with a measured result. Anything else needs an explicit acknowledgement.
TESTED_PCI_IDS = {"10de:2c18": "RTX 5090 Laptop GPU"}
# vbios-loader v0.5.0 release asset (setup.ps1 checks the download against this, not against SHA256SUMS).
LOADER_VERSION = "v0.5.0"
LOADER_SHA256 = "10318cf1c8e27716cec1ab0422038d22a30bc57d3d4de1e7022614100cda4206"
EDITOR_COMMIT = "703b1239c405f7759925b1d2ce4437ba9e1b39f5"  # nvidia-vbios-vix-editor v0.1.51
REGISTRY_CLASS = r"HKLM\SYSTEM\CurrentControlSet\Control\Class"

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

Log = Callable[[str], None]


class TunerError(RuntimeError):
    """A refused or failed step, with a message meant for the user."""


# ---------------------------------------------------------------- config and tools

def load_config() -> dict:
    p = APP_DIR / "config.json"
    if p.exists():
        return json.loads(p.read_text("utf-8"))
    return {}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Tools:
    """Paths of the two upstream tools and thin JSON wrappers around them."""

    def __init__(self, cfg: dict | None = None):
        cfg = load_config() if cfg is None else cfg
        self.cfg = cfg
        self.python = cfg.get("python") or sys.executable
        self.editor = Path(cfg.get("editor") or APP_DIR / "vendor" / "nvidia-vbios-vix-editor" / "nvbios")
        self.loader = Path(cfg.get("loader") or APP_DIR / "vendor" / "bin" / "vbios-loader.exe")

    def missing(self) -> list[str]:
        return [str(p) for p in (self.editor, self.loader) if not p.exists()]

    @staticmethod
    def _run(argv: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
        return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, creationflags=_NO_WINDOW, stdin=subprocess.DEVNULL)

    def editor_json(self, *args: str) -> dict:
        """Run the editor; return its `result`, or raise with the editor's own error message."""
        p = self._run([self.python, "-I", str(self.editor), *args])
        try:
            doc = json.loads(p.stdout)
        except ValueError:
            raise TunerError(f"editor {args[0]} failed (exit {p.returncode}): {p.stderr.strip()[-400:]}")
        if not doc.get("ok") or p.returncode:
            err = doc.get("error") or {}
            raise TunerError(f"editor {args[0]} refused: {err.get('message') or p.stderr.strip()[-400:]}")
        return doc["result"]

    def loader_json(self, *args: str):
        """Run the loader with --json. Returns (exit code, parsed JSON or None, stderr)."""
        p = self._run([str(self.loader), *args, "--json"])
        try:
            data = json.loads(p.stdout) if p.stdout.strip() else None
        except ValueError:
            data = None
        return p.returncode, data, (p.stderr or p.stdout).strip()

    def gpus(self) -> list[dict]:
        rc, data, err = self.loader_json("status")
        if rc or not isinstance(data, list):
            raise TunerError(f"vbios-loader status failed: {err[-400:]}")
        return data

    def gpu(self, index: int) -> dict:
        for g in self.gpus():
            if g.get("index") == index:
                return g
        raise TunerError(f"GPU {index} not found by vbios-loader status")

    def verify(self, index: int) -> dict:
        rc, data, err = self.loader_json("verify", "--gpu", str(index))
        if not isinstance(data, dict):
            return {"state": "unknown", "message": err[-400:], "rc": rc}
        data["rc"] = rc
        return data


# ---------------------------------------------------------------- stock ROM

def _field_map(fields: list[dict]) -> dict:
    return {f["key"]: f for f in fields}


def describe_rom(tools: Tools, rom: Path) -> dict:
    """Verify a ROM and return the facts the tool needs from it."""
    v = tools.editor_json("verify", str(rom))
    if not (v.get("integrity") or {}).get("valid"):
        raise TunerError("the ROM failed the editor's integrity checks")
    fm = _field_map(tools.editor_json("fields", str(rom))["fields"])
    missing = [k for k in FIELDS if k not in fm or not fm[k].get("editable")]
    return {
        "sha256": v["sha256"],
        "pci_device": v.get("pci_device"),
        "versions": v.get("versions") or [],
        "family": (v.get("architecture") or {}).get("family"),
        "fields": {k: fm[k]["current"] for k in FIELDS if k in fm},
        "missing_fields": missing,
    }


def check_rom_matches_gpu(info: dict, gpu: dict | None, running_vbios: str | None) -> list[str]:
    """Problems that make this ROM unusable as the stock image of this GPU (empty list = fine)."""
    problems = []
    if info["family"] != FAMILY:
        problems.append(f"family {info['family']!r} is not supported (only {FAMILY} notebook images)")
    if info["missing_fields"]:
        problems.append("the ROM lacks the notebook TGP fields " + ", ".join(info["missing_fields"]))
    if gpu is not None and info["pci_device"] != gpu.get("pci_id"):
        problems.append(f"ROM is for {info['pci_device']}, this GPU is {gpu.get('pci_id')}")
    if running_vbios and running_vbios.lower() not in [v.lower() for v in info["versions"]]:
        problems.append(f"ROM version {', '.join(info['versions'])} differs from the running VBIOS {running_vbios}")
    return problems


def import_stock(tools: Tools, src: Path, gpu: dict | None, running_vbios: str | None, log: Log) -> dict:
    log(f"Checking {src.name} ...")
    info = describe_rom(tools, src)
    problems = check_rom_matches_gpu(info, gpu, running_vbios)
    if problems:
        raise TunerError("; ".join(problems))
    DATA_DIR.mkdir(exist_ok=True)
    shutil.copyfile(src, STOCK_ROM)
    if sha256_file(STOCK_ROM) != info["sha256"]:
        raise TunerError("copy of the ROM does not match the verified file")
    info.update(source_name=src.name, imported_at=time.time())
    STOCK_JSON.write_text(json.dumps(info, indent=2), "utf-8")
    f = info["fields"]
    log(f"Stock ROM saved: ceiling {f['power_max_w']:g} W, boot default {f['power_default_w']:g} W, "
        f"base TGP {f['notebook_base_tgp_w']:g} W ({info['pci_device']}, {', '.join(info['versions'])})")
    return info


def load_stock() -> dict | None:
    if not (STOCK_JSON.exists() and STOCK_ROM.exists()):
        return None
    return json.loads(STOCK_JSON.read_text("utf-8"))


# ---------------------------------------------------------------- planning

def plan(stock_fields: dict, target: float) -> dict:
    """Raise the three fields together, keeping the stock gaps between them.

    Running limit ~ min(boot default + cTGP, base TGP) + Dynamic Boost, capped by the ceiling, so
    raising the ceiling alone does nothing; keeping the stock gaps moves the running limit with it.
    """
    mx, df, base = (float(stock_fields[k]) for k in FIELDS)
    t = float(target)
    return {"power_max_w": t, "power_default_w": t - (mx - df), "notebook_base_tgp_w": t - (mx - base)}


def target_cap(stock_max: float, extra_w: float | None = None) -> int:
    """Highest target the GUI offers: stock + min(45 W, 25 %) unless config sets `max_extra_w`."""
    if extra_w is None:
        extra_w = min(45.0, round(stock_max * 0.25))
    return int(stock_max + extra_w)


def check_target(stock: dict, target: float, cfg: dict) -> None:
    mx = float(stock["fields"]["power_max_w"])
    cap = target_cap(mx, cfg.get("max_extra_w"))
    if not mx < target <= cap:
        raise TunerError(f"target {target:g} W is outside {mx:g} < target <= {cap} W")


def is_tested(pci_id: str | None) -> bool:
    return pci_id in TESTED_PCI_IDS


def _fmt(v: float) -> str:
    return f"{v:g}"


# ---------------------------------------------------------------- state

def load_state() -> dict:
    try:
        return json.loads(STATE_JSON.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(**kv) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    STATE_JSON.write_text(json.dumps(kv, indent=2), "utf-8")


def evaluate(gpu: dict, verify: dict, state: dict, boot_time: float) -> tuple[str, str]:
    """(state code, detail) from loader status/verify, our state file and the Windows boot time.

    Codes: stock, active, foreign, pending-restart, removal-pending, not-active, missing, unknown.
    A removed or replaced override keeps running until Windows restarts (verify cannot see that),
    so the time of our last action is compared with the boot time.
    """
    stored = ((gpu.get("override") or {}).get("vbios") or None)
    action = state.get("action")
    after_boot = float(state.get("time", 0)) > boot_time
    ours = bool(stored) and stored.get("sha256") == state.get("override_sha256")
    target = _fmt(float(state.get("target") or 0))
    if not stored:
        if action == "unload" and after_boot:
            return "removal-pending", ""
        if action == "apply":
            return "missing", f"{target} W"
        return "stock", ""
    vstate = verify.get("state")
    if vstate == "override-active":
        return ("active", f"{target} W") if ours and action == "apply" else ("foreign", stored.get("sha256", "")[:12])
    if action == "apply" and ours and after_boot:
        return "pending-restart", f"{target} W"
    if vstate == "override-not-active":
        return "not-active", verify.get("message", "")
    return "unknown", verify.get("message", "")


# ---------------------------------------------------------------- write operations (Administrator)

def _gpu_checks(gpu: dict, stock: dict, ack_untested: bool) -> None:
    if not gpu.get("driver_supported"):
        raise TunerError(f"vbios-loader does not support driver {gpu.get('nvidia_driver_version')}")
    if gpu.get("family") != FAMILY:
        raise TunerError(f"GPU family {gpu.get('family')!r} is not supported")
    if gpu.get("pci_id") != stock["pci_device"]:
        raise TunerError(f"stock ROM is for {stock['pci_device']}, GPU is {gpu.get('pci_id')}")
    if not is_tested(gpu.get("pci_id")) and not ack_untested:
        raise TunerError(f"{gpu.get('pci_id')} is untested; acknowledge the risk to continue")


def apply_target(tools: Tools, index: int, target: float, running_vbios: str | None,
                 ack_untested: bool, log: Log) -> None:
    stock = load_stock()
    if not stock:
        raise TunerError("import the stock ROM first")
    if sha256_file(STOCK_ROM) != stock["sha256"]:
        raise TunerError("data/stock.rom changed since import; import it again")
    check_target(stock, target, tools.cfg)
    if float(target).is_integer():
        target = int(target)
    gpu = tools.gpu(index)
    _gpu_checks(gpu, stock, ack_untested)
    if not running_vbios:
        raise TunerError("cannot read the running VBIOS version through NVML")
    problems = check_rom_matches_gpu(stock | {"missing_fields": []}, gpu, running_vbios)
    if problems:
        raise TunerError("; ".join(problems))

    want = plan(stock["fields"], target)
    log("Plan: " + ", ".join(f"{k} {_fmt(stock['fields'][k])} -> {_fmt(v)} W" for k, v in want.items()))
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    t = _fmt(target)
    out, pay = BUILD_DIR / f"tgp{t}.rom", BUILD_DIR / f"tgp{t}-payload.bin"
    for f in (out, out.with_name(out.name + ".json"), pay, pay.with_name(pay.name + ".json")):
        f.unlink(missing_ok=True)
    sets = [a for k, v in want.items() for a in ("--set", f"{k}={_fmt(v)}")]

    log("Editor: dry run")
    dry = tools.editor_json("edit", str(STOCK_ROM), str(out), *sets, "--dry-run")
    edits = {e["field"]: e for e in dry.get("edits", [])}
    if set(edits) != set(FIELDS):
        raise TunerError(f"editor would change {sorted(edits)}, expected exactly {list(FIELDS)}")
    for k, v in want.items():
        if abs(edits[k]["after"] - v * 1000) > 0.5:
            raise TunerError(f"editor would write {k}={edits[k]['after']} mW, expected {v * 1000:g}")

    log("Editor: writing edited ROM and driver payload")
    tools.editor_json("edit", str(STOCK_ROM), str(out), *sets)
    tools.editor_json("normalize", str(out), str(pay))
    got = _field_map(tools.editor_json("fields", str(pay))["fields"])
    for k, v in want.items():
        if abs(float(got[k]["current"]) - v) > 0.001:
            raise TunerError(f"payload reads back {k}={got[k]['current']} W, expected {_fmt(v)}")
        log(f"  payload {k} = {_fmt(got[k]['current'])} W")

    rc, data, err = tools.loader_json("load", str(pay), "--gpu", str(index), "--dry-run")
    if rc or not isinstance(data, dict):
        raise TunerError(f"vbios-loader refused the payload: {err[-400:]}")
    payload_sha = (data.get("payload") or {}).get("sha256")
    log(f"Loader: dry run accepted (image sha256 {str(payload_sha)[:16]}...)")

    if not (gpu.get("override") or {}).get("vbios"):
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        leaf = gpu["driver_key"].split("\\")[-1]
        backup = BACKUP_DIR / f"registry-{leaf}-before-override.reg"
        if not backup.exists():
            p = Tools._run(["reg", "export", f"{REGISTRY_CLASS}\\{gpu['driver_key']}", str(backup), "/y"])
            log(f"Registry backup: {backup}" if p.returncode == 0 else f"Registry backup failed: {p.stderr.strip()}")

    rc, data, err = tools.loader_json("load", str(pay), "--gpu", str(index))
    if rc:
        raise TunerError(f"vbios-loader load failed: {err[-400:]}")
    stored = (tools.gpu(index).get("override") or {}).get("vbios") or {}
    if not payload_sha or stored.get("sha256") != payload_sha:
        raise TunerError(f"stored override {stored.get('sha256')} differs from the payload {payload_sha}")
    save_state(action="apply", target=target, fields=want, override_sha256=payload_sha,
               time=time.time(), pci_id=gpu.get("pci_id"), driver=gpu.get("nvidia_driver_version"))
    log(f"Stored the {t} W override. Restart Windows (Restart, not Shut down) to use it.")


def revert(tools: Tools, index: int, log: Log) -> None:
    rc, data, err = tools.loader_json("unload", "--gpu", str(index))
    if rc:
        raise TunerError(f"vbios-loader unload failed: {err[-400:]}")
    save_state(action="unload", time=time.time())
    log("Override removed. Restart Windows to return to the stock limits.")
