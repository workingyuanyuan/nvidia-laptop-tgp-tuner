"""Command line: `status`, `import`, `plan` (read-only) and `apply` / `revert` (Administrator).

The GUI runs `apply` / `revert` through this module in an elevated child process with `--log`,
then reads the log file to show progress.
"""
from __future__ import annotations

import argparse
import sys
import time
import traceback
from pathlib import Path

from . import __version__, core, winapi
from .nvml import NVML, decode_reasons


def _logger(path: str | None):
    fh = open(path, "a", encoding="utf-8", buffering=1) if path else None

    def log(msg: str) -> None:
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        if fh:
            fh.write(line + "\n")
        if sys.stdout:
            print(line, flush=True)
    return log


def running_vbios(gpu: dict) -> tuple[str | None, dict | None]:
    nv = NVML.open()
    h = nv and nv.handle_for_location(gpu.get("location", ""))
    if not h:
        return None, None
    return nv.vbios_version(h), nv.sample(h)


def cmd_status(tools: core.Tools, a) -> int:
    for g in tools.gpus():
        vb, s = running_vbios(g)
        code, detail = core.evaluate(g, tools.verify(g["index"]), core.load_state(), winapi.boot_time())
        print(f"GPU {g['index']}: {g['name']} ({g['pci_id']}, {g['location']}), driver {g.get('nvidia_driver_version')}, "
              f"VBIOS {vb}")
        print(f"  override: {code} {detail}".rstrip())
        if s:
            print(f"  power {s['power_w']:.1f} W, limit {s['limit_w']:g} W (default {s['default_w']:g}, max {s['max_w']:g}), "
                  f"SM {s['sm_mhz']} MHz, mem {s['mem_mhz']} MHz, {s['temp_c']} C, reasons {decode_reasons(s['reasons'])}")
    stock = core.load_stock()
    if stock:
        f = stock["fields"]
        print(f"stock ROM: {stock['pci_device']} {', '.join(stock['versions'])}: ceiling {f['power_max_w']:g} W, "
              f"default {f['power_default_w']:g} W, base TGP {f['notebook_base_tgp_w']:g} W")
    else:
        print("stock ROM: not imported")
    return 0


def cmd_import(tools: core.Tools, a) -> int:
    gpu = tools.gpu(a.gpu)
    vb, _ = running_vbios(gpu)
    core.import_stock(tools, Path(a.rom), gpu, vb, _logger(a.log))
    return 0


def cmd_plan(tools: core.Tools, a) -> int:
    stock = core.load_stock()
    if not stock:
        raise core.TunerError("import the stock ROM first")
    core.check_target(stock, a.target, tools.cfg)
    for k, v in core.plan(stock["fields"], a.target).items():
        print(f"{k:22} {stock['fields'][k]:>6g} -> {v:g} W")
    return 0


def cmd_apply(tools: core.Tools, a) -> int:
    if not winapi.is_admin():
        raise core.TunerError("apply needs an elevated (Administrator) prompt")
    log = _logger(a.log)
    vb, _ = running_vbios(tools.gpu(a.gpu))
    core.apply_target(tools, a.gpu, a.target, vb, a.ack_untested, log)
    return 0


def cmd_revert(tools: core.Tools, a) -> int:
    if not winapi.is_admin():
        raise core.TunerError("revert needs an elevated (Administrator) prompt")
    core.revert(tools, a.gpu, _logger(a.log))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tgp-tuner", description="Raise the TGP of an RTX 50 laptop GPU.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status", help="GPU, override state and live power readout")
    s.set_defaults(fn=cmd_status)
    s = sub.add_parser("import", help="verify a GPU-Z VBIOS dump and keep it as the stock ROM")
    s.add_argument("rom")
    s.set_defaults(fn=cmd_import)
    s = sub.add_parser("plan", help="show the three fields for a target")
    s.add_argument("target", type=float)
    s.set_defaults(fn=cmd_plan)
    s = sub.add_parser("apply", help="build and store the override for a target (Administrator)")
    s.add_argument("--target", type=float, required=True)
    s.add_argument("--ack-untested", action="store_true")
    s.set_defaults(fn=cmd_apply)
    s = sub.add_parser("revert", help="remove the override (Administrator)")
    s.set_defaults(fn=cmd_revert)
    for name in ("import", "apply", "revert"):
        sub.choices[name].add_argument("--log")
    for name in sub.choices:
        sub.choices[name].add_argument("--gpu", type=int, default=0)
    a = p.parse_args(argv)
    tools = core.Tools()
    missing = tools.missing()
    if missing:
        print("Missing upstream tools (run setup.ps1): " + ", ".join(missing), file=sys.stderr)
        return 2
    try:
        return a.fn(tools, a)
    except core.TunerError as e:
        _logger(getattr(a, "log", None))(f"ERROR: {e}")
        return 1
    except Exception:
        _logger(getattr(a, "log", None))("ERROR: " + traceback.format_exc())
        return 70
