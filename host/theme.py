# -*- coding: utf-8 -*-
"""配色与字体：默认浅色（参考桌面工具风格），可一键切深色。

所有界面组件都从 `P` 读颜色，切换主题时只改 `P` 的属性，不需要重新 import。
"""

from __future__ import annotations

from types import SimpleNamespace

LIGHT = dict(
    THEME="light",
    BG="#F1F5FA",          # 窗口底色：淡蓝灰
    PANEL="#F7FAFD",       # 次级底色
    CARD="#FFFFFF",        # 白色圆角卡片
    CARD2="#F6FAFF",       # 卡片内嵌块
    STROKE="#E2EAF3",      # 细边框
    TEXT="#172B3A",        # 主文字
    SUB="#4A5D70",         # 次要文字
    MUTED="#6E8194",       # 提示文字（加深以提升对比度，减少费眼）
    ACCENT="#00A98F",      # 品牌青绿
    ACCENT2="#18BFA8",
    MINT="#00A98F",        # 下行 / 成功
    CYAN="#2BB6D6",
    BLUE="#2F7CF6",
    PINK="#E26BA8",
    VIOLET="#7A5AF8",
    OK="#10A97A",
    WARN="#E89A20",
    ERR="#E24C5B",
    WHITE="#FFFFFF",
    TINT="#E6F7F3",        # 选中态浅青底
    SHADOW="#DCE6F0",      # 卡片投影
    HEADER="#FFFFFF",
    FONT_NAME="Noto Sans SC",
)

DARK = dict(
    THEME="dark",
    BG="#0A1018",
    PANEL="#0E1722",
    CARD="#121D2A",
    CARD2="#172433",
    STROKE="#243447",
    TEXT="#EDF4FF",
    SUB="#9AAEC2",
    MUTED="#677C91",
    ACCENT="#18C4A6",
    ACCENT2="#35D2B4",
    MINT="#2FD8A0",
    CYAN="#35C9E8",
    BLUE="#5C9BFF",
    PINK="#F07BB8",
    VIOLET="#A58BFF",
    OK="#35D07F",
    WARN="#F5B43C",
    ERR="#FF6B78",
    WHITE="#FFFFFF",
    TINT="#163A35",
    SHADOW="#05090F",
    HEADER="#121D2A",
)

P = SimpleNamespace(**LIGHT)
THEME_NAME = "light"

FONT_CANDIDATES = (
    "Microsoft YaHei UI",
    "Noto Sans SC",
    "Microsoft YaHei",
    "PingFang SC",
    "Noto Sans CJK SC",
    "Segoe UI",
)

# 8/9pt 的中文提示和正文偏小、发虚，抬升一档；其余字号保持原设计
FONT_SIZE_MAP = {8: 9, 9: 10}


def fs(size: int) -> int:
    """把设计字号转换为实际显示字号。"""
    return FONT_SIZE_MAP.get(size, size)


def apply_theme(name: str) -> str:
    """就地更新调色板，返回生效的主题名。"""
    global THEME_NAME
    name = "dark" if name == "dark" else "light"
    THEME_NAME = name
    data = DARK if name == "dark" else LIGHT
    for key, value in data.items():
        setattr(P, key, value)
    return name


def toggle_theme() -> str:
    return apply_theme("dark" if THEME_NAME == "light" else "light")


def pick_font(tkfont) -> str:
    """挑一个能好好显示中文的系统字体。"""
    try:
        families = set(tkfont.families())
    except Exception:
        families = set()
    for name in FONT_CANDIDATES:
        if name in families:
            P.FONT_NAME = name
            return name
    P.FONT_NAME = "Segoe UI"
    return "Segoe UI"
