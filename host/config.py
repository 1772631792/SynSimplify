# -*- coding: utf-8 -*-
"""常量、本地配置与几个小工具。"""

from __future__ import annotations

import json
import socket
import sys
import time
import uuid
from pathlib import Path

APP_NAME = "SynSimplify"
APP_VER = "1.2.0"

DISCOVERY_PORT = 37120
HTTP_PORT = 37121
PORT_SPAN = 20
APP_TAG = "SYNSIMPLIFY"
PROTO_VER = 1

# 一次扫描最多收多少条，防止误选 C:\ 这种目录把手机内存打爆
MAX_SCAN = 40000

CONFIG_PATH = Path.home() / ".synsimplify_host.json"

MODE_PUSH = "push"      # 电脑 → 手机
MODE_PULL = "pull"      # 手机 → 电脑
MODE_TWO = "two"        # 双向
MODES = (MODE_PUSH, MODE_PULL, MODE_TWO)


def default_root() -> Path:
    """默认同步文件夹：家里一个干净的 SynSimplify，避免第一次就同步整个用户目录。"""
    home = Path.home()
    base = home / "Documents" if (home / "Documents").exists() else home
    return base / "SynSimplify"


def _default_config() -> dict:
    return {
        "root": str(default_root()),
        "port": HTTP_PORT,
        "id": uuid.uuid4().hex[:8],
        "name": socket.gethostname(),
        "mode": MODE_PUSH,
        "mirror_delete": False,
        "include_hidden": False,
        "peer_id": "",
        "discover_mode": "auto",     # auto：所有网卡；wifi：只从无线网卡找设备
        "p2p_mode": False,           # 电脑互传：只连另一台电脑
        "theme": "light",            # light / dark
        "usb_dir": "",               # U盘摆渡的中转目录
        "usb_name": "",              # U盘内同名子目录（空=跟随本机文件夹名）
        "usb_mode": MODE_PUSH,       # push 收进U盘 / pull 取回本机 / two 双向合并
        "usb_mirror": False,         # 摆渡时删除目标多余文件
    }


def app_dir() -> Path:
    """程序所在目录（单文件 exe 在U盘上时，就是U盘根目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def drive_type(path: str | Path) -> int:
    """Windows GetDriveType：2=可移动盘，3=固定盘。其他平台返回 -1。"""
    if sys.platform != "win32":
        return -1
    try:
        import ctypes
        anchor = Path(path).anchor
        if len(anchor) < 2:
            return -1
        return int(ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(anchor)))
    except Exception:
        return -1


def is_removable(path: str | Path) -> bool:
    return drive_type(path) == 2


def removable_drives() -> list[str]:
    """列出可移动盘；另外把程序所在的非系统盘也算进去（很多高速U盘/移动固态报成固定盘）。"""
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        found = []
        for i in range(26):
            letter = chr(ord("A") + i)
            if not (mask & (1 << i)):
                continue
            root = f"{letter}:\\"
            if drive_type(root) == 2:
                found.append(root)
    except Exception:
        found = []
    exe_drive = app_dir().anchor
    sys_drive = Path.home().anchor
    if exe_drive and exe_drive.upper() != sys_drive.upper() and exe_drive not in found:
        found.append(exe_drive)
    return found


PORTABLE_KEYS = ("usb_dir", "usb_name", "usb_mode", "usb_mirror", "theme")


def portable_config_path() -> Path:
    return app_dir() / ".synsimplify.json"


def load_portable_config() -> dict:
    """U盘便携配置：跟着 exe 走，换电脑也不用重新设置摆渡目录。"""
    try:
        path = portable_config_path()
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {k: v for k, v in data.items() if k in PORTABLE_KEYS}
    except Exception:
        pass
    return {}


def save_portable_config(cfg: dict) -> None:
    """只在程序放在非系统盘（U盘 / 移动固态）时写便携配置。"""
    try:
        exe_drive = app_dir().anchor.upper()
        sys_drive = Path.home().anchor.upper()
        if not exe_drive or exe_drive == sys_drive:
            return
        current = load_portable_config()
        for key in PORTABLE_KEYS:
            if key in cfg:
                current[key] = cfg[key]
        portable_config_path().write_text(
            json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def load_config() -> dict:
    cfg = _default_config()
    try:
        if CONFIG_PATH.exists():
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update({k: v for k, v in data.items() if k in cfg})
    except Exception:
        pass
    # U盘上的便携设置优先，让同一只U盘在不同电脑上行为一致
    cfg.update(load_portable_config())
    if not cfg.get("id"):
        cfg["id"] = uuid.uuid4().hex[:8]
    return cfg


def save_config(cfg: dict) -> None:
    try:
        current = load_config()
        current.update(cfg)
        CONFIG_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    save_portable_config(cfg)


def update_config(**changes) -> dict:
    cfg = load_config()
    cfg.update(changes)
    save_config(cfg)
    return cfg


def hue_from_id(value: str) -> int:
    """同一个 id 永远得到同一个色相，头像颜色就稳定了。"""
    total = sum(ord(ch) * (i + 7) for i, ch in enumerate(value or "synsimplify"))
    return total % 360


def local_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def now_ms() -> int:
    return int(time.time() * 1000)


def human_size(n: float) -> str:
    n = float(n)
    if n >= 1024 * 1024 * 1024:
        return f"{n / 1024 / 1024 / 1024:.2f} GB"
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n:.0f} B"


def short_path(path: str, limit: int = 46) -> str:
    return path if len(path) <= limit else path[:18] + " … " + path[-24:]


def mode_label(mode: str, p2p: bool = False) -> str:
    labels = (
        {MODE_PUSH: "本机 → 对方", MODE_PULL: "对方 → 本机", MODE_TWO: "双向同步"}
        if p2p else
        {MODE_PUSH: "电脑 → 手机", MODE_PULL: "手机 → 电脑", MODE_TWO: "双向同步"}
    )
    return labels.get(mode, labels[MODE_PUSH])


def mode_desc(mode: str, p2p: bool = False) -> str:
    descs = (
        {MODE_PUSH: "本机文件覆盖到对方电脑", MODE_PULL: "对方电脑的文件覆盖到本机",
         MODE_TWO: "两边取新、缺的补齐，谁也丢不了"}
        if p2p else
        {MODE_PUSH: "电脑上的新文件覆盖到手机，日常最常用",
         MODE_PULL: "手机上的新文件覆盖到电脑",
         MODE_TWO: "两边取新、缺的补齐，谁也丢不了"}
    )
    return descs.get(mode, descs[MODE_PUSH])


def usb_mode_label(mode: str) -> str:
    return {
        MODE_PUSH: "收进U盘 · 本机 → U盘",
        MODE_PULL: "取回本机 · U盘 → 本机",
        MODE_TWO: "双向合并 · 取新补缺",
    }.get(mode, "收进U盘 · 本机 → U盘")


def usb_mode_desc(mode: str) -> str:
    return {
        MODE_PUSH: "把本机文件夹的内容增量复制到U盘",
        MODE_PULL: "把U盘里的内容增量复制到本机文件夹",
        MODE_TWO: "两边取新的、缺的补齐，文件时间原样保留",
    }.get(mode, "把本机文件夹的内容增量复制到U盘")
