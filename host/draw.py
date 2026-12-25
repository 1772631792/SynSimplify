# -*- coding: utf-8 -*-
"""手绘圆角组件：卡片、渐变/胶囊按钮、进度条、方向卡片、复选框、头像。

Tkinter 没有圆角，这里统一用 Canvas 画出来；颜色全部取自 theme.P，支持浅色/深色切换。
"""

from __future__ import annotations

import colorsys
import math
import tkinter as tk
import tkinter.font as tkfont

from theme import P, fs

WHITE = "#FFFFFF"


# ------------------------------------------------------------------ 颜色工具
def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def rgb_to_hex(rgb) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(c)))) for c in rgb[:3])


def blend(a: str, b: str, t: float) -> str:
    ca, cb = hex_to_rgb(a), hex_to_rgb(b)
    return rgb_to_hex([ca[i] + (cb[i] - ca[i]) * t for i in range(3)])


def mix_bg(color: str, alpha: float, base: str) -> str:
    """把 color 以 alpha 透明度压到 base 上，模拟半透明填充。"""
    return blend(base, color, max(0.0, min(1.0, alpha)))


def hsl_color(hue: float, sat: float = 0.66, light: float = 0.6) -> str:
    r, g, b = colorsys.hls_to_rgb((hue % 360) / 360.0, light, sat)
    return rgb_to_hex((r * 255, g * 255, b * 255))


def initial_of(name: str) -> str:
    text = (name or "").strip()
    if not text:
        return "?"
    first = text[0]
    return first.upper() if first.isascii() and first.isalpha() else first


