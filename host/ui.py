# -*- coding: utf-8 -*-
"""电脑端主界面：浅色侧边栏选项卡 + 圆角卡片，支持网络同步与 U盘摆渡。"""

from __future__ import annotations

import os
import queue
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from config import (
    APP_NAME,
    APP_VER,
    DISCOVERY_PORT,
    MODE_PULL,
    MODE_PUSH,
    MODE_TWO,
    PROTO_VER,
    app_dir,
    default_root,
    human_size,
    local_ip,
    mode_desc,
    mode_label,
    removable_drives,
    short_path,
    update_config,
    usb_mode_desc,
    usb_mode_label,
)
import lanscan
import netinfo
from discovery import beacon_loop, discovery_loop
from draw import (
    Avatar,
    Card,
    CheckBox,
    DirectionTile,
    GhostButton,
    GradientButton,
    Pill,
    ProgressBar,
    _round_rect,
    dot,
    gradient_round,
    mix_bg,
)
from server import start_http
from state import HostState
from sync import PeerClient, SyncRunner
from theme import P, apply_theme, fs, pick_font, toggle_theme
from ferry import default_usb_dir, run_usb_sync, usb_target_dir

MODE_COLORS = {
    MODE_PUSH: (P.ACCENT, P.ACCENT2),
    MODE_PULL: (P.BLUE, P.CYAN),
    MODE_TWO: (P.VIOLET, P.PINK),
}

MAX_ROWS = 300
TABS = ("sync", "usb", "settings", "log")

_WIDGET_ATTRS = (
    "status_pill", "addr_btn", "subtitle_label", "footer_label", "peer_title",
    "peer_badge", "peer_box", "remote_label", "remote_hint", "remote_card",
    "dir_label", "dir_hint", "btn_scan", "btn_sync", "btn_preview",
    "btn_usb_sync", "btn_usb_preview", "btn_theme", "btn_theme2", "addr_info",
    "plan_sync", "plan_usb", "log_text", "cb_delete", "cb_hidden", "cb_wifi",
    "cb_delete2", "cb_hidden2", "cb_wifi2", "cb_p2p", "cb_usb_mirror",
    "cb_usb_hidden", "usb_dir_label", "usb_local_label",
    "usb_target_label", "usb_pick_row", "conn_pills",
    "tab_buttons", "pages", "_tiles", "_usb_tiles", "side_status", "side_addr",
)


def bundled_icon() -> Path | None:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    for name in ("icon.ico", "app.ico"):
        candidate = base / name
        if candidate.exists():
            return candidate
    return None


def _mode_colors(mode: str) -> tuple[str, str]:
    if mode == MODE_PULL:
        return (P.BLUE, P.CYAN)
    if mode == MODE_TWO:
        return (P.VIOLET, P.PINK)
    return (P.ACCENT, P.ACCENT2)


def _scrollable(parent, height: int = 0) -> tk.Frame:
    """给页面套一层滚轮容器，小屏幕也能滚动看到进度条和按钮。"""
    canvas = tk.Canvas(parent, bg=P.BG, highlightthickness=0, bd=0, height=height)
    canvas.pack(fill="both", expand=True)
    inner = tk.Frame(canvas, bg=P.BG)
    win = canvas.create_window((0, 0), window=inner, anchor="nw")

    def _wheel(event) -> None:
        canvas.yview_scroll(-1 if getattr(event, "delta", 0) > 0 else 1, "units")

    def _bind_tree(widget) -> None:
        if isinstance(widget, ttk.Treeview):
            return
        widget.bind("<MouseWheel>", _wheel)
        for child in widget.winfo_children():
            _bind_tree(child)

    def _fit(_event=None) -> None:
        canvas.configure(scrollregion=canvas.bbox("all"))
        canvas.itemconfigure(win, width=canvas.winfo_width())
        canvas.bind("<MouseWheel>", _wheel)
        for child in inner.winfo_children():
            _bind_tree(child)

    canvas.bind("<Configure>", _fit)
    inner.bind("<Configure>", _fit)
    inner._canvas = canvas  # type: ignore[attr-defined]
    return inner


