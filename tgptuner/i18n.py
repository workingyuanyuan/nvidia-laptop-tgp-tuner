"""UI text in English and Traditional Chinese. config.json "language" overrides the Windows UI language."""
from __future__ import annotations

EN = {
    "gpu_none": "No supported NVIDIA GPU found",
    "state": "Override: ",
    "st_stock": "Stock (no override)",
    "st_active": "Active: {d}",
    "st_foreign": "Active override not made by this app ({d})",
    "st_pending-restart": "{d} stored, restart Windows to use it",
    "st_removal-pending": "Removed, restart Windows to return to stock",
    "st_not-active": "Stored but not running: the driver may have rejected it. {d}",
    "st_missing": "Override for {d} is gone (driver update?). Apply it again if you want it back.",
    "st_unknown": "Unknown: {d}",
    "live": "Live",
    "power": "Power draw", "limit": "Power limit", "defmax": "Default / max",
    "sm": "GPU clock", "mem": "Memory clock", "temp": "Temperature", "reasons": "Limited by",
    "source": "Power source", "ac": "AC adapter", "battery": "Battery {p}%",
    "stock": "Stock VBIOS",
    "stock_none": "Not imported. Save the VBIOS with GPU-Z (Save BIOS) while no override is active, then import it.",
    "stock_info": "{pci} {ver}: ceiling {mx} W, boot default {df} W, base TGP {base} W",
    "import": "Import GPU-Z dump...",
    "target": "Power target",
    "preview": "Ceiling {mx} W  ·  boot default {df} W  ·  base TGP {base} W",
    "preset_stock": "Stock",
    "tested_note": "Measured on one {name} (GPU-only load): +10 W gave +2.7 % for the least extra power; about +37 W reached the clock ceiling (+6.3 %). Your unit may differ.",
    "untested": "This GPU ({pci}) is untested with this tool. I accept the risk.",
    "apply": "Apply (admin)",
    "revert": "Revert to stock (admin)",
    "restart": "Restart Windows",
    "refresh": "Refresh",
    "confirm_apply": "Store a {t} W override?\n\n{plan}\n\nIt takes effect after a Windows Restart. Watch temperatures and the battery: "
                     "if the battery drains while plugged in, the adapter is too small, go back to stock.",
    "confirm_revert": "Remove the override? Stock limits return after a Windows Restart.",
    "ask_restart": "Restart Windows now? (Use Restart, not Shut down: Fast Startup would keep the old image.)",
    "uac_cancelled": "Administrator permission was declined; nothing changed.",
    "missing_tools": "Missing upstream tools, run setup.ps1 first:\n{m}",
    "failed": "Failed (exit {rc}). See the log.",
    "busy": "Working...",
    "filetypes": "VBIOS ROM",
}

ZH = {
    "gpu_none": "找不到支援的 NVIDIA GPU",
    "state": "覆寫狀態：",
    "st_stock": "原廠（沒有覆寫）",
    "st_active": "已生效：{d}",
    "st_foreign": "生效中的覆寫不是本程式建立的（{d}）",
    "st_pending-restart": "已存入 {d}，重新啟動 Windows 後生效",
    "st_removal-pending": "已移除，重新啟動 Windows 後回到原廠",
    "st_not-active": "已存入但沒有在執行：驅動可能拒絕了這個映像。{d}",
    "st_missing": "{d} 的覆寫不見了（可能是驅動更新），需要的話請重新套用。",
    "st_unknown": "未知：{d}",
    "live": "即時數據",
    "power": "目前功耗", "limit": "功耗上限", "defmax": "預設 / 最大",
    "sm": "GPU 時脈", "mem": "記憶體時脈", "temp": "溫度", "reasons": "限制原因",
    "source": "電源", "ac": "變壓器", "battery": "電池 {p}%",
    "stock": "原廠 VBIOS",
    "stock_none": "尚未匯入。請在沒有覆寫時用 GPU-Z（Save BIOS）存下 VBIOS，再匯入。",
    "stock_info": "{pci} {ver}：上限 {mx} W、開機預設 {df} W、基礎 TGP {base} W",
    "import": "匯入 GPU-Z 備份...",
    "target": "功耗目標",
    "preview": "上限 {mx} W  ·  開機預設 {df} W  ·  基礎 TGP {base} W",
    "preset_stock": "原廠",
    "tested_note": "在一台 {name} 上實測（只跑 GPU）：+10 W 以最少的額外功耗換到 +2.7 %；約 +37 W 達到時脈上限（+6.3 %）。你的機器可能不同。",
    "untested": "這顆 GPU（{pci}）未經本工具測試，我自行承擔風險。",
    "apply": "套用（需管理員）",
    "revert": "還原原廠（需管理員）",
    "restart": "重新啟動 Windows",
    "refresh": "重新整理",
    "confirm_apply": "要存入 {t} W 的覆寫嗎？\n\n{plan}\n\n重新啟動 Windows 後生效。請留意溫度和電池："
                     "插著電源電池卻在掉電，代表變壓器不夠，請還原原廠。",
    "confirm_revert": "要移除覆寫嗎？重新啟動 Windows 後回到原廠功耗。",
    "ask_restart": "現在重新啟動 Windows 嗎？（請用「重新啟動」，不要用「關機」：快速啟動會沿用舊映像。）",
    "uac_cancelled": "你拒絕了管理員權限，沒有任何變更。",
    "missing_tools": "缺少上游工具，請先執行 setup.ps1：\n{m}",
    "failed": "失敗（結束碼 {rc}），請看記錄。",
    "busy": "處理中...",
    "filetypes": "VBIOS ROM",
}

_lang = EN


def set_language(code: str) -> None:
    global _lang
    _lang = ZH if code.lower().startswith("zh") else EN


def t(key: str, **kw) -> str:
    s = _lang.get(key) or EN[key]
    return s.format(**kw) if kw else s