def _round_rect(canvas: tk.Canvas, x0, y0, x1, y1, r, fill: str, outline: str = "",
                width: int = 1, tags: str = "") -> None:
    r = max(0, min(r, (x1 - x0) // 2, (y1 - y0) // 2))
    points = [
        x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r,
        x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1,
        x0, y1, x0, y1 - r, x0, y0 + r, x0, y0,
    ]
    canvas.create_polygon(points, smooth=True, splinesteps=12,
                          fill=fill, outline=outline, width=width, tags=tags)


# ------------------------------------------------------------------ 渐变底
def gradient_fill(canvas: tk.Canvas, x0, y0, x1, y1, c1, c2,
                  horizontal: bool = True, steps: int | None = None,
                  tags: str = "grad") -> None:
    span = (x1 - x0) if horizontal else (y1 - y0)
    if span <= 0:
        return
    steps = steps or max(10, min(220, int(span // 6) or 10))
    for i in range(steps):
        t = i / max(1, steps - 1)
        color = blend(c1, c2, t)
        if horizontal:
            a = x0 + span * i / steps
            b = x0 + span * (i + 1) / steps + 1.5
            canvas.create_rectangle(a, y0, b, y1, fill=color, outline="", tags=tags)
        else:
            a = y0 + span * i / steps
            b = y0 + span * (i + 1) / steps + 1.5
            canvas.create_rectangle(x0, a, x1, b, fill=color, outline="", tags=tags)


def _corner_masks(canvas: tk.Canvas, x0, y0, x1, y1, r, bg: str, tags="grad") -> None:
    """四个角用 chord 盖掉，比逐像素算圆角快得多。"""
    corners = (
        (x0 - 1, y0 - 1, x0 + 2 * r + 1, y0 + 2 * r + 1, 180),
        (x1 - 2 * r - 1, y0 - 1, x1 + 1, y0 + 2 * r + 1, 270),
        (x1 - 2 * r - 1, y1 - 2 * r - 1, x1 + 1, y1 + 1, 0),
        (x0 - 1, y1 - 2 * r - 1, x0 + 2 * r + 1, y1 + 1, 90),
    )
    for cx0, cy0, cx1, cy1, start in corners:
        canvas.create_arc(cx0, cy0, cx1, cy1, start=start, extent=90, style=tk.CHORD,
                          fill=bg, outline=bg, tags=tags)


def gradient_round(canvas: tk.Canvas, width: int, height: int, radius: int,
                   c1: str, c2: str, bg: str, horizontal: bool = True,
                   tags: str = "grad") -> None:
    """在画布 0,0,width,height 上画一块渐变圆角矩形。

    逐列（或逐行）按圆弧方程算上下/左右内缩，不需要四角遮盖，圆角干净无锯齿边。
    """
    canvas.delete(tags)
    w, h = max(2, int(width)), max(2, int(height))
    r = max(0, min(radius, h // 2, w // 2))
    if r <= 0:
        gradient_fill(canvas, 0, 0, w, h, c1, c2, horizontal, tags=tags)
        return

    def edge_inset(d: float) -> float:
        return r - math.sqrt(max(0.0, r * r - max(0.0, r - d) ** 2))

    if horizontal:
        step = 2 if w <= 400 else 3
        for x in range(0, w, step):
            x1 = min(w, x + step)
            top = 0.0
            if x < r:
                top = edge_inset(x)
            elif x1 > w - r:
                top = edge_inset(w - x1)
            color = blend(c1, c2, (x + x1) / (2 * w))
            canvas.create_rectangle(x, top, x1 + 1, h - top,
                                    fill=color, outline="", tags=tags)
    else:
        step = 2 if h <= 400 else 3
        for y in range(0, h, step):
            y1 = min(h, y + step)
            left = 0.0
            if y < r:
                left = edge_inset(y)
            elif y1 > h - r:
                left = edge_inset(h - y1)
            color = blend(c1, c2, (y + y1) / (2 * h))
            canvas.create_rectangle(left, y, w - left, y1 + 1,
                                    fill=color, outline="", tags=tags)


def gradient_strip(canvas: tk.Canvas, width: int, height: int, c1: str, c2: str,
                   bg: str) -> None:
    canvas.delete("all")
    gradient_fill(canvas, 0, 0, max(width, 2), height, c1, c2, True, tags="strip")


# ------------------------------------------------------------------ 圆角卡片
class Card(tk.Frame):
    """白色圆角卡片：Canvas 画底和轻投影，body 是内容容器，高度随内容自适应。"""

    def __init__(self, parent, radius: int = 12, pad: int = 16,
                 bg: str | None = None, outline: str | None = None,
                 shadow: bool = True):
        outer_bg = parent.cget("bg") or P.BG
        super().__init__(parent, bg=outer_bg)
        self._outer_bg = outer_bg
        self._radius = radius
        self._pad = pad
        self._shadow = shadow
        self._fill = bg or P.CARD
        self._outline = outline or P.STROKE

        self.canvas = tk.Canvas(self, bg=outer_bg, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=self._fill)
        self._win = self.canvas.create_window(pad, pad, window=self.body, anchor="nw")

        self.canvas.bind("<Configure>", self._fit)
        self.body.bind("<Configure>", self._fit)
        self.after_idle(self._fit)

    def _fit(self, _event=None) -> None:
        w = max(80, self.canvas.winfo_width())
        self.body.update_idletasks()
        need_h = self.body.winfo_reqheight()
        if need_h <= 0:
            return
        total_h = need_h + self._pad * 2
        if abs(self.canvas.winfo_height() - total_h) > 1:
            self.canvas.configure(height=total_h)
        self.canvas.coords(self._win, self._pad, self._pad)
        self.canvas.itemconfigure(self._win, width=max(40, w - self._pad * 2))
        self._paint()

    def _paint(self) -> None:
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        if w < 6 or h < 6:
            return
        self.canvas.delete("card")
        r = self._radius
        if self._shadow:
            _round_rect(self.canvas, 0, 2, w - 1, h + 1, r, fill=P.SHADOW, tags="card")
        _round_rect(self.canvas, 0, 0, w - 1, h - 2, r,
                    fill=self._fill, outline=self._outline, tags="card")
        self.canvas.tag_lower("card")

    def refresh(self) -> None:
        """主题切换后重画底色。"""
        self._outer_bg = self.master.cget("bg") or P.BG
        self.configure(bg=self._outer_bg)
        self.canvas.configure(bg=self._outer_bg)
        self._fill = P.CARD
        self._outline = P.STROKE
        self.body.configure(bg=P.CARD)
        for child in self.body.winfo_children():
            _recolor_tree(child)
        self._fit()

    def section(self, text: str, font=None):
        """卡片内的青绿色小标题。"""
        label = tk.Label(self.body, text=text, bg=self._fill, fg=P.ACCENT,
                         font=font or (P.FONT_NAME, fs(11), "bold"),
                         anchor="w")
        label.pack(anchor="w", pady=(0, 5))
        return label


def _recolor_tree(widget, card_bg: str | None = None) -> None:
    """主题切换时，把标签/Frame 的背景与前景统一刷一遍。"""
    try:
        bg = widget.cget("bg")
    except Exception:
        return
    base = card_bg or P.CARD
    if isinstance(widget, (tk.Label, tk.Frame, tk.Canvas)):
        if bg in _OLD_BGS:
            widget.configure(bg=base)
    for child in widget.winfo_children():
        _recolor_tree(child, base)


_OLD_BGS: set[str] = set()


# ------------------------------------------------------------------ 按钮
class GradientButton(tk.Canvas):
    def __init__(self, parent, text: str, command=None, height: int = 40,
                 bg: str | None = None, colors: tuple[str, str] | None = None,
                 font=None, width: int = 0,
                 text_color: str = WHITE, radius: int | None = None):
        self._parent = parent
        super().__init__(parent, height=height, width=width, bg=bg or (parent.cget("bg") or P.BG),
                         highlightthickness=0, bd=0, takefocus=0, cursor="hand2")
        self._text = text
        self._command = command
        self._colors = colors or (P.ACCENT, P.ACCENT2)
        self._font = font or (P.FONT_NAME, fs(10), "bold")
        self._text_color = text_color
        self._radius = height // 2 if radius is None else radius
        self._enabled = True
        self._hover = False
        self._cw = width or 180
        self._ch = height
        self.bind("<Configure>", self._on_configure)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def _on_configure(self, event) -> None:
        self._cw = max(2, event.width)
        self._ch = max(2, event.height)
        self._draw()

    def _on_enter(self, _event) -> None:
        self._hover = True
        self._draw()

    def _on_leave(self, _event) -> None:
        self._hover = False
        self._draw()

    def _on_press(self, _event) -> None:
        if self._enabled:
            self._hover = False
            self._draw(pressed=True)

    def _on_release(self, _event) -> None:
        if not self._enabled:
            return
        self._hover = True
        self._draw()
        if self._command:
            self._command()

    def set_enabled(self, value: bool) -> None:
        self._enabled = bool(value)
        self.configure(cursor="hand2" if value else "arrow")
        self._draw()

    def set_text(self, text: str) -> None:
        self._text = text
        self._draw()

    def set_colors(self, colors: tuple[str, str]) -> None:
        self._colors = colors
        self._draw()

    def refresh(self) -> None:
        self.configure(bg=self._parent.cget("bg") or P.BG)
        self._colors = (P.ACCENT, P.ACCENT2)
        self._draw()

    def _draw(self, pressed: bool = False) -> None:
        self.delete("all")
        bg = self._parent.cget("bg") or P.BG
        if self._enabled:
            c1, c2 = self._colors
            if self._hover:
                c1, c2 = blend(c1, WHITE, 0.10), blend(c2, WHITE, 0.10)
            if pressed:
                c1, c2 = blend(c1, "#000000", 0.14), blend(c2, "#000000", 0.14)
            text_color = self._text_color
            outline = ""
        else:
            c1 = c2 = mix_bg(P.MUTED, 0.28, bg)
            text_color = WHITE if P is not None else MUTED_FALLBACK
            outline = ""
        r = min(self._radius, self._ch // 2, self._cw // 2)
        gradient_round(self, self._cw, self._ch, r, c1, c2, bg)
        self.create_text(self._cw // 2, self._ch // 2, text=self._text,
                         fill=text_color, font=self._font)


MUTED_FALLBACK = "#93A4B6"


class GhostButton(tk.Canvas):
    def __init__(self, parent, text: str, command=None, height: int = 34,
                 bg: str | None = None, fg: str | None = None,
                 font=None, width: int = 0, color: str | None = None,
                 radius: int = 10):
        self._parent = parent
        super().__init__(parent, height=height, width=width, bg=bg or (parent.cget("bg") or P.BG),
                         highlightthickness=0, bd=0, takefocus=0, cursor="hand2")
        self._text = text
        self._command = command
        self._fg = fg or P.SUB
        self._font = font or (P.FONT_NAME, fs(9))
        self._cw = width or 90
        self._ch = height
        self._hover = False
        self._color = color or P.STROKE
        self._radius = radius
        self._enabled = True
        self.bind("<Configure>", self._on_configure)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonRelease-1>", self._on_release)

    def _on_configure(self, event) -> None:
        self._cw = max(2, event.width)
        self._ch = max(2, event.height)
        self._draw()

    def _on_enter(self, _event) -> None:
        self._hover = True
        self._draw()

    def _on_leave(self, _event) -> None:
        self._hover = False
        self._draw()

    def _on_release(self, _event) -> None:
        if self._enabled and self._command:
            self._command()

    def set_text(self, text: str) -> None:
        self._text = text
        self._draw()

    def set_enabled(self, value: bool) -> None:
        self._enabled = bool(value)
        self._hover = False
        self.configure(cursor="hand2" if value else "arrow")
        self._draw()

    def refresh(self) -> None:
        self.configure(bg=self._parent.cget("bg") or P.BG)
        self._fg = P.SUB
        self._color = P.STROKE
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        bg = self._parent.cget("bg") or P.BG
        r = min(self._radius, self._ch // 2, self._cw // 2)
        if self._hover and self._enabled:
            fill = mix_bg(P.ACCENT, 0.08, P.CARD)
            outline = mix_bg(P.ACCENT, 0.45, P.STROKE)
        else:
            fill = P.CARD
            outline = self._color
        _round_rect(self, 0, 0, self._cw - 1, self._ch - 1, r,
                    fill=fill, outline=outline)
        self.create_text(self._cw // 2, self._ch // 2, text=self._text,
                         fill=self._fg if self._enabled else P.MUTED, font=self._font)


# ------------------------------------------------------------------ 进度条
class ProgressBar(tk.Canvas):
    def __init__(self, parent, height: int = 10, bg: str | None = None,
                 colors: tuple[str, str] | None = None, width: int = 0):
        super().__init__(parent, height=height, width=width,
                         bg=bg or (parent.cget("bg") or P.BG),
                         highlightthickness=0, bd=0, takefocus=0)
        self._parent = parent
        self._colors = colors or (P.ACCENT, P.ACCENT2)
        self._value = 0.0
        self._cw = width or 300
        self._ch = height
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event) -> None:
        self._cw = max(2, event.width)
        self._ch = max(2, event.height)
        self._draw()

    def set_value(self, value: float) -> None:
        value = max(0.0, min(1.0, float(value)))
        if abs(value - self._value) < 0.002 and value not in (0.0, 1.0):
            return
        self._value = value
        self._draw()

    def set_colors(self, colors: tuple[str, str]) -> None:
        self._colors = colors
        self._draw()

    def refresh(self) -> None:
        self.configure(bg=self._parent.cget("bg") or P.BG)
        self._colors = (P.ACCENT, P.ACCENT2)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        bg = self._parent.cget("bg") or P.BG
        r = self._ch // 2
        _round_rect(self, 0, 0, self._cw - 1, self._ch - 1, r,
                    fill=P.CARD2, outline=P.STROKE, tags="track")
        if self._value <= 0:
            return
        fill_w = max(self._ch, int((self._cw - 1) * self._value))
        c1, c2 = self._colors
        gradient_round(self, fill_w, self._ch - 1, r, c1, c2, P.CARD2, tags="bar")


# ------------------------------------------------------------------ 头像
class Avatar(tk.Canvas):
    def __init__(self, parent, name: str, hue: int, size: int = 36, bg: str | None = None,
                 icon: bool = True):
        base_bg = bg or (parent.cget("bg") or P.CARD)
        super().__init__(parent, width=size, height=size, bg=base_bg,
                         highlightthickness=0, bd=0, takefocus=0)
        self._parent = parent
        self._name = name
        self._hue = hue
        self._size = size
        self._icon = icon
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        size = self._size
        base = hsl_color(self._hue, 0.55, 0.52 if P.THEME == "light" else 0.48)
        top = hsl_color(self._hue, 0.65, 0.66 if P.THEME == "light" else 0.60)
        self.create_oval(0, 0, size - 1, size - 1, fill=base, outline="")
        self.create_oval(2, 2, size - 3, int(size * 0.70), fill=top, outline="")
        if self._icon:
            s = size / 42.0
            self.create_rectangle(13 * s, 8 * s, 29 * s, 34 * s,
                                  outline=WHITE, width=max(1, int(round(2 * s))), fill="")
            self.create_rectangle(16 * s, 12 * s, 26 * s, 28 * s, fill="#EAF2FF", outline="")
            self.create_oval(19 * s, 29.5 * s, 23 * s, 31.5 * s, fill=WHITE, outline="")
        else:
            self.create_text(size // 2, size // 2, text=initial_of(self._name), fill=WHITE,
                             font=(P.FONT_NAME, max(8, int(size * 0.38)), "bold"))

    def refresh(self) -> None:
        self.configure(bg=self._parent.cget("bg") or P.CARD)
        self._draw()


# ------------------------------------------------------------------ 复选框
class CheckBox(tk.Frame):
    def __init__(self, parent, text: str, value: bool = False, bg: str | None = None,
                 command=None, hint: str = "", font_family: str | None = None, font_size: int = 10):
        base = bg or (parent.cget("bg") or P.CARD)
        super().__init__(parent, bg=base)
        self._base = base
        self._value = bool(value)
        self._command = command
        self._text = text
        self._hint = hint
        font_family = font_family or P.FONT_NAME
        self._font_family = font_family
        self._font_size = fs(font_size)

        self.box = tk.Canvas(self, width=20, height=20, bg=base,
                             highlightthickness=0, bd=0, takefocus=0, cursor="hand2")
        self.box.pack(side="left", pady=(1, 0))

        col = tk.Frame(self, bg=base)
        col.pack(side="left", fill="x", expand=True, padx=(10, 0))
        self.label = tk.Label(col, text=text, bg=base, fg=P.TEXT,
                              font=(font_family, self._font_size), anchor="w", cursor="hand2")
        self.label.pack(fill="x")
        self.hint_label = None
        if hint:
            self.hint_label = tk.Label(col, text=hint, bg=base, fg=P.MUTED,
                                       font=(font_family, fs(8)), anchor="w", cursor="hand2")
            self.hint_label.pack(fill="x", pady=(1, 0))

        for widget in (self, self.box, col, self.label, self.hint_label):
            if widget is not None:
                widget.bind("<Button-1>", self._toggle)
        self._draw()

    @property
    def value(self) -> bool:
        return self._value

    def set_value(self, value: bool, notify: bool = False) -> None:
        self._value = bool(value)
        self._draw()
        if notify and self._command:
            self._command(self._value)

    def _toggle(self, _event=None) -> None:
        self._value = not self._value
        self._draw()
        if self._command:
            self._command(self._value)

    def refresh(self) -> None:
        self.configure(bg=self._base)
        self.box.configure(bg=self._base)
        for w in (self.label, self.hint_label):
            if w is not None:
                w.configure(bg=self._base, fg=P.TEXT if w is self.label else P.MUTED)
        self._draw()

    def _draw(self) -> None:
        self.box.delete("all")
        if self._value:
            _round_rect(self.box, 1, 1, 19, 19, 6, fill=P.ACCENT, outline=P.ACCENT)
            self.box.create_line(5.5, 10, 8.5, 13, 14.5, 6.5, fill=WHITE, width=2,
                                 capstyle=tk.ROUND, joinstyle=tk.ROUND)
        else:
            _round_rect(self.box, 1, 1, 19, 19, 6, fill=P.CARD, outline=P.STROKE)


# ------------------------------------------------------------------ 方向卡片
class DirectionTile(tk.Frame):
    """一行可点的方向选项，选中时浅青底 + 左侧青绿条。"""

    def __init__(self, parent, key: str, title: str, subtitle: str,
                 colors: tuple[str, str] | None = None, badge: str = "",
                 bg: str | None = None, font_family: str | None = None, command=None):
        base = bg or (parent.cget("bg") or P.CARD)
        super().__init__(parent, bg=base)
        self.key = key
        self._base = base
        self._colors = colors or (P.ACCENT, P.ACCENT2)
        self._selected = False
        self._command = command
        font_family = font_family or P.FONT_NAME
        self._font_family = font_family

        self.outer = tk.Frame(self, bg=base, highlightthickness=0)
        self.outer.pack(fill="x", expand=True, pady=2)

        self.bar = tk.Canvas(self.outer, width=4, height=48, bg=base, highlightthickness=0, bd=0)
        self.bar.pack(side="left", fill="y")

        self.icon = tk.Canvas(self.outer, width=32, height=32, bg=base,
                              highlightthickness=0, bd=0)
        self.icon.pack(side="left", padx=(10, 10), pady=4)

        self.col = tk.Frame(self.outer, bg=base)
        self.col.pack(side="left", fill="x", expand=True, pady=4)
        self.title_label = tk.Label(self.col, text=title, bg=base, fg=P.TEXT,
                                    font=(font_family, fs(10), "bold"), anchor="w")
        self.title_label.pack(fill="x")
        self.sub_label = tk.Label(self.col, text=subtitle, bg=base, fg=P.MUTED,
                                  font=(font_family, fs(8)), anchor="w")
        self.sub_label.pack(fill="x", pady=(1, 0))

        self.right = tk.Frame(self.outer, bg=base)
        self.right.pack(side="right", padx=(6, 12))
        self.badge = tk.Label(self.right, text=badge, bg=base, fg=P.ACCENT,
                              font=(font_family, fs(8), "bold"))
        if badge:
            self.badge.pack(anchor="e")
        self.radio = tk.Canvas(self.right, width=18, height=18, bg=base,
                               highlightthickness=0, bd=0)
        self.radio.pack(anchor="e", pady=(4, 0))

        targets = [self, self.outer, self.bar, self.icon, self.col,
                   self.title_label, self.sub_label, self.right, self.badge, self.radio]
        for widget in targets:
            widget.bind("<Button-1>", self._click)
            widget.configure(cursor="hand2")

        self._draw()

    def _click(self, _event=None) -> None:
        if self._command:
            self._command(self.key)

    def set_selected(self, value: bool) -> None:
        self._selected = bool(value)
        self._draw()

    def set_labels(self, title: str, subtitle: str, badge: str = "") -> None:
        self.title_label.configure(text=title)
        self.sub_label.configure(text=subtitle)
        if badge:
            self.badge.configure(text=badge)
            self.badge.pack(anchor="e")

    def refresh(self) -> None:
        self._colors = (P.ACCENT, P.ACCENT2)
        self._draw()

    def _draw(self) -> None:
        if self._selected:
            bg = P.TINT
            border = mix_bg(P.ACCENT, 0.35, P.STROKE)
        else:
            bg = self._base
            border = P.STROKE
        self.outer.configure(highlightbackground=border, highlightthickness=1)
        for widget in (self, self.outer, self.col, self.right, self.icon, self.bar, self.radio):
            widget.configure(bg=bg)
        for widget in (self.title_label, self.sub_label, self.badge):
            widget.configure(bg=bg)
        self.title_label.configure(fg=P.TEXT)
        self.sub_label.configure(fg=P.SUB)
        self.badge.configure(fg=P.ACCENT)

        self.bar.delete("all")
        if self._selected:
            bar_h = max(54, self.bar.winfo_height())
            gradient_fill(self.bar, 0, 0, 4, bar_h, self._colors[0], self._colors[1],
                          horizontal=False, steps=20, tags="bar")

        self.icon.delete("all")
        c1, c2 = self._colors if self._selected else (mix_bg(P.ACCENT, 0.16, P.CARD),
                                                      mix_bg(P.ACCENT2, 0.16, P.CARD))
        fg = WHITE if self._selected else P.ACCENT
        gradient_round(self.icon, 32, 32, 10, c1, c2, bg)
        self.icon.create_text(16, 16, text="↓" if self.key == "push" else "↑"
                              if self.key == "pull" else "⇅",
                              fill=fg, font=(self._font_family, fs(13), "bold"))

        self.radio.delete("all")
        if self._selected:
            self.radio.create_oval(1, 1, 17, 17, outline=P.ACCENT, width=2)
            self.radio.create_oval(6, 6, 12, 12, fill=P.ACCENT, outline="")
        else:
            self.radio.create_oval(1, 1, 17, 17, outline=P.STROKE, width=2)


# ------------------------------------------------------------------ 小胶囊标签
class Pill(tk.Canvas):
    def __init__(self, parent, text: str, color: str | None = None,
                 bg: str | None = None, font_family: str | None = None,
                 size: int = 9, padx: int = 11, height: int = 26,
                 solid: bool = False):
        self._parent = parent
        self._text = text
        self._color = color
        self._bg = bg
        self._solid = solid
        font_family = font_family or P.FONT_NAME
        self._font_family = font_family
        self._font_size = fs(size)
        self._padx = padx
        self._font = tkfont.Font(family=font_family, size=self._font_size, weight="bold")
        w = max(44, int(self._font.measure(text)) + padx * 2)
        super().__init__(parent, width=w, height=height, bg=parent.cget("bg") or P.BG,
                         highlightthickness=0, bd=0, takefocus=0)
        self._cw, self._ch = w, height
        self.bind("<Configure>", lambda e: self._set_size(e.width, e.height))
        self._draw()

    def _set_size(self, w: int, h: int) -> None:
        self._cw, self._ch = max(2, w), max(2, h)
        self._draw()

    def configure(self, **kwargs):
        if "text" in kwargs:
            self._text = kwargs.pop("text")
            self._font = tkfont.Font(family=self._font_family,
                                     size=self._font_size, weight="bold")
            self._cw = max(44, int(self._font.measure(self._text)) + self._padx * 2)
            self.configure(width=self._cw)
        return super().configure(**kwargs)

    def set(self, text: str | None = None, color: str | None = None,
            solid: bool | None = None) -> None:
        if text is not None and text != self._text:
            self.configure(text=text)
        if color is not None:
            self._color = color
        if solid is not None:
            self._solid = solid
        self._draw()

    def refresh(self) -> None:
        self.configure(bg=self._parent.cget("bg") or P.BG)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        bg = self._parent.cget("bg") or P.BG
        color = self._color or P.ACCENT
        if self._solid:
            fill, fg = color, WHITE
        else:
            fill, fg = mix_bg(color, 0.12, P.CARD), color
        r = min(self._ch // 2, self._cw // 2)
        _round_rect(self, 0, 0, self._cw - 1, self._ch - 1, r, fill=fill, outline="")
        self.create_text(self._cw // 2, self._ch // 2, text=self._text,
                         fill=fg, font=self._font)


def dot(canvas: tk.Canvas, x: int, y: int, color: str, r: int = 4) -> None:
    canvas.create_oval(x - r, y - r, x + r, y + r, fill=color, outline="")


__all__ = [
    "Card", "GradientButton", "GhostButton", "ProgressBar", "Avatar", "CheckBox",
    "DirectionTile", "Pill", "blend", "mix_bg", "hsl_color", "initial_of",
    "gradient_fill", "gradient_round", "gradient_strip", "_round_rect", "dot",
    "WHITE",
]