class PlanPanel:
    """可复用的「同步计划 + 进度 + 统计」面板，网络同步和U盘摆渡共用。"""

    def __init__(self, parent, font: str, on_stop, tree_height: int = 220):
        self.font = font
        self.card = Card(parent)
        body = self.card.body

        head = tk.Frame(body, bg=P.CARD)
        head.pack(fill="x")
        tk.Label(head, text="同步计划与进度", bg=P.CARD, fg=P.TEXT,
                 font=(font, fs(11), "bold")).pack(side="left")
        self.badge = Pill(head, "待同步", color=P.MINT, font_family=font, size=fs(8))
        self.badge.pack(side="left", padx=(10, 0))

        # 进度区放在列表上面：小屏时即使列表被压矮，进度条和统计也始终可见
        line = tk.Frame(body, bg=P.CARD)
        line.pack(fill="x", pady=(8, 4))
        line.grid_columnconfigure(0, weight=1)
        self.file_label = tk.Label(line, text="尚未开始", bg=P.CARD, fg=P.SUB,
                                   font=(font, fs(9)), anchor="w")
        self.file_label.grid(row=0, column=0, sticky="w")
        self.bytes_label = tk.Label(line, text="", bg=P.CARD, fg=P.SUB,
                                    font=(font, fs(9)), anchor="e")
        self.bytes_label.grid(row=0, column=1, sticky="e", padx=(10, 8))
        self.pct_label = tk.Label(line, text="0%", bg=P.CARD, fg=P.ACCENT,
                                  font=(font, fs(9), "bold"), width=4, anchor="e")
        self.pct_label.grid(row=0, column=2, sticky="e", padx=(0, 8))
        self.btn_stop = GhostButton(line, "停止", command=on_stop, width=58, height=26,
                                    bg=P.CARD, fg=P.ERR, font=(font, fs(8)), color=P.ERR,
                                    radius=8)
        self.btn_stop.grid(row=0, column=3, sticky="e")
        self.btn_stop.grid_remove()

        self.progress = ProgressBar(body, height=12, bg=P.CARD, colors=MODE_COLORS[MODE_PUSH])
        self.progress.pack(fill="x", pady=(0, 2))

        stats = tk.Frame(body, bg=P.CARD)
        stats.pack(fill="x", pady=(8, 0))
        for i in range(4):
            stats.grid_columnconfigure(i, weight=1)
        self.stat_labels: dict[str, tk.Label] = {}
        for i, (key, label, color) in enumerate((
            ("up", "上行", P.ACCENT), ("down", "下行", P.BLUE),
            ("skip", "跳过", P.WARN), ("spend", "耗时", P.SUB),
        )):
            cell = tk.Frame(stats, bg=P.CARD2, highlightbackground=P.STROKE,
                            highlightthickness=1)
            cell.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            value = tk.Label(cell, text="—", bg=P.CARD2, fg=color,
                             font=(font, fs(11), "bold"), anchor="w")
            value.pack(fill="x", padx=8, pady=(4, 0))
            tk.Label(cell, text=label, bg=P.CARD2, fg=P.MUTED,
                     font=(font, fs(8)), anchor="w").pack(fill="x", padx=8, pady=(0, 4))
            self.stat_labels[key] = value

        tree_holder = tk.Frame(body, bg=P.CARD, height=tree_height)
        tree_holder.pack(fill="x", pady=(8, 0))
        tree_holder.pack_propagate(False)
        tree_holder.grid_rowconfigure(0, weight=1)
        tree_holder.grid_columnconfigure(0, weight=1)

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Sync.Treeview", background=P.CARD, fieldbackground=P.CARD,
                        foreground=P.TEXT, borderwidth=0, rowheight=27,
                        font=(font, fs(9)))
        style.configure("Sync.Treeview.Heading", background=P.CARD2, foreground=P.SUB,
                        borderwidth=0, relief="flat", font=(font, fs(8), "bold"),
                        padding=(3, 5))
        style.map("Sync.Treeview.Heading", background=[("active", P.CARD2)],
                  foreground=[("active", P.TEXT)])
        style.map("Sync.Treeview", background=[("selected", mix_bg(P.ACCENT, 0.14, P.CARD))],
                  foreground=[("selected", P.TEXT)])

        self.tree = ttk.Treeview(tree_holder, columns=("dir", "file", "size", "state"),
                                 show="headings", style="Sync.Treeview", selectmode="browse",
                                 height=max(3, tree_height // 27))
        for col, text, width, anchor, stretch in (
            ("dir", "方向", 66, "w", False),
            ("file", "文件", 140, "w", True),
            ("size", "大小", 58, "e", False),
            ("state", "状态", 102, "w", False),
        ):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, minwidth=70, stretch=stretch, anchor=anchor)
        self.tree.grid(row=0, column=0, sticky="nsew")

        scroll = tk.Scrollbar(tree_holder, orient="vertical", command=self.tree.yview,
                              bg=P.CARD2, troughcolor=P.CARD, activebackground=P.STROKE,
                              highlightthickness=0, bd=0, width=10,
                              elementborderwidth=0, relief="flat")
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self._configure_tags()

        self.empty_hint = tk.Label(tree_holder, text="选择方向和文件夹后，点「立即同步」",
                                   bg=P.CARD, fg=P.MUTED, font=(font, fs(9)))
        self.empty_hint.place(relx=0.5, rely=0.5, anchor="center")

    def _configure_tags(self) -> None:
        self.tree.tag_configure("push", foreground=P.ACCENT)
        self.tree.tag_configure("pull", foreground=P.BLUE)
        self.tree.tag_configure("del", foreground=P.ERR)
        self.tree.tag_configure("same", foreground=P.MUTED)
        self.tree.tag_configure("skip", foreground=P.WARN)
        self.tree.tag_configure("done", foreground=P.SUB)
        self.tree.tag_configure("fail", foreground=P.ERR)
        self.tree.tag_configure("dir", foreground=P.SUB)

    def refresh(self) -> None:
        self.card.refresh()
        self.empty_hint.configure(bg=P.CARD, fg=P.MUTED)
        self.file_label.configure(bg=P.CARD, fg=P.SUB)
        self.bytes_label.configure(bg=P.CARD, fg=P.SUB)
        self.pct_label.configure(bg=P.CARD, fg=P.ACCENT)
        self.badge.refresh()
        self.btn_stop.refresh()
        self.progress.refresh()
        self._configure_tags()
        for label in self.stat_labels.values():
            label.configure(bg=P.CARD2)
            for sibling in label.master.winfo_children():
                sibling.configure(bg=P.CARD2)
                if isinstance(sibling, tk.Frame):
                    sibling.configure(highlightbackground=P.STROKE)
        self.card._paint()


class HostApp:
    def __init__(self, state: HostState, port: int, cfg: dict, start_tab: str = "sync"):
        import tkinter.font as tkfont

        self.state = state
        self.port = port
        self.cfg = cfg
        self.stop = threading.Event()

        # 逻辑状态（重建界面时不丢）
        self.tab = start_tab if start_tab in TABS else "sync"
        self.mode = str(cfg.get("mode") or MODE_PUSH)
        if self.mode not in MODE_COLORS:
            self.mode = MODE_PUSH
        self.usb_mode = str(cfg.get("usb_mode") or MODE_PUSH)
        if self.usb_mode not in MODE_COLORS:
            self.usb_mode = MODE_PUSH
        self.usb_dir = str(cfg.get("usb_dir") or default_usb_dir() or "")
        self.usb_name = str(cfg.get("usb_name") or "")
        self.state.p2p_mode = bool(cfg.get("p2p_mode"))
        self.selected_peer_id = str(cfg.get("peer_id") or "")
        self.peers: list[dict] = []
        self._peer_sig = None
        self._nudge = ""
        self._scanning = False
        self._last_status = ""
        self._rebuilding = False
        self._logs: list[str] = []
        self._log_buffer: list[str] = []
        self._ui_dirty = False
        self._last_paint = 0.0

        self.running = False
        self.dry_run = False
        self.run_panel: PlanPanel | None = None
        self.plan_iids: dict[str, str] = {}
        self.total_bytes = 0
        self.done_bytes = 0
        self.cur_rel = ""
        self.cur_done = 0
        self.cur_total = 0
        self.inflight: dict[str, tuple[int, int]] = {}
        self._started_at = 0.0
        self._finish_stats: dict = {}

        self.root = tk.Tk()
        self.font = pick_font(tkfont)
        self.root.title(f"{APP_NAME} · 简同步")
        self.root.configure(bg=P.BG)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        win_w = min(1280, max(900, sw - 40))
        win_h = min(860, max(480, sh - 96))
        self.root.geometry(f"{win_w}x{win_h}+{max(0, (sw - win_w) // 2)}+{max(0, (sh - win_h) // 2 - 12)}")
        self.root.minsize(min(900, win_w), min(520, win_h))
        self._tree_h = 200 if win_h >= 780 else (140 if win_h >= 640 else 100)

        icon = bundled_icon()
        if icon is not None:
            try:
                self.root.iconbitmap(default=str(icon))
            except Exception:
                pass

        self._build()
        self._start_servers()
        self._select_tab(self.tab)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(80, self._dark_titlebar)
        self.root.after(120, self._poll)

    # ------------------------------------------------------------ 启动
    def _start_servers(self) -> None:
        self.server = start_http(self.state, self.port)
        if self.server is None:
            self.set_footer(f"HTTP 端口 {self.port} 打不开，可能被防火墙或其他程序占用")
        self.port = self.state.port
        threading.Thread(target=discovery_loop, args=(self.state, self.stop), daemon=True).start()
        threading.Thread(target=beacon_loop, args=(self.state, self.stop), daemon=True).start()
        self._refresh_addr()
        self.set_footer("已就绪：另一台电脑也开启「电脑互传模式」后会自动互相发现"
                        if self.state.p2p_mode
                        else "已就绪：手机打开 SynSimplify，同一个 WiFi 会自动发现这台电脑")

        if netinfo.wireless_down() and not [n for n in netinfo.nics() if n.wireless]:
            self.set_footer("提示：检测到无线网卡但未连接 WiFi —— 手机若走 WiFi，需要先连上同一个网络")

    def _dark_titlebar(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            flag = ctypes.c_int(1 if P.THEME == "dark" else 0)
            for attr in (20, 19):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(flag), ctypes.sizeof(flag))
        except Exception:
            pass

    def _on_close(self) -> None:
        self.state.cancel.set()
        self.stop.set()
        try:
            self.server.shutdown()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------ 整体布局
    def _clear_widget_refs(self) -> None:
        for name in _WIDGET_ATTRS:
            try:
                delattr(self, name)
            except AttributeError:
                pass

    def _build(self) -> None:
        root = self.root
        root.configure(bg=P.BG)
        self._clear_widget_refs()
        for child in root.winfo_children():
            child.destroy()

        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(1, weight=1)

        self._build_header()

        body = tk.Frame(root, bg=P.BG)
        body.grid(row=1, column=0, sticky="nsew", padx=16, pady=(10, 4))
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        self._build_sidebar(body)
        content = tk.Frame(body, bg=P.BG)
        content.grid(row=0, column=1, sticky="nsew", padx=(14, 0))
        content.grid_columnconfigure(0, weight=1)
        content.grid_rowconfigure(0, weight=1)
        self.content = content

        self.pages: dict[str, tk.Frame] = {}
        for key in TABS:
            page = tk.Frame(content, bg=P.BG)
            page.grid(row=0, column=0, sticky="nsew")
            self.pages[key] = page
        self._build_sync_tab(self.pages["sync"])
        self._build_usb_tab(self.pages["usb"])
        self._build_settings_tab(self.pages["settings"])
        self._build_log_tab(self.pages["log"])

        footer = tk.Frame(root, bg=P.HEADER, height=34)
        footer.grid(row=2, column=0, sticky="ew")
        footer.grid_columnconfigure(0, weight=1)
        self.footer_label = tk.Label(footer, text="启动中…", bg=P.HEADER, fg=P.SUB,
                                     font=(self.font, fs(9)), anchor="w")
        self.footer_label.grid(row=0, column=0, sticky="w", padx=20)
        tk.Label(footer, text=f"v{APP_VER} · 协议 v{PROTO_VER} · 端口 {DISCOVERY_PORT}/{self.port}",
                 bg=P.HEADER, fg=P.MUTED, font=(self.font, fs(9))).grid(row=0, column=1, sticky="e", padx=20)

    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=P.HEADER, height=68)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        header.grid_columnconfigure(2, weight=1)

        logo = tk.Canvas(header, width=42, height=42, bg=P.HEADER,
                         highlightthickness=0, bd=0)
        logo.grid(row=0, column=0, sticky="w", padx=(20, 0))
        gradient_round(logo, 42, 42, 12, P.ACCENT, P.ACCENT2, P.HEADER)
        logo.create_line(15, 11, 15, 29, fill="#FFFFFF", width=3, capstyle=tk.ROUND)
        logo.create_polygon(10, 24, 20, 24, 15, 33, fill="#FFFFFF", outline="")
        logo.create_line(28, 32, 28, 14, fill="#EAF9F5", width=3, capstyle=tk.ROUND)
        logo.create_polygon(23, 19, 33, 19, 28, 10, fill="#EAF9F5", outline="")

        tcol = tk.Frame(header, bg=P.HEADER)
        tcol.grid(row=0, column=1, sticky="w", padx=(13, 0))
        tk.Label(tcol, text="SynSimplify", bg=P.HEADER, fg=P.TEXT,
                 font=(self.font, fs(17), "bold")).pack(anchor="w")
        self.subtitle_label = tk.Label(
            tcol, text="同一 WiFi 双向同步 · U盘摆渡 · 电脑互传",
            bg=P.HEADER, fg=P.SUB, font=(self.font, fs(9)))
        self.subtitle_label.pack(anchor="w", pady=(1, 0))

        right = tk.Frame(header, bg=P.HEADER)
        right.grid(row=0, column=3, sticky="e", padx=20)
        self.status_pill = Pill(right, "等待连接", color=P.WARN, font_family=self.font, size=fs(9))
        self.status_pill.pack(side="left", padx=(0, 10))
        self.addr_btn = GhostButton(right, "0.0.0.0:37121", command=self.copy_address,
                                    width=136, height=30, bg=P.HEADER, fg=P.ACCENT,
                                    font=(self.font, fs(9)), color=P.STROKE, radius=10)
        self.addr_btn.pack(side="left")
        self._refresh_addr()

        line = tk.Canvas(header, height=1, bg=P.HEADER, highlightthickness=0, bd=0)
        line.grid(row=1, column=0, columnspan=4, sticky="ew")
        line.create_line(0, 0, 2000, 0, fill=P.STROKE)

    def _build_sidebar(self, parent) -> None:
        sidebar = Card(parent, radius=14, pad=14, shadow=True)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.configure(width=188)
        sidebar.grid_propagate(False)
        sidebar.pack_propagate(False)
        body = sidebar.body
        body.configure(width=150)
        body.grid_propagate(False)
        body.grid_columnconfigure(0, weight=1)

        tk.Label(body, text="功能", bg=P.CARD, fg=P.MUTED,
                 font=(self.font, fs(9), "bold"), anchor="w").pack(fill="x", pady=(2, 12))

        self.tab_buttons: dict[str, tk.Canvas] = {}
        specs = (
            ("sync", "同步", "电脑 ↔ 手机 / 电脑"),
            ("usb", "U盘模式", "离线摆渡"),
            ("settings", "设置", "选项与外观"),
            ("log", "运行日志", "传输明细"),
        )
        for key, title, _desc in specs:
            btn = tk.Canvas(body, height=42, bg=P.CARD, highlightthickness=0, bd=0,
                            takefocus=0, cursor="hand2")
            btn.pack(fill="x", pady=(0, 6))
            btn._tab_key = key
            btn.bind("<Configure>", lambda e, k=key: self._paint_tab(k))
            btn.bind("<Enter>", lambda e, k=key: self._paint_tab(k, hover=True))
            btn.bind("<Leave>", lambda e, k=key: self._paint_tab(k, hover=False))
            btn.bind("<ButtonRelease-1>", lambda e, k=key: self._select_tab(k))
            self.tab_buttons[key] = btn
            self._paint_tab(key)

        info = tk.Frame(body, bg=P.CARD2, highlightbackground=P.STROKE, highlightthickness=1)
        info.pack(fill="x", pady=(10, 0))
        info.columnconfigure(0, weight=1)
        tk.Label(info, text="连接状态", bg=P.CARD2, fg=P.MUTED,
                 font=(self.font, fs(8), "bold"), anchor="w").grid(row=0, column=0, sticky="w", padx=10, pady=(9, 2))
        self.side_status = tk.Label(info, text="等待连接", bg=P.CARD2, fg=P.WARN,
                                    font=(self.font, fs(9), "bold"), anchor="w", wraplength=126,
                                    justify="left")
        self.side_status.grid(row=1, column=0, sticky="w", padx=10, pady=(0, 6))
        self.side_addr = tk.Label(info, text="", bg=P.CARD2, fg=P.SUB,
                                  font=(self.font, fs(8)), anchor="w")
        self.side_addr.grid(row=2, column=0, sticky="w", padx=10, pady=(0, 9))

        tk.Frame(body, bg=P.CARD).pack(fill="x", expand=True)
        self.btn_theme = GhostButton(body, "深色模式" if P.THEME == "light" else "浅色模式",
                                     command=self._toggle_theme, height=34, bg=P.CARD,
                                     fg=P.SUB, font=(self.font, fs(9)), color=P.STROKE, radius=10)
        self.btn_theme.pack(fill="x", pady=(8, 8))
        tk.Label(body, text="同一 WiFi 直连\nU盘插上即用 · 无需联网", bg=P.CARD,
                 fg=P.MUTED, font=(self.font, fs(8)), justify="left", anchor="w").pack(fill="x")

    def _paint_tab(self, key: str, hover: bool = False) -> None:
        btn = self.tab_buttons.get(key)
        if btn is None:
            return
        btn.delete("all")
        w, h = max(40, btn.winfo_width()), max(20, btn.winfo_height())
        selected = key == self.tab
        if selected:
            fill, fg = P.TINT, P.ACCENT
        elif hover:
            fill, fg = P.CARD2, P.TEXT
        else:
            fill, fg = P.CARD, P.SUB
        _round_rect(btn, 0, 0, w - 1, h - 1, 10, fill=fill, outline="")
        if selected:
            _round_rect(btn, 0, 7, 4, h - 8, 2, fill=P.ACCENT, outline="")
        label = {"sync": "同 步", "usb": "U盘模式",
                 "settings": "设 置", "log": "运行日志"}[key]
        btn.create_text(14, h // 2, text=label, fill=fg,
                        font=(self.font, fs(10), "bold" if selected else "normal"), anchor="w")

    def _select_tab(self, key: str) -> None:
        if key not in TABS:
            return
        self.tab = key
        for name, page in self.pages.items():
            if name == key:
                page.tkraise()
                self._reset_scroll(page)
        for name, btn in self.tab_buttons.items():
            self._paint_tab(name)
        if not self.running:
            self._sync_labels()

    @staticmethod
    def _reset_scroll(widget) -> None:
        """切回页面时把滚轮位置归零，避免顶部被卷上去看不到。"""
        canvas = getattr(widget, "_canvas", None)
        if canvas is not None:
            try:
                canvas.yview_moveto(0)
            except Exception:
                pass
        for child in widget.winfo_children():
            HostApp._reset_scroll(child)

    # ------------------------------------------------------------ 同步页
    def _build_sync_tab(self, page: tk.Frame) -> None:
        page.grid_columnconfigure(0, weight=46)
        page.grid_columnconfigure(1, weight=54)
        page.grid_rowconfigure(1, weight=1)

        # 顶部工具条
        bar = Card(page, radius=12, pad=12)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        row = tk.Frame(bar.body, bg=P.CARD)
        row.pack(fill="x")
        tk.Label(row, text="连接模式", bg=P.CARD, fg=P.SUB,
                 font=(self.font, fs(9), "bold")).pack(side="left", padx=(0, 12))
        self.conn_pills: dict[bool, Pill] = {}
        for is_p2p, text in ((False, "电脑 ↔ 手机"), (True, "电脑互传")):
            pill = Pill(row, text, color=P.ACCENT, font_family=self.font, size=fs(9),
                        height=28)
            pill.pack(side="left", padx=(0, 8))
            pill.bind("<ButtonRelease-1>", lambda e, v=is_p2p: self._set_p2p(v))
            pill.configure(cursor="hand2")
            self.conn_pills[is_p2p] = pill
        self._paint_conn_pills()

        actions = tk.Frame(row, bg=P.CARD)
        actions.pack(side="right")
        self.btn_scan = GhostButton(actions, "扫描本网络", command=self.scan_lan,
                                    width=104, height=30, bg=P.CARD, fg=P.ACCENT,
                                    font=(self.font, fs(9)), color=P.STROKE, radius=9)
        self.btn_scan.pack(side="left", padx=(0, 8))
        GhostButton(actions, "打开文件夹", command=self.open_root, width=104, height=30,
                    bg=P.CARD, fg=P.SUB, font=(self.font, fs(9)), color=P.STROKE,
                    radius=9).pack(side="left")

        # 左列（小屏可滚轮，保证按钮不被裁掉）
        left_wrap = tk.Frame(page, bg=P.BG)
        left_wrap.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        left = _scrollable(left_wrap)
        left.grid_columnconfigure(0, weight=1)

        folder = Card(left, radius=12, pad=12)
        folder.pack(fill="x", pady=(0, 8))
        folder.section("本机文件夹", font=(self.font, fs(11), "bold"))
        self.dir_label = tk.Label(folder.body, text="", bg=P.CARD, fg=P.TEXT,
                                  font=(self.font, fs(10)), wraplength=340, justify="left", anchor="w")
        self.dir_label.pack(anchor="w", pady=(0, 3))
        self.dir_hint = tk.Label(folder.body, text="", bg=P.CARD, fg=P.MUTED,
                                 font=(self.font, fs(8)), anchor="w")
        self.dir_hint.pack(anchor="w", pady=(0, 10))
        brow = tk.Frame(folder.body, bg=P.CARD)
        brow.pack(fill="x")
        GradientButton(brow, "选择文件夹", command=self.pick_folder, width=126, height=32,
                       bg=P.CARD, font=(self.font, fs(9), "bold"), radius=9).pack(side="left")
        GhostButton(brow, "打开", command=self.open_root, width=64, height=32,
                    bg=P.CARD, fg=P.SUB, font=(self.font, fs(9)), color=P.STROKE,
                    radius=9).pack(side="left", padx=(8, 0))

        direction = Card(left, radius=12, pad=12)
        direction.pack(fill="x", pady=(0, 8))
        direction.section("同步方向", font=(self.font, fs(11), "bold"))
        holder = tk.Frame(direction.body, bg=P.CARD)
        holder.pack(fill="x")
        self._tiles: dict[str, DirectionTile] = {}
        for key in (MODE_PUSH, MODE_PULL, MODE_TWO):
            tile = DirectionTile(holder, key, "", "", _mode_colors(key),
                                 bg=P.CARD, font_family=self.font, command=self.set_mode)
            tile.pack(fill="x", pady=(0, 4))
            self._tiles[key] = tile
        self._paint_mode()

        opts = Card(left, radius=12, pad=12)
        opts.pack(fill="x", pady=(0, 8))
        opts.section("选项", font=(self.font, fs(11), "bold"))
        self.cb_delete = CheckBox(opts.body, "删除对端多余的文件",
                                  value=bool(self.cfg.get("mirror_delete")), bg=P.CARD,
                                  command=self._on_option,
                                  hint="镜像效果，只对单向同步生效",
                                  font_family=self.font)
        self.cb_delete.pack(fill="x", pady=(0, 4))
        self.cb_hidden = CheckBox(opts.body, "包含隐藏文件",
                                  value=bool(self.cfg.get("include_hidden")), bg=P.CARD,
                                  command=self._on_option,
                                  hint="以 . 开头的文件和文件夹",
                                  font_family=self.font)
        self.cb_hidden.pack(fill="x", pady=(0, 4))
        self.cb_wifi = CheckBox(opts.body, "只从 WiFi 找设备",
                                value=self.state.discover_mode == "wifi", bg=P.CARD,
                                command=self._on_discover_mode,
                                hint="网线和 WiFi 同时连着时勾上",
                                font_family=self.font)
        self.cb_wifi.pack(fill="x")

        btn_row = tk.Frame(left, bg=P.BG)
        btn_row.pack(fill="x", pady=(2, 0))
        self.btn_preview = GhostButton(btn_row, "预览差异", command=lambda: self.start_sync(True),
                                       width=108, height=44, bg=P.BG, fg=P.SUB,
                                       font=(self.font, fs(10)), color=P.STROKE, radius=11)
        self.btn_preview.pack(side="left")
        self.btn_sync = GradientButton(btn_row, "立即同步", command=lambda: self.start_sync(False),
                                       height=44, bg=P.BG, colors=_mode_colors(self.mode),
                                       font=(self.font, fs(13), "bold"), radius=11)
        self.btn_sync.pack(side="left", fill="x", expand=True, padx=(10, 0))

        # 右列（小屏可滚轮，进度条在计划卡片顶部始终可见）
        right_wrap = tk.Frame(page, bg=P.BG)
        right_wrap.grid(row=1, column=1, sticky="nsew", padx=(8, 0))
        right = _scrollable(right_wrap)
        right.grid_columnconfigure(0, weight=1)

        peers_card = Card(right, radius=12, pad=14)
        self.remote_card = peers_card
        peers_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        phead = tk.Frame(peers_card.body, bg=P.CARD)
        phead.pack(fill="x")
        self.peer_title = tk.Label(phead, text="另一台电脑" if self.state.p2p_mode else "手机",
                                   bg=P.CARD, fg=P.TEXT, font=(self.font, fs(11), "bold"))
        self.peer_title.pack(side="left")
        self.peer_badge = Pill(phead, "0 台", color=P.ACCENT, font_family=self.font, size=fs(8))
        self.peer_badge.pack(side="left", padx=(10, 0))
        peers_card.title_label = self.peer_title
        self.peer_box = tk.Frame(peers_card.body, bg=P.CARD)
        self.peer_box.pack(fill="x", pady=(9, 0))
        self.remote_label = tk.Label(peers_card.body, text="", bg=P.CARD, fg=P.TEXT,
                                     font=(self.font, fs(9)), anchor="w")
        self.remote_label.pack(fill="x", pady=(6, 0))
        self.remote_hint = tk.Label(peers_card.body, text="", bg=P.CARD, fg=P.MUTED,
                                    font=(self.font, fs(8)), anchor="w")
        self.remote_hint.pack(fill="x")

        self.plan_sync = PlanPanel(right, self.font, self.stop_sync, tree_height=self._tree_h)
        self.plan_sync.card.grid(row=1, column=0, sticky="new")
        self._refresh_dir_label()

    # ------------------------------------------------------------ U盘页
    def _build_usb_tab(self, page: tk.Frame) -> None:
        outer = page
        page = _scrollable(outer)
        page.grid_columnconfigure(0, weight=1)
        page.grid_columnconfigure(1, weight=1)

        tk.Label(page, text="U盘摆渡：源电脑「收进U盘」→ 目标电脑「取回本机」，不联网；U盘内自动建同名文件夹",
                 bg=P.BG, fg=P.SUB, font=(self.font, fs(9)), anchor="w").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        # 左：U盘目录 + 本机目录
        left = tk.Frame(page, bg=P.BG)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        left.grid_columnconfigure(0, weight=1)

        ucard = Card(left, radius=12, pad=12)
        ucard.pack(fill="x", pady=(0, 8))
        ucard.section("① U盘中转目录", font=(self.font, fs(11), "bold"))
        drives = removable_drives()
        if drives:
            drow = tk.Frame(ucard.body, bg=P.CARD)
            drow.pack(fill="x", pady=(0, 8))
            tk.Label(drow, text="检测到U盘", bg=P.CARD, fg=P.MUTED,
                     font=(self.font, fs(8))).pack(side="left", padx=(0, 8))
            for drive in drives[:4]:
                pill = Pill(drow, drive, color=P.ACCENT, font_family=self.font, size=fs(8),
                            height=24)
                pill.pack(side="left", padx=(0, 6))
                pill.configure(cursor="hand2")
                pill.bind("<ButtonRelease-1>",
                          lambda e, d=drive: self.set_usb_dir(str(Path(d) / "SynSimplifyData")))
        self.usb_dir_label = tk.Label(ucard.body, text="", bg=P.CARD, fg=P.TEXT,
                                      font=(self.font, fs(10)), wraplength=380, justify="left",
                                      anchor="w")
        self.usb_dir_label.pack(anchor="w", pady=(2, 3))
        self.usb_pick_row = tk.Frame(ucard.body, bg=P.CARD)
        self.usb_pick_row.pack(fill="x", pady=(0, 4))
        self.usb_target_label = tk.Label(ucard.body, text="", bg=P.CARD, fg=P.ACCENT,
                                         font=(self.font, fs(8)), anchor="w",
                                         wraplength=380, justify="left")
        self.usb_target_label.pack(anchor="w", pady=(0, 10))
        ubrow = tk.Frame(ucard.body, bg=P.CARD)
        ubrow.pack(fill="x")
        GradientButton(ubrow, "选择U盘目录", command=self.pick_usb_dir, width=122, height=32,
                       bg=P.CARD, font=(self.font, fs(9), "bold"), radius=9).pack(side="left")
        GhostButton(ubrow, "打开", command=self.open_usb_dir, width=64, height=32,
                    bg=P.CARD, fg=P.SUB, font=(self.font, fs(9)), color=P.STROKE,
                    radius=9).pack(side="left", padx=(8, 0))
        GhostButton(ubrow, "自动识别", command=self.auto_usb_dir, width=88, height=32,
                    bg=P.CARD, fg=P.ACCENT, font=(self.font, fs(9)), color=P.STROKE,
                    radius=9).pack(side="left", padx=(8, 0))

        lcard = Card(left, radius=12, pad=12)
        lcard.pack(fill="x")
        lcard.section("② 这台电脑的文件夹", font=(self.font, fs(11), "bold"))
        self.usb_local_label = tk.Label(lcard.body, text="", bg=P.CARD, fg=P.TEXT,
                                        font=(self.font, fs(10)), wraplength=380, justify="left",
                                        anchor="w")
        self.usb_local_label.pack(anchor="w", pady=(0, 10))
        lbrow = tk.Frame(lcard.body, bg=P.CARD)
        lbrow.pack(fill="x")
        GradientButton(lbrow, "选择文件夹", command=self.pick_folder, width=122, height=32,
                       bg=P.CARD, font=(self.font, fs(9), "bold"), radius=9).pack(side="left")
        GhostButton(lbrow, "打开", command=self.open_root, width=64, height=32,
                    bg=P.CARD, fg=P.SUB, font=(self.font, fs(9)), color=P.STROKE,
                    radius=9).pack(side="left", padx=(8, 0))

        # 右：方向 + 按钮
        right = tk.Frame(page, bg=P.BG)
        right.grid(row=1, column=1, sticky="nsew", padx=(8, 0))
        dcard = Card(right, radius=12, pad=12)
        dcard.pack(fill="x")
        dcard.section("③ 摆渡方向", font=(self.font, fs(11), "bold"))
        dholder = tk.Frame(dcard.body, bg=P.CARD)
        dholder.pack(fill="x")
        self._usb_tiles: dict[str, DirectionTile] = {}
        for key in (MODE_PUSH, MODE_PULL, MODE_TWO):
            tile = DirectionTile(dholder, key, usb_mode_label(key), usb_mode_desc(key),
                                 _mode_colors(key), bg=P.CARD, font_family=self.font,
                                 command=self.set_usb_mode)
            tile.pack(fill="x", pady=(0, 5))
            self._usb_tiles[key] = tile
        self._paint_usb_mode()

        uopt = tk.Frame(dcard.body, bg=P.CARD)
        uopt.pack(fill="x", pady=(10, 12))
        self.cb_usb_mirror = CheckBox(uopt, "删除目标多余的文件",
                                      value=bool(self.cfg.get("usb_mirror")), bg=P.CARD,
                                      command=self._on_usb_option, font_family=self.font)
        self.cb_usb_mirror.pack(side="left", padx=(0, 18))
        self.cb_usb_hidden = CheckBox(uopt, "包含隐藏文件",
                                      value=bool(self.cfg.get("include_hidden")), bg=P.CARD,
                                      command=self._on_usb_option, font_family=self.font)
        self.cb_usb_hidden.pack(side="left")

        ubtn = tk.Frame(dcard.body, bg=P.CARD)
        ubtn.pack(fill="x")
        self.btn_usb_preview = GhostButton(ubtn, "预览差异", command=lambda: self.start_usb_sync(True),
                                           width=108, height=46, bg=P.CARD, fg=P.SUB,
                                           font=(self.font, fs(10)), color=P.STROKE, radius=11)
        self.btn_usb_preview.pack(side="left")
        self.btn_usb_sync = GradientButton(ubtn, "开始摆渡", command=lambda: self.start_usb_sync(False),
                                           height=46, bg=P.CARD, colors=_mode_colors(self.usb_mode),
                                           font=(self.font, fs(13), "bold"), radius=11)
        self.btn_usb_sync.pack(side="left", fill="x", expand=True, padx=(10, 0))
        self._refresh_usb_labels()

        self.plan_usb = PlanPanel(page, self.font, self.stop_sync,
                                  tree_height=min(self._tree_h, 120))
        self.plan_usb.card.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))

    # ------------------------------------------------------------ 设置页 / 日志页
    def _build_settings_tab(self, page: tk.Frame) -> None:
        page.grid_columnconfigure(0, weight=1)
        page.grid_columnconfigure(1, weight=1)

        c1 = Card(page, radius=12, pad=16)
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 12))
        c1.section("连接与发现", font=(self.font, fs(11), "bold"))
        self.cb_p2p = CheckBox(c1.body, "电脑互传模式", value=self.state.p2p_mode,
                               bg=P.CARD, command=self._on_p2p_mode,
                               hint="两台电脑之间直连，一端开启即可自动发现对方",
                               font_family=self.font)
        self.cb_p2p.pack(fill="x", pady=(0, 12))
        self.cb_wifi2 = CheckBox(c1.body, "只从 WiFi 找设备",
                                 value=self.state.discover_mode == "wifi", bg=P.CARD,
                                 command=self._on_discover_mode,
                                 hint="网线和 WiFi 同时连着时勾上，广播只走无线网卡",
                                 font_family=self.font)
        self.cb_wifi2.pack(fill="x", pady=(0, 14))
        self.addr_info = tk.Label(c1.body, text="", bg=P.CARD, fg=P.SUB,
                                  font=(self.font, fs(9)), justify="left", anchor="w")
        self.addr_info.pack(fill="x", pady=(0, 10))
        GhostButton(c1.body, "扫描本网络", command=self.scan_lan, width=116, height=32,
                    bg=P.CARD, fg=P.ACCENT, font=(self.font, fs(9)), color=P.STROKE,
                    radius=9).pack(anchor="w")

        c2 = Card(page, radius=12, pad=16)
        c2.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=(0, 12))
        c2.section("同步选项", font=(self.font, fs(11), "bold"))
        self.cb_delete2 = CheckBox(c2.body, "删除对端多余的文件",
                                   value=bool(self.cfg.get("mirror_delete")), bg=P.CARD,
                                   command=self._on_option,
                                   hint="镜像效果，只对单向同步生效，慎用",
                                   font_family=self.font)
        self.cb_delete2.pack(fill="x", pady=(0, 12))
        self.cb_hidden2 = CheckBox(c2.body, "包含隐藏文件",
                                   value=bool(self.cfg.get("include_hidden")), bg=P.CARD,
                                   command=self._on_option,
                                   hint="以 . 开头的文件和文件夹",
                                   font_family=self.font)
        self.cb_hidden2.pack(fill="x", pady=(0, 14))
        c2.section("外观", font=(self.font, fs(11), "bold"))
        row = tk.Frame(c2.body, bg=P.CARD)
        row.pack(fill="x")
        self.btn_theme2 = GhostButton(row, "切换深色模式" if P.THEME == "light" else "切换浅色模式",
                                      command=self._toggle_theme, width=140, height=32,
                                      bg=P.CARD, fg=P.SUB, font=(self.font, fs(9)),
                                      color=P.STROKE, radius=9)
        self.btn_theme2.pack(side="left")

        c3 = Card(page, radius=12, pad=16)
        c3.grid(row=1, column=0, columnspan=2, sticky="ew")
        c3.section("关于", font=(self.font, fs(11), "bold"))
        tk.Label(
            c3.body,
            text=f"{APP_NAME} v{APP_VER} · 协议 v{PROTO_VER} · 发现端口 {DISCOVERY_PORT} / HTTP {self.port}\n"
                 f"程序目录：{app_dir()}\n"
                 "U盘摆渡完全在本机进行，不启服务、不占端口；设置可随U盘便携保存。",
            bg=P.CARD, fg=P.SUB, font=(self.font, fs(9)), justify="left", anchor="w").pack(anchor="w")

    def _build_log_tab(self, page: tk.Frame) -> None:
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)
        card = Card(page, radius=12, pad=16)
        card.grid(row=0, column=0, sticky="nsew")
        head = tk.Frame(card.body, bg=P.CARD)
        head.pack(fill="x")
        card.section("运行日志", font=(self.font, fs(11), "bold"))
        GhostButton(head, "清空", command=self.clear_log, width=64, height=28,
                    bg=P.CARD, fg=P.SUB, font=(self.font, fs(8)), color=P.STROKE,
                    radius=8).pack(side="right")
        self.log_text = tk.Text(card.body, bg=P.CARD2, fg=P.TEXT, relief="flat",
                                highlightthickness=1, highlightbackground=P.STROKE,
                                font=(self.font, fs(9)), wrap="word", height=24)
        self.log_text.pack(fill="both", expand=True)
        self.log_text.configure(state="disabled")
        for line in self._logs:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", line + "\n")
            self.log_text.configure(state="disabled")
        self.log_text.see("end")

    # ------------------------------------------------------------ 主题与选项卡
    def _toggle_theme(self) -> None:
        name = toggle_theme()
        update_config(theme=name)
        self._rebuilding = True
        self._build()
        self._dark_titlebar()
        self._select_tab(self.tab)
        self._rebuilding = False
        self._sync_labels()
        self._refresh_peers()
        self._paint_conn_pills()
        self._paint_mode()
        self._paint_usb_mode()
        self.set_footer("已切换到" + ("深色" if name == "dark" else "浅色") + "模式")

    def _refresh_addr(self) -> None:
        text = f"{local_ip()}:{self.port}"
        if hasattr(self, "addr_btn"):
            self.addr_btn.set_text(text)
        if hasattr(self, "side_addr"):
            self.side_addr.configure(text=text)
        if hasattr(self, "addr_info"):
            self.addr_info.configure(
                text=f"服务地址：{text}（点右上角地址可复制）\n发现端口：UDP {DISCOVERY_PORT} · 协议 v{PROTO_VER}")

    def _sync_labels(self) -> None:
        p2p = self.state.p2p_mode
        self.subtitle_label.configure(
            text="同一 WiFi · 电脑互传" if p2p else "同一 WiFi · 电脑 ↔ 手机 / U盘摆渡")
        self._paint_conn_pills()
        self.peer_title.configure(text="另一台电脑" if p2p else "手机")
        self.remote_card.title_label.configure(
            text="对方电脑文件夹" if p2p else "手机文件夹 · 对端")
        self._refresh_dir_label()
        self.plan_sync.empty_hint.configure(
            text=("选中另一台电脑和文件夹后，点「立即同步」" if p2p
                  else "选中手机和设备文件夹后，点「立即同步」"))
        for key, tile in self._tiles.items():
            badge = "稳" if key == MODE_TWO else ("" if p2p else
                    ("推荐" if key == MODE_PUSH else ""))
            tile.set_labels(mode_label(key, p2p), mode_desc(key, p2p), badge)
        self._paint_mode()

    def _paint_conn_pills(self) -> None:
        for is_p2p, pill in self.conn_pills.items():
            pill.set(solid=(is_p2p == self.state.p2p_mode))

    def _refresh_usb_labels(self) -> None:
        self.usb_dir_label.configure(text=short_path(self.usb_dir, 52) if self.usb_dir
                                     else "还没选U盘目录")
        self.usb_local_label.configure(text=short_path(str(self.state.get_root()), 52))
        if hasattr(self, "usb_pick_row"):
            for child in self.usb_pick_row.winfo_children():
                child.destroy()
        if self.usb_dir:
            target = usb_target_dir(self.usb_dir, self.state.get_root(), self.usb_name)
            self.usb_target_label.configure(text=f"实际同步到：{target}")
            if hasattr(self, "usb_pick_row"):
                try:
                    children = sorted(
                        [p for p in Path(self.usb_dir).iterdir() if p.is_dir()],
                        key=lambda p: p.stat().st_mtime, reverse=True)
                except OSError:
                    children = []
                if children:
                    tk.Label(self.usb_pick_row, text="U盘内文件夹", bg=P.CARD, fg=P.MUTED,
                             font=(self.font, fs(8))).pack(side="left", padx=(0, 6))
                    names = [p.name for p in children[:4]]
                    if target.name not in names:
                        names.insert(0, target.name)
                    for name in names:
                        pill = Pill(self.usb_pick_row, name, color=P.ACCENT,
                                    font_family=self.font, size=fs(8), height=24,
                                    solid=(name == target.name))
                        pill.pack(side="left", padx=(0, 5))
                        pill.configure(cursor="hand2")
                        pill.bind("<ButtonRelease-1>",
                                  lambda e, n=name: self.set_usb_name(n))
        else:
            self.usb_target_label.configure(text="")
        self._paint_usb_mode()

    def set_usb_name(self, name: str) -> None:
        clean = Path(str(name or "").replace("\\", "/")).name
        if clean in (".", ".."):
            clean = ""
        self.usb_name = clean
        update_config(usb_name=clean)
        self._refresh_usb_labels()
        if clean:
            self.set_footer(f"U盘内文件夹：{clean}")

    def _paint_usb_mode(self) -> None:
        for key, tile in self._usb_tiles.items():
            tile.set_selected(key == self.usb_mode)
        if hasattr(self, "btn_usb_sync"):
            self.btn_usb_sync.set_colors(_mode_colors(self.usb_mode))

    def _paint_mode(self) -> None:
        for key, tile in self._tiles.items():
            tile.set_selected(key == self.mode)
        if hasattr(self, "btn_sync"):
            self.btn_sync.set_colors(_mode_colors(self.mode))
        if hasattr(self, "plan_sync"):
            self.plan_sync.progress.set_colors(_mode_colors(self.mode))

    # ------------------------------------------------------------ 文件夹与选项
    def _refresh_dir_label(self) -> None:
        path = str(self.state.get_root())
        self.dir_label.configure(text=short_path(path, 48))
        try:
            is_default = Path(path).resolve() == default_root().resolve()
        except OSError:
            is_default = False
        default_hint = ("默认文件夹 · 对方电脑会同步到这里" if self.state.p2p_mode
                        else "默认文件夹 · 手机端会同步到这里")
        self.dir_hint.configure(text=default_hint if is_default
                                else "自定义文件夹 · 可随时切换")
        if hasattr(self, "usb_local_label"):
            self.usb_local_label.configure(text=short_path(path, 52))
        if hasattr(self, "usb_target_label"):
            self._refresh_usb_labels()

    def pick_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=str(self.state.get_root()),
                                         title="选择要同步的电脑文件夹")
        if chosen:
            self.state.set_root(chosen)
            self._refresh_dir_label()
            update_config(root=chosen)
            self.set_footer(f"本机文件夹已切换：{chosen}")

    def open_root(self) -> None:
        self._open_path(str(self.state.get_root()))

    def pick_usb_dir(self) -> None:
        initial = self.usb_dir or (removable_drives()[0] if removable_drives() else str(app_dir()))
        chosen = filedialog.askdirectory(initialdir=initial, title="选择U盘上的中转文件夹")
        if chosen:
            self.set_usb_dir(chosen)

    def open_usb_dir(self) -> None:
        if self.usb_dir:
            self._open_path(self.usb_dir)
        else:
            self.set_footer("还没选U盘中转目录")

    def set_usb_dir(self, path: str) -> None:
        self.usb_dir = path
        self.usb_name = ""
        self._refresh_usb_labels()
        update_config(usb_dir=path, usb_name="")
        self.set_footer(f"U盘中转目录：{path}")

    def auto_usb_dir(self) -> None:
        found = default_usb_dir()
        if found:
            self.set_usb_dir(found)
        else:
            self.set_footer("没自动识别到U盘，请手动点「选择U盘目录」")

    def _open_path(self, path: str) -> None:
        try:
            if sys.platform == "win32":
                os.startfile(path)  # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:  # noqa: BLE001
            self.set_footer(f"打不开：{exc}")

    def copy_address(self) -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.addr_btn.cget("text"))
            self.set_footer("地址已复制，可在手机端「手动连接」里粘贴")
        except Exception:
            pass

    def set_mode(self, key: str) -> None:
        if key not in MODE_COLORS:
            return
        self.mode = key
        self._paint_mode()
        p2p = self.state.p2p_mode
        self.set_footer(f"{mode_label(key, p2p)}：{mode_desc(key, p2p)}")
        update_config(mode=key)

    def set_usb_mode(self, key: str) -> None:
        if key not in MODE_COLORS:
            return
        self.usb_mode = key
        self._paint_usb_mode()
        self.set_footer(f"{usb_mode_label(key)}：{usb_mode_desc(key)}")
        update_config(usb_mode=key)

    def _on_option(self, _value: bool) -> None:
        mirror, hidden = self.cb_delete.value, self.cb_hidden.value
        self.cb_delete2.set_value(mirror)
        self.cb_hidden2.set_value(hidden)
        self.cb_usb_hidden.set_value(hidden)
        update_config(mirror_delete=mirror, include_hidden=hidden)
        self.set_footer("选项已保存")

    def _on_usb_option(self, _value: bool) -> None:
        hidden = self.cb_usb_hidden.value
        self.cb_hidden.set_value(hidden)
        self.cb_hidden2.set_value(hidden)
        update_config(usb_mirror=self.cb_usb_mirror.value, include_hidden=hidden)
        self.set_footer("U盘摆渡选项已保存")

    def _on_discover_mode(self, value: bool) -> None:
        self.state.discover_mode = "wifi" if value else "auto"
        self.cb_wifi.set_value(value)
        self.cb_wifi2.set_value(value)
        update_config(discover_mode=self.state.discover_mode)
        self.set_footer("找设备方式：只从 WiFi 网卡广播" if value
                        else "找设备方式：所有网卡都广播")

    def _set_p2p(self, value: bool) -> None:
        if self.state.p2p_mode == bool(value):
            return
        self.cb_p2p.set_value(value)
        self._on_p2p_mode(value)

    def _on_p2p_mode(self, value: bool) -> None:
        """切换电脑互传：清掉旧候选，立刻按新角色重新发现。"""
        self.state.p2p_mode = bool(value)
        update_config(p2p_mode=self.state.p2p_mode, peer_id="")
        self.selected_peer_id = ""
        self.state.peers.clear()
        self.peers = []
        self._peer_sig = None
        self._last_status = ""
        self._sync_labels()
        self._render_peers(force=True)
        self.set_footer("电脑互传已开启：另一台电脑也打开并开启后会自动互相发现"
                        if value else "已切回电脑 ↔ 手机同步")

    def current_peer(self) -> dict | None:
        for peer in self.peers:
            if peer["id"] == self.selected_peer_id:
                return peer
        return None

    def select_peer(self, pid: str) -> None:
        self.selected_peer_id = pid
        update_config(peer_id=pid)
        self._render_peers(force=True)
        peer = self.current_peer()
        if peer:
            self.set_footer(f"已选择 {peer['name']} · {peer['ip']}:{peer['port']}")

    def scan_lan(self) -> None:
        """广播被路由器 / 防火墙拦掉时，直接扫网段上的 37131 端口找手机。"""
        if self.state.p2p_mode:
            self.set_footer("电脑互传不用扫描：两台电脑都开启后会自动发现对方")
            return
        if self._scanning:
            return
        self._scanning = True
        self.btn_scan.set_enabled(False)
        self.btn_scan.set_text("扫描中…")
        self.set_footer("正在扫描当前网段找手机，约 3~8 秒…")

        def work() -> None:
            hits: list[dict] = []
            try:
                hits = lanscan.scan()
            except Exception as exc:  # noqa: BLE001
                self.state.events.put(("warn", {"text": f"扫描失败：{exc}"}))
            finally:
                self._scanning = False
            for hit in hits:
                self.state.note_peer(hit["ip"], {
                    "name": hit["name"], "id": hit["id"],
                    "port": hit["port"], "root": hit.get("root", ""),
                })
            self.state.events.put(("scan", {"count": len(hits)}))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ 设备列表
    def _refresh_peers(self) -> None:
        peers = self.state.peers_online()
        self.peers = peers
        sig = tuple((p["id"], p["name"], p["ip"], p["port"], p["root"]) for p in peers)
        if sig != self._peer_sig:
            self._peer_sig = sig
            self._render_peers()
        self.peer_badge.set(text=f"{len(peers)} 台")

        known = {p["id"] for p in peers}
        if peers and (not self.selected_peer_id or (
                self.selected_peer_id not in known and len(peers) == 1)):
            self.selected_peer_id = peers[0]["id"]
            update_config(peer_id=peers[0]["id"])
            self._render_peers(force=True)

        online = bool(peers)
        noun = "另一台电脑" if self.state.p2p_mode else "手机"
        name = peers[0]["name"] if len(peers) == 1 else ""
        text = f"已连接 · {name}" if name else (
            f"已连接 · {len(peers)} 台{noun}" if peers else f"等待{noun}连接")
        if text != self._last_status:
            self._last_status = text
            self.status_pill.set(text=text, color=P.OK if online else P.WARN)
            if hasattr(self, "side_status"):
                self.side_status.configure(text=text, fg=P.OK if online else P.WARN)

        peer = self.current_peer()
        if peer:
            root = peer.get("root") or ""
            self.remote_label.configure(
                text=short_path(root, 42) if root else f"{noun}上还没选文件夹")
            self.remote_hint.configure(text=f"{peer['name']} · {peer['ip']}:{peer['port']}")
        elif peers:
            self.remote_label.configure(text=f"上面选一台{noun}")
            self.remote_hint.configure(text=f"有多台{noun}时，点一台作为同步对象")
        else:
            self.remote_label.configure(text=f"连上{noun}后显示")
            self.remote_hint.configure(text=f"{noun}上可以随时换一个文件夹")

        if not peers:
            self._nudge_footer()

    def _nudge_footer(self) -> None:
        ip = self.state.last_discover_ip
        fresh = bool(ip) and (time.time() - self.state.last_discover_at) < 8
        if fresh:
            text = f"收到 {ip} 的广播但握手没成功 —— 多半是防火墙拦了 TCP {self.port}"
        elif netinfo.wireless_down() and not [n for n in netinfo.nics() if n.wireless]:
            text = "无线网卡未连接 WiFi：手机走 WiFi 的话，两边不在同一个网络"
        else:
            text = ""
        if text and text != self._nudge:
            self._nudge = text
            self.set_footer(text)
        elif not text:
            self._nudge = ""

    def _render_peers(self, force: bool = False) -> None:
        for child in self.peer_box.winfo_children():
            child.destroy()

        if not self.peers:
            hint = ("等待另一台电脑…  两边都打开 SynSimplify 并开启「电脑互传模式」"
                    if self.state.p2p_mode
                    else "等待手机连接…  同一 WiFi 打开 SynSimplify App")
            tk.Label(self.peer_box, text=hint, bg=P.CARD, fg=P.MUTED,
                     font=(self.font, fs(9)), anchor="w").pack(fill="x", padx=4, pady=8)
            return

        for peer in self.peers[:4]:
            selected = peer["id"] == self.selected_peer_id
            bg = P.TINT if selected else P.CARD2
            border = P.ACCENT if selected else P.STROKE
            row = tk.Frame(self.peer_box, bg=bg, highlightbackground=border,
                           highlightthickness=1, cursor="hand2")
            row.pack(fill="x", pady=(0, 5))

            avatar = Avatar(row, peer["name"], peer.get("hue") or 185, 32, bg)
            avatar.pack(side="left", padx=(9, 10), pady=6)

            col = tk.Frame(row, bg=bg)
            col.pack(side="left", fill="x", expand=True, pady=5)
            tk.Label(col, text=peer["name"], bg=bg, fg=P.TEXT,
                     font=(self.font, fs(9), "bold"), anchor="w").pack(fill="x")
            sub = f"{peer['ip']}:{peer['port']} · {short_path(peer.get('root', '') or '未选文件夹', 32)}"
            tk.Label(col, text=sub, bg=bg, fg=P.MUTED,
                     font=(self.font, fs(8)), anchor="w").pack(fill="x")

            tk.Label(row, text="同步对象" if selected else "选这台", bg=bg,
                     fg=P.ACCENT if selected else P.SUB,
                     font=(self.font, fs(8), "bold" if selected else "normal")).pack(side="right", padx=12)

            pid = peer["id"]
            for widget in (row, avatar, col):
                widget.bind("<Button-1>", lambda e, v=pid: self.select_peer(v))
            for child in col.winfo_children():
                child.bind("<Button-1>", lambda e, v=pid: self.select_peer(v))

    # ------------------------------------------------------------ 同步启动
    def _reset_run_state(self, panel: PlanPanel) -> None:
        self.running = True
        self.dry_run = False
        self.run_panel = panel
        self.counts = {"up": 0, "down": 0, "skip": 0, "fail": 0}
        self.plan_iids.clear()
        self.total_bytes = 0
        self.done_bytes = 0
        self.cur_rel = ""
        self.cur_done = 0
        self.cur_total = 0
        self.inflight = {}
        self._ui_dirty = False
        self._last_paint = 0.0
        self._started_at = time.perf_counter()
        self._clear_tree(panel)
        panel.empty_hint.place_forget()
        panel.progress.set_value(0)
        panel.file_label.configure(text="正在扫描文件夹…")
        panel.bytes_label.configure(text="")
        panel.btn_stop.grid()
        panel.badge.set(text="准备中", color=P.WARN)
        for key in ("up", "down", "skip", "spend"):
            panel.stat_labels[key].configure(text="—")
        self.state.reset_sync(self.usb_mode if panel is self.plan_usb else self.mode)
        self.state.cancel.clear()

    def start_sync(self, dry: bool = False) -> None:
        if self.running:
            return
        noun = "另一台电脑" if self.state.p2p_mode else "手机"
        peer = self.current_peer()
        if peer is None:
            self.set_footer(f"先等{noun}连上，或在设备列表里选中一台{noun}")
            return
        if not peer.get("port"):
            self.set_footer(f"这台{noun}没有报告同步端口，请把程序重新打开一次")
            return

        self._reset_run_state(self.plan_sync)
        self.dry_run = dry
        self.plan_sync.file_label.configure(
            text="正在读取对方电脑文件列表…" if self.state.p2p_mode
                 else "正在读取手机文件列表…")
        self.btn_sync.set_enabled(False)
        self.btn_sync.set_text("预览中…" if dry else "同步中…")
        self.btn_preview.set_enabled(False)

        client = PeerClient(peer["ip"], peer["port"])
        client.device_name = self.state.name or socket.gethostname()
        client.device_id = self.state.host_id
        runner = SyncRunner(
            client, self.state.get_root(), peer.get("root", ""), self.mode,
            mirror_delete=self.cb_delete.value, include_hidden=self.cb_hidden.value,
            on_event=lambda kind, payload: self.state.events.put((kind, payload)),
            cancel=self.state.cancel, dry_run=dry,
        )

        def work() -> None:
            try:
                runner.run()
            except Exception as exc:  # noqa: BLE001
                self.state.events.put(("fatal", {"text": f"{type(exc).__name__}: {exc}"}))
            finally:
                client.close()

        threading.Thread(target=work, daemon=True).start()

    def start_usb_sync(self, dry: bool = False) -> None:
        if self.running:
            return
        if not self.usb_dir:
            self.set_footer("先选一个U盘中转目录")
            return
        if not self.usb_mode:
            return
        local_root = self.state.get_root()
        self._reset_run_state(self.plan_usb)
        self.dry_run = dry
        self.plan_sync_badge_init()
        self.btn_usb_sync.set_enabled(False)
        self.btn_usb_sync.set_text("预览中…" if dry else "摆渡中…")
        self.btn_usb_preview.set_enabled(False)
        self.set_footer("U盘摆渡不需要网络，正在比对本机与U盘…")

        def work() -> None:
            try:
                run_usb_sync(local_root, self.usb_dir, self.usb_mode,
                             mirror_delete=self.cb_usb_mirror.value,
                             include_hidden=self.cb_usb_hidden.value,
                             on_event=lambda kind, payload: self.state.events.put((kind, payload)),
                             cancel=self.state.cancel, dry_run=dry,
                             sub_name=self.usb_name)
            except Exception as exc:  # noqa: BLE001
                self.state.events.put(("fatal", {"text": f"{type(exc).__name__}: {exc}"}))

        threading.Thread(target=work, daemon=True).start()

    def plan_sync_badge_init(self) -> None:
        text = {
            MODE_PUSH: "本机 → U盘",
            MODE_PULL: "U盘 → 本机",
            MODE_TWO: "双向合并",
        }.get(self.usb_mode, "U盘摆渡")
        self.plan_usb.file_label.configure(text=f"{text} · 正在扫描…")

    def stop_sync(self) -> None:
        if self.running:
            self.state.cancel.set()
            self.set_footer("正在停止…")

    def _clear_tree(self, panel: PlanPanel) -> None:
        for iid in panel.tree.get_children():
            panel.tree.delete(iid)

    def _reset_buttons(self) -> None:
        self.running = False
        self.run_panel = None
        if hasattr(self, "btn_sync"):
            self.btn_sync.set_enabled(True)
            self.btn_sync.set_text("立即同步")
            self.btn_sync.set_colors(_mode_colors(self.mode))
            self.btn_preview.set_enabled(True)
        if hasattr(self, "btn_usb_sync"):
            self.btn_usb_sync.set_enabled(True)
            self.btn_usb_sync.set_text("开始摆渡")
            self.btn_usb_sync.set_colors(_mode_colors(self.usb_mode))
            self.btn_usb_preview.set_enabled(True)
        if hasattr(self, "plan_sync"):
            self.plan_sync.btn_stop.grid_remove()
        if hasattr(self, "plan_usb"):
            self.plan_usb.btn_stop.grid_remove()

    # ------------------------------------------------------------ 事件
    def _op_labels(self, p2p: bool | None = None, usb: bool = False) -> dict:
        if usb:
            return {
                "push": ("→ U盘", "push"), "pull": ("→ 本机", "pull"),
                "del_remote": ("删U盘", "del"), "del_local": ("删本机", "del"),
                "mkdir_remote": ("目录", "dir"), "mkdir_local": ("目录", "dir"),
                "skip": ("跳过", "skip"), "same": ("已相同", "same"),
            }
        if p2p is None:
            p2p = self.state.p2p_mode
        return {
            "push": ("↑ 到对方" if p2p else "↓ 到手机", "push"),
            "pull": ("↓ 到本机" if p2p else "↑ 到电脑", "pull"),
            "del_remote": (("删除对方" if p2p else "删除手机"), "del"),
            "del_local": (("删除本机" if p2p else "删除电脑"), "del"),
            "mkdir_remote": ("目录", "dir"),
            "mkdir_local": ("目录", "dir"),
            "skip": ("跳过", "skip"),
            "same": ("已相同", "same"),
        }

    def _on_op_row(self, op: dict, index: int, panel: PlanPanel, p2p: bool | None) -> str:
        kind = op["op"]
        label, tag = self._op_labels(p2p, self._usb_running).get(kind, (kind, "same"))
        state_text = "待传输" if kind in ("push", "pull") else op.get("why", "")
        size = human_size(op.get("s", 0)) if kind in ("push", "pull") else ""
        iid = str(index)
        panel.tree.insert("", "end", iid=iid,
                          values=(label, op.get("p", ""), size, state_text), tags=(tag,))
        return iid

    def _handle_event(self, kind: str, payload: dict) -> None:
        panel = self.run_panel or (self.plan_usb if self.tab == "usb" else self.plan_sync)
        if kind == "phase":
            panel.file_label.configure(text=short_path(payload.get("text", ""), 60))
            self._append_log("· " + payload.get("text", ""))
        elif kind in ("warn", "info"):
            self.set_footer(payload.get("text", ""))
        elif kind == "scan":
            self.btn_scan.set_text("扫描本网络")
            self.btn_scan.set_enabled(True)
            self._refresh_peers()
            count = int(payload.get("count", 0) or 0)
            self.set_footer(f"扫描完成：找到 {count} 台手机" if count else
                            "没扫到手机：确认手机也连着同一个路由器，或换个网段再试")
        elif kind == "peer":
            self.remote_label.configure(text=short_path(payload.get("root", ""), 42))
        elif kind == "plan":
            self._apply_plan(payload.get("ops", []), panel)
        elif kind == "op_start":
            self._apply_op_start(payload, panel)
        elif kind == "op_progress":
            self._apply_op_progress(payload, panel)
        elif kind == "op_done":
            self._apply_op_done(payload, panel)
        elif kind == "op_fail":
            self._apply_op_fail(payload, panel)
        elif kind == "finish":
            self._apply_finish(payload, panel)
        elif kind == "fatal":
            self.set_footer(f"同步失败：{payload.get('text', '')}")
            self._append_log("× 同步失败：" + payload.get("text", ""))
            self._reset_buttons()
            self.state.set_status("error")
        elif kind == "root":
            self._refresh_dir_label()

    def _apply_plan(self, ops: list[dict], panel: PlanPanel) -> None:
        self._clear_tree(panel)
        self.plan_iids.clear()
        self.done_bytes = 0
        self.total_bytes = sum(op.get("s", 0) for op in ops if op["op"] in ("push", "pull"))
        moved = [op for op in ops if op["op"] in ("push", "pull")]
        dirs = [op for op in ops if op["op"] in ("mkdir_remote", "mkdir_local")]
        visible = [op for op in ops if op["op"] not in ("same", "mkdir_remote", "mkdir_local")]
        p2p = self.state.p2p_mode
        for index, op in enumerate(visible[:MAX_ROWS]):
            iid = self._on_op_row(op, index, panel, p2p)
            self.plan_iids[op["p"]] = iid
        todo = len(moved) + len([o for o in ops if o["op"] in ("del_remote", "del_local")])
        panel.badge.set(text=(f"{todo} 项 · {human_size(self.total_bytes)}" if todo else "无需同步"),
                        color=P.MINT if todo else P.OK)
        bits = [f"计划：{len(moved)} 个文件", human_size(self.total_bytes)]
        if dirs:
            bits.append(f"目录 {len(dirs)}")
        bits.append(f"跳过 {len(ops) - len(moved)}")
        if len(visible) > MAX_ROWS:
            bits.append(f"列表仅显示前 {MAX_ROWS} 项")
        panel.file_label.configure(text=" · ".join(bits))
        if self.dry_run:
            self.set_footer("这是预览，没有动任何文件；确认后点「立即同步」")
        if visible:
            panel.empty_hint.place_forget()
            panel.tree.see("0")
        else:
            panel.empty_hint.configure(text="两边完全一致，没有需要同步的文件")
            panel.empty_hint.place(relx=0.5, rely=0.5, anchor="center")
        self._ui_dirty = True

    @property
    def _usb_running(self) -> bool:
        return self.running and self.run_panel is self.plan_usb

    def _apply_op_start(self, op: dict, panel: PlanPanel) -> None:
        kind = op["op"]
        rel = op.get("p", "")
        size = int(op.get("s", 0))
        if kind in ("push", "pull"):
            self.inflight[rel] = (0, size)
            panel.file_label.configure(text=short_path(rel, 60))
        iid = self.plan_iids.get(rel)
        if iid is None:
            return
        labels = self._op_labels(self.state.p2p_mode, self._usb_running)
        label = labels.get(kind, (kind, "same"))[0]
        text_size = human_size(op.get("s", 0)) if kind in ("push", "pull") else ""
        panel.tree.item(iid, values=(label, rel, text_size, "传输中 0%"))
        try:
            panel.tree.see(iid)
        except tk.TclError:
            pass

    def _apply_op_progress(self, payload: dict, panel: PlanPanel) -> None:
        rel = payload.get("p", "")
        done = int(payload.get("done", 0))
        total = int(payload.get("total", 0))
        if rel in self.inflight or total:
            self.inflight[rel] = (done, total or self.inflight.get(rel, (0, 0))[1])
        self.cur_rel = rel
        pct = int(done * 100 / total) if total else 0
        iid = self.plan_iids.get(rel)
        if iid is not None:
            values = list(panel.tree.item(iid, "values"))
            if len(values) == 4:
                values[3] = f"传输中 {pct}%"
                panel.tree.item(iid, values=values)
        self._ui_dirty = True

    def _apply_op_done(self, payload: dict, panel: PlanPanel) -> None:
        rel = payload.get("p", "")
        iid = self.plan_iids.get(rel)
        kind = payload.get("op", "")
        ms = payload.get("ms", 0)
        if kind == "push":
            self.counts["up"] += 1
        elif kind == "pull":
            self.counts["down"] += 1
        elif kind == "skip":
            self.counts["skip"] += 1
        if iid is not None:
            values = list(panel.tree.item(iid, "values"))
            if len(values) == 4:
                if kind in ("push", "pull"):
                    values[3] = f"完成 · {ms:.0f} ms"
                elif kind in ("del_remote", "del_local"):
                    values[3] = "已删除"
                elif kind == "mkdir_remote":
                    values[3] = "已创建（对方）" if not self._usb_running else "已创建（U盘）"
                elif kind == "mkdir_local":
                    values[3] = "已创建（本机）"
                elif kind == "skip":
                    values[3] = payload.get("why") or "跳过"
                panel.tree.item(iid, values=values, tags=("done",))
        if kind in ("push", "pull"):
            self.inflight.pop(rel, None)
            self.done_bytes += int(payload.get("bytes", 0) or 0)
        if kind not in ("mkdir_remote", "mkdir_local"):
            self._append_log(f"+ {kind}  {rel}")
        self._ui_dirty = True

    def _apply_op_fail(self, payload: dict, panel: PlanPanel) -> None:
        self.counts["fail"] += 1
        rel = payload.get("p", "")
        self.inflight.pop(rel, None)
        iid = self.plan_iids.get(rel)
        if iid is not None:
            values = list(panel.tree.item(iid, "values"))
            if len(values) == 4:
                values[3] = "失败：" + str(payload.get("error", ""))[:60]
                panel.tree.item(iid, values=values, tags=("fail",))
        self._append_log(f"× {rel}  {payload.get('error', '')}")
        self.set_footer(f"{rel} 失败：{payload.get('error', '')}")
        self._ui_dirty = True

    def _apply_finish(self, payload: dict, panel: PlanPanel) -> None:
        stats = payload.get("stats", {})
        self._finish_stats = stats
        self._reset_buttons()
        elapsed = float(stats.get("elapsed", 0))
        self.done_bytes = int(stats.get("up_bytes", 0)) + int(stats.get("down_bytes", 0))
        self.cur_total = 0
        self.cur_done = 0
        self.inflight.clear()
        ratio = (self.done_bytes / self.total_bytes) if self.total_bytes else 1.0
        panel.progress.set_value(max(0.0, min(1.0, ratio)))
        self.counts["up"] = int(stats.get("up_files", 0))
        self.counts["down"] = int(stats.get("down_files", 0))
        self.counts["skip"] = int(stats.get("skip", 0))
        self.counts["fail"] = int(stats.get("fail", 0))
        self._paint_stats(panel)
        self._paint_progress(panel)

        up, down, fail = self.counts["up"], self.counts["down"], self.counts["fail"]
        speed = float(stats.get("speed", 0))
        if payload.get("dry"):
            panel.file_label.configure(text="预览完成，没有改动任何文件")
            panel.badge.set(text="预览", color=P.WARN)
            self.set_footer("预览完成：确认方向没问题再点开始同步")
        else:
            text = f"完成 · 上行 {up} · 下行 {down}" + (
                f" · 失败 {fail}（详情见运行日志）" if fail else "")
            panel.file_label.configure(text=text)
            panel.badge.set(text="同步完成" if not fail else "部分失败",
                            color=P.OK if not fail else P.ERR)
            self.set_footer(f"{text} · 用时 {elapsed:.1f}s · 平均 {speed:.1f} MB/s")
            if fail:
                try:
                    for iid in panel.tree.get_children():
                        if "fail" in panel.tree.item(iid, "tags"):
                            panel.tree.see(iid)
                            break
                except tk.TclError:
                    pass
        self._append_log(f"= 完成：上行 {up} / 下行 {down} / 失败 {fail} · {elapsed:.1f}s")
        self._flush_log()
        self.state.set_status("done" if not fail else "error")

    def _paint_progress(self, panel: PlanPanel) -> None:
        in_flight = sum(min(d, t or d) for d, t in self.inflight.values())
        done = self.done_bytes + in_flight
        total = self.total_bytes
        ratio = (done / total) if total else (0.0 if self.running else 1.0)
        ratio = max(0.0, min(1.0, ratio))
        panel.progress.set_value(ratio)
        panel.pct_label.configure(text=f"{int(ratio * 100)}%",
                                  fg=P.MUTED if (not self.running and not total) else P.ACCENT)
        spent = max(0.001, time.perf_counter() - self._started_at) if self.running else 0.0
        speed = (done / 1024 / 1024) / spent if spent else 0.0
        bits = []
        if total:
            bits.append(f"{human_size(done)} / {human_size(total)}")
        if self.running and speed > 0.05:
            bits.append(f"{speed:.1f} MB/s")
        panel.bytes_label.configure(text=" · ".join(bits))

    def _paint_stats(self, panel: PlanPanel) -> None:
        spent = time.perf_counter() - self._started_at if self._started_at else 0.0
        panel.stat_labels["up"].configure(text=str(self.counts["up"]))
        panel.stat_labels["down"].configure(text=str(self.counts["down"]))
        panel.stat_labels["skip"].configure(text=str(self.counts["skip"]))
        panel.stat_labels["spend"].configure(text=f"{spent:.0f}s" if spent else "—")

    # ------------------------------------------------------------ 日志与状态栏
    def _append_log(self, text: str) -> None:
        line = time.strftime("%H:%M:%S") + "  " + text
        self._logs.append(line)
        if len(self._logs) > 600:
            self._logs.pop(0)
        self._log_buffer.append(line)
        if len(self._log_buffer) > 600:
            self._log_buffer = self._log_buffer[-600:]

    def _flush_log(self) -> None:
        if not self._log_buffer:
            return
        if hasattr(self, "log_text"):
            chunk = "\n".join(self._log_buffer) + "\n"
            self._log_buffer.clear()
            try:
                self.log_text.configure(state="normal")
                self.log_text.insert("end", chunk)
                total_lines = int(self.log_text.index("end-1c").split(".")[0])
                if total_lines > 600:
                    self.log_text.delete("1.0", f"{total_lines - 600}.0")
                self.log_text.configure(state="disabled")
                self.log_text.see("end")
            except tk.TclError:
                pass
        else:
            self._log_buffer.clear()

    def clear_log(self) -> None:
        self._logs.clear()
        self._log_buffer.clear()
        if hasattr(self, "log_text"):
            self.log_text.configure(state="normal")
            self.log_text.delete("1.0", "end")
            self.log_text.configure(state="disabled")

    def set_footer(self, text: str) -> None:
        try:
            self.footer_label.configure(text=text)
            if text and (not self._logs or not self._logs[-1].endswith(text)):
                self._append_log(text)
        except Exception:
            pass

    # ------------------------------------------------------------ 轮询
    def _poll(self) -> None:
        delay = 150
        if not self._rebuilding:
            processed = 0
            while processed < 200:
                try:
                    kind, payload = self.state.events.get_nowait()
                except queue.Empty:
                    break
                self._handle_event(kind, payload)
                processed += 1
            if processed >= 200 and not self.state.events.empty():
                delay = 15   # 还有积压事件，尽快继续处理，但把界面刷新机会让出来
            self._refresh_peers()
            now = time.perf_counter()
            if self._ui_dirty and self.running and self.run_panel is not None:
                if now - self._last_paint >= 0.08:
                    self._paint_progress(self.run_panel)
                    self._paint_stats(self.run_panel)
                    self._ui_dirty = False
                    self._last_paint = now
            elif self._ui_dirty and not self.running:
                self._ui_dirty = False
            self._flush_log()
        self.root.after(delay, self._poll)

    def run(self) -> None:
        self.root.mainloop()
