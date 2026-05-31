# -*- coding: utf-8 -*-
"""
widgets.py — 재사용 가능한 커스텀 UI 컴포넌트들.

각 컴포넌트는 CTkFrame 또는 CTkButton을 상속한 클래스이고,
app.py에서 import해서 레이아웃에 끼워넣어 쓴다.

목차
    1. VideoCard       좌측 목록의 영상 카드 (썸네일+제목+채널+랭킹)
    2. TabButton       밑줄 인디케이터 탭 버튼
    3. _draw_icon      Pillow로 line icon 그려서 CTkImage 반환
    4. NavSidebar      좌측 narrow 아이콘 nav (VS Code 스타일)
    5. FeaturedHero    Welcome의 "오늘의 1위" 큰 카드
    6. MiniVideoCard   가로 row 안의 작은 카드
    7. HorizontalRow   제목 + 가로 스크롤 카드 row
"""

import math
import textwrap
import tkinter as tk
import customtkinter as ctk

try:
    from PIL import Image, ImageDraw, ImageTk
    PIL_OK = True
except ImportError:
    PIL_OK = False

from config import *


# ── 1. 영상 카드 (좌측 패널) ─────────────────────────────────────────────────
class VideoCard(ctk.CTkFrame):
    """썸네일 + 제목 + 채널 + (선택적) 랭킹 번호."""

    def __init__(self, master, idx, entry, on_click, on_hover, rank=None):
        super().__init__(
            master,
            fg_color=SURFACE,
            corner_radius=14,
            border_width=1,
            border_color=BORDER,
            cursor="hand2",
        )
        self.idx       = idx
        self.entry     = entry
        self.on_click  = on_click
        self.selected  = False
        self._photo    = None
        self.rank      = rank

        self._build()
        self._bind_events(on_hover)

    def _build(self):
        # 전체 카드 높이 = 썸네일 + 위아래 padding 8px = CARD_THUMB_H + 16
        ROW_H = CARD_THUMB_H + 16

        # 좌측 액센트 바 (얇음, 카드 높이만큼)
        self.accent_bar = tk.Frame(self, bg=SURFACE, width=2)
        self.accent_bar.pack(side="left", fill="y")

        row = ctk.CTkFrame(self, fg_color="transparent", height=ROW_H)
        row.pack(side="left", fill="both", expand=True)
        row.pack_propagate(False)   # 높이 강제

        # 랭킹 번호 (트렌딩 모드만) — height 명시로 row 늘리는 버그 방지
        if self.rank is not None:
            rank_col = ctk.CTkFrame(
                row, fg_color="transparent",
                width=26, height=ROW_H,
            )
            rank_col.pack(side="left", padx=(4, 0))
            rank_col.pack_propagate(False)
            color = TEXT if self.rank == 1 else (TEXT_2 if self.rank <= 3 else TEXT_3)
            ctk.CTkLabel(
                rank_col, text=str(self.rank),
                font=(FONT_FAMILY, 15, "bold"), text_color=color,
            ).place(relx=0.5, rely=0.5, anchor="center")

        # 썸네일
        tbox = ctk.CTkFrame(
            row, fg_color=SURFACE_3,
            width=CARD_THUMB_W, height=CARD_THUMB_H,
            corner_radius=6,
        )
        tbox.pack(side="left", padx=(6, 10), pady=8)
        tbox.pack_propagate(False)

        self.thumb_lbl = tk.Label(tbox, bg=SURFACE_3, relief="flat",
                                   highlightthickness=0, bd=0)
        self.thumb_lbl.place(relx=0, rely=0, relwidth=1, relheight=1)

        # 재생시간 배지
        dur = self._fmt_dur(self.entry.get("duration"))
        self.dur_chip = tk.Label(
            tbox, text=f" {dur} ", bg="#0f172a", fg="white",
            font=(FONT_FAMILY, 9), bd=0,
        )
        self.dur_chip.place(relx=1.0, rely=1.0, anchor="se", x=-3, y=-3)

        # 텍스트 컬럼 — height 지정으로 row 정확히 맞춤
        col = ctk.CTkFrame(row, fg_color="transparent", height=ROW_H)
        col.pack(side="left", fill="both", expand=True, padx=(0, 10), pady=6)
        col.pack_propagate(False)

        # wraplength: SIDEBAR_W(400) - card padx(16) - accent(2) - rank(30) - thumb(120) - col padx(10) = 222
        wrap = 218 if self.rank is not None else 244
        short_w = 50 if self.rank is not None else 58

        title = self.entry.get("title", "(제목 없음)")
        self.title_lbl = ctk.CTkLabel(
            col,
            text=textwrap.shorten(title, width=short_w, placeholder="…"),
            font=(FONT_FAMILY, 13, "bold"), text_color=TEXT,
            anchor="nw", justify="left", wraplength=wrap,
        )
        self.title_lbl.pack(anchor="w", fill="x", pady=(2, 0))

        channel = self.entry.get("channel") or self.entry.get("uploader") or ""
        self.ch_lbl = ctk.CTkLabel(
            col, text=channel, font=(FONT_FAMILY, 11), text_color=TEXT_2,
            anchor="w",
        )
        self.ch_lbl.pack(anchor="w", pady=(3, 0))

    def _bind_events(self, on_hover):
        click = lambda _e: self.on_click(self.idx)
        self._bind_recursive(self, click)
        self.bind("<Enter>", lambda _e: on_hover(self.idx, True))
        self.bind("<Leave>", lambda _e: on_hover(self.idx, False))

    def _bind_recursive(self, widget, fn):
        try: widget.bind("<Button-1>", fn)
        except Exception: pass
        for c in widget.winfo_children():
            self._bind_recursive(c, fn)

    def set_thumbnail(self, photo):
        if photo is None: return
        self._photo = photo
        try:
            self.thumb_lbl.configure(image=photo, width=0, height=0)
        except Exception:
            pass

    def set_hover(self, hover):
        if self.selected: return
        self.configure(
            fg_color=BRAND_BG if hover else SURFACE,
            border_color=BORDER_HOV if hover else BORDER,
        )

    def set_selected(self, selected):
        self.selected = selected
        if selected:
            self.configure(
                fg_color=BRAND_BG_2, border_color=BRAND_BORDER, border_width=2,
            )
            self.accent_bar.configure(bg=BRAND, width=3)
        else:
            self.configure(
                fg_color=SURFACE, border_color=BORDER, border_width=1,
            )
            self.accent_bar.configure(bg=SURFACE)

    @staticmethod
    def _fmt_dur(sec):
        if not sec: return "--:--"
        s = int(sec); h = s // 3600; m = (s % 3600) // 60; s = s % 60
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ── 2. 탭 버튼 (밑줄 인디케이터) ─────────────────────────────────────────────
class TabButton(ctk.CTkFrame):
    """텍스트 + 활성 시 하단 보라 라인."""
    def __init__(self, master, text, command):
        super().__init__(master, fg_color="transparent")
        self.cmd = command

        self.btn = ctk.CTkButton(
            self, text=text, command=command,
            width=120, height=34,
            font=F_BODY_B, corner_radius=8,
            fg_color="transparent", hover_color=SURFACE_3,
            text_color=TEXT_2, border_width=0,
        )
        self.btn.pack(fill="x", padx=2)

        # 하단 인디케이터 (활성 시만 보라색)
        self.indicator = ctk.CTkFrame(self, fg_color="transparent",
                                        height=3, corner_radius=2)
        self.indicator.pack(fill="x", padx=14, pady=(2, 0))

    def set_active(self, active):
        if active:
            self.btn.configure(text_color=TEXT, fg_color="transparent")
            self.indicator.configure(fg_color=TEXT)
        else:
            self.btn.configure(text_color=TEXT_3, fg_color="transparent")
            self.indicator.configure(fg_color="transparent")


# ── 3. 아이콘 드로잉 (Pillow) ────────────────────────────────────────────────
def _hex2rgba(h, alpha=255):
    h = h.lstrip("#")
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4)) + (alpha,)


def _draw_icon(kind, size=22, color="#475569"):
    """간단한 아이콘을 Pillow로 그려서 CTkImage 반환 (HighDPI 대응)."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = _hex2rgba(color)

    if kind == "home":
        # 지붕 (삼각형)
        d.polygon([(size//2, 2), (2, size//2 + 1), (size-2, size//2 + 1)],
                  outline=c, width=2)
        # 본체
        d.rectangle([5, size//2, size-5, size-3], outline=c, width=2)

    elif kind == "search":
        # 돋보기 원
        d.ellipse([2, 2, size-9, size-9], outline=c, width=2)
        # 손잡이
        d.line([(size-10, size-10), (size-3, size-3)], fill=c, width=2)

    elif kind == "download":
        # 화살표 줄기
        d.line([(size//2, 3), (size//2, size-9)], fill=c, width=2)
        # 화살표 머리
        d.polygon([
            (size//2-5, size-13), (size//2, size-7), (size//2+5, size-13)
        ], fill=c)
        # 받침대
        d.line([(4, size-3), (size-4, size-3)], fill=c, width=2)

    elif kind == "settings":
        # 톱니바퀴(단순화: 원 + 4방향 마크)
        cx, cy = size//2, size//2
        r = (size-9)//2
        d.ellipse([cx-r, cy-r, cx+r, cy+r], outline=c, width=2)
        d.ellipse([cx-2, cy-2, cx+2, cy+2], fill=c)
        for angle in (0, 90, 180, 270):
            x1 = cx + int(r * math.cos(math.radians(angle)))
            y1 = cy + int(r * math.sin(math.radians(angle)))
            x2 = cx + int((r+3) * math.cos(math.radians(angle)))
            y2 = cy + int((r+3) * math.sin(math.radians(angle)))
            d.line([(x1, y1), (x2, y2)], fill=c, width=2)

    elif kind == "play":
        # 재생 (삼각형)
        d.polygon([(5, 3), (5, size-3), (size-3, size//2)], fill=c)

    # CTkImage 사용 (HighDPI Mac에서 선명하게 렌더)
    return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))


# ── 4. 좌측 narrow nav (VS Code / Spotify 스타일) ────────────────────────────
class NavSidebar(ctk.CTkFrame):
    """64px 폭의 아이콘 nav. 로고 + 메뉴 아이콘 + 하단 설정."""

    def __init__(self, master, on_action):
        super().__init__(master, fg_color=SURFACE, width=NAV_W, corner_radius=0)
        self.pack_propagate(False)
        self.on_action = on_action
        self._buttons  = {}
        self._photos   = {}
        self._active   = "home"
        self._build()

    def _build(self):
        # 상단 로고
        logo = ctk.CTkFrame(self, fg_color=BRAND, width=42, height=42,
                             corner_radius=11)
        logo.pack(pady=(20, 22))
        logo.pack_propagate(False)
        ctk.CTkLabel(logo, text="▶", text_color=TEXT_INV,
                     font=(FONT_FAMILY, 17, "bold")
                     ).place(relx=0.5, rely=0.5, anchor="center")

        # 상단 메뉴
        for kind in ("home", "search", "download"):
            self._make_btn(kind)

        # 하단 설정
        spacer = ctk.CTkFrame(self, fg_color="transparent")
        spacer.pack(fill="both", expand=True)

        self._make_btn("settings", side="bottom")

        # 초기 활성
        self.set_active("home")

    def _make_btn(self, kind, side="top"):
        # 아이콘 2상태 (normal / active) 미리 렌더
        if PIL_OK:
            self._photos[kind + "_n"] = _draw_icon(kind, 22, TEXT_3)
            self._photos[kind + "_a"] = _draw_icon(kind, 22, BRAND)
            img = self._photos[kind + "_n"]
        else:
            img = None

        # 컨테이너 (좌측 active bar + 버튼)
        wrap = ctk.CTkFrame(self, fg_color="transparent", height=48, width=NAV_W)
        if side == "bottom":
            wrap.pack(side="bottom", pady=(0, 18))
        else:
            wrap.pack(pady=2)
        wrap.pack_propagate(False)

        # 좌측 액센트 바
        accent = tk.Frame(wrap, bg=SURFACE, width=3)
        accent.pack(side="left", fill="y", padx=0)

        btn = ctk.CTkButton(
            wrap, text="" if img else self._fallback_text(kind),
            width=48, height=44,
            font=(FONT_FAMILY, 16, "bold"),
            fg_color="transparent", hover_color=SURFACE_3,
            text_color=TEXT_3, border_width=0, corner_radius=10,
            image=img,
            command=lambda k=kind: self._click(k),
        )
        btn.pack(side="left", padx=(6, 0))

        self._buttons[kind] = {"btn": btn, "accent": accent, "wrap": wrap}

    @staticmethod
    def _fallback_text(kind):
        return {"home":"⌂","search":"⌕","download":"↓","settings":"⚙"}.get(kind, "?")

    def _click(self, kind):
        if kind in ("home", "search"):
            self.set_active(kind)
        self.on_action(kind)

    def set_active(self, kind):
        self._active = kind
        for k, b in self._buttons.items():
            on = (k == kind)
            if PIL_OK:
                b["btn"].configure(
                    image=self._photos[k + ("_a" if on else "_n")])
            else:
                b["btn"].configure(text_color=BRAND if on else TEXT_3)
            b["accent"].configure(bg=BRAND if on else SURFACE)


# ── 5. Welcome Featured Hero — #1 트렌딩 큰 카드 ─────────────────────────────
class FeaturedHero(ctk.CTkFrame):
    """첫 트렌딩 영상을 크게 보여주는 hero. 클릭하면 분석 시작."""

    def __init__(self, master, entry, on_click):
        super().__init__(
            master, fg_color=SURFACE, corner_radius=20,
            border_width=1, border_color=BORDER, cursor="hand2",
        )
        self.entry = entry
        self.on_click = on_click
        self._photo = None
        self._build()
        # 클릭 바인딩 — 모든 자식
        click = lambda _e: self.on_click(0)   # 첫 카드
        self._bind_recursive(self, click)

    def _build(self):
        # ── 썸네일 (왼쪽) ──────────────────────────────────────────────
        tbox = ctk.CTkFrame(
            self, fg_color=SURFACE_3,
            width=FEATURED_THUMB_W, height=FEATURED_THUMB_H,
            corner_radius=16,
        )
        tbox.pack(side="left", padx=20, pady=20)
        tbox.pack_propagate(False)

        self.thumb_lbl = tk.Label(tbox, bg=SURFACE_3, relief="flat",
                                   highlightthickness=0, bd=0)
        self.thumb_lbl.place(relx=0, rely=0, relwidth=1, relheight=1)

        # 재생시간 우하단
        dur = self._fmt_dur(self.entry.get("duration"))
        dur_chip = tk.Label(tbox, text=f" {dur} ", bg="#0f172a",
                             fg="white", font=F_XS, bd=0)
        dur_chip.place(relx=1.0, rely=1.0, anchor="se", x=-10, y=-10)

        # ── 메타 (오른쪽) ──────────────────────────────────────────────
        meta = ctk.CTkFrame(self, fg_color="transparent")
        meta.pack(side="left", fill="both", expand=True,
                  padx=(8, 24), pady=24)

        # 오늘의 1위 배지
        badge = ctk.CTkLabel(
            meta, text="오늘의 1위",
            font=(FONT_FAMILY, 11, "bold"), text_color=TEXT_INV,
            fg_color=BRAND, corner_radius=999,
        )
        badge.pack(anchor="w", ipadx=10, ipady=3)

        # 채널
        channel = self.entry.get("channel") or self.entry.get("uploader") or ""
        ctk.CTkLabel(meta, text=channel, font=F_SM_B, text_color=TEXT_2,
                     anchor="w").pack(anchor="w", pady=(14, 0))

        # 제목
        title = self.entry.get("title", "")
        ctk.CTkLabel(
            meta, text=textwrap.shorten(title, width=64, placeholder="…"),
            font=(FONT_FAMILY, 18, "bold"), text_color=TEXT,
            anchor="w", justify="left", wraplength=400,
        ).pack(anchor="w", fill="x", pady=(4, 0))

    def set_thumbnail(self, photo):
        if not photo: return
        self._photo = photo
        try:
            self.thumb_lbl.configure(image=photo, width=0, height=0)
        except Exception:
            pass

    def _bind_recursive(self, widget, fn):
        try: widget.bind("<Button-1>", fn)
        except Exception: pass
        for c in widget.winfo_children():
            self._bind_recursive(c, fn)

    @staticmethod
    def _fmt_dur(sec):
        if not sec: return "--:--"
        s = int(sec); h = s // 3600; m = (s % 3600) // 60; s = s % 60
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ── 6. 미니 영상 카드 (Welcome 가로 row용) ──────────────────────────────────
class MiniVideoCard(ctk.CTkFrame):
    """썸네일 위, 제목+채널 아래. Netflix/Spotify 스타일 가로 row 아이템."""

    THUMB_W = 168
    THUMB_H = 95
    CARD_W = 180

    def __init__(self, master, entry, on_click):
        super().__init__(
            master, fg_color=SURFACE, corner_radius=10,
            border_width=1, border_color=BORDER,
            cursor="hand2", width=self.CARD_W, height=190,
        )
        self.pack_propagate(False)
        self.entry = entry
        self.on_click = on_click
        self._photo = None
        self._build()
        self._bind_events()

    def _build(self):
        tbox = ctk.CTkFrame(
            self, fg_color=SURFACE_3,
            width=self.THUMB_W, height=self.THUMB_H,
            corner_radius=8,
        )
        tbox.pack(padx=6, pady=(6, 6))
        tbox.pack_propagate(False)

        self.thumb_lbl = tk.Label(tbox, bg=SURFACE_3, relief="flat",
                                   highlightthickness=0, bd=0)
        self.thumb_lbl.place(relx=0, rely=0, relwidth=1, relheight=1)

        dur = self._fmt_dur(self.entry.get("duration"))
        dur_chip = tk.Label(tbox, text=f" {dur} ", bg="#0f172a",
                             fg="white", font=(FONT_FAMILY, 9), bd=0)
        dur_chip.place(relx=1.0, rely=1.0, anchor="se", x=-4, y=-4)

        title = self.entry.get("title", "(제목 없음)")
        ctk.CTkLabel(
            self, text=textwrap.shorten(title, width=42, placeholder="…"),
            font=(FONT_FAMILY, 12, "bold"), text_color=TEXT,
            anchor="w", justify="left", wraplength=164, height=36,
        ).pack(anchor="w", padx=10, fill="x")

        channel = self.entry.get("channel") or self.entry.get("uploader") or ""
        ctk.CTkLabel(
            self, text=textwrap.shorten(channel, width=22, placeholder="…"),
            font=(FONT_FAMILY, 10), text_color=TEXT_2, anchor="w",
        ).pack(anchor="w", padx=10, fill="x", pady=(2, 0))

    def _bind_events(self):
        click = lambda _e: self.on_click(self.entry)
        for w in [self] + self._all_children(self):
            try: w.bind("<Button-1>", click)
            except Exception: pass
        self.bind("<Enter>", lambda _e: self.configure(border_color=BRAND_BORDER))
        self.bind("<Leave>", lambda _e: self.configure(border_color=BORDER))

    def _all_children(self, widget):
        out = []
        for c in widget.winfo_children():
            out.append(c); out.extend(self._all_children(c))
        return out

    def set_thumbnail(self, photo):
        if not photo: return
        self._photo = photo
        try: self.thumb_lbl.configure(image=photo, width=0, height=0)
        except Exception: pass

    @staticmethod
    def _fmt_dur(sec):
        if not sec: return "--:--"
        s = int(sec); h = s // 3600; m = (s % 3600) // 60; s = s % 60
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ── 7. 가로 스크롤 row (제목 + 미니 카드들) ──────────────────────────────────
class HorizontalRow(ctk.CTkFrame):
    def __init__(self, master, title, count_label=None):
        super().__init__(master, fg_color="transparent")
        self.cards = []

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(head, text=title,
                     font=(FONT_FAMILY, 16, "bold"), text_color=TEXT,
                     anchor="w").pack(side="left")
        if count_label:
            ctk.CTkLabel(head, text=count_label,
                         font=(FONT_FAMILY, 11), text_color=TEXT_3,
                         anchor="w").pack(side="left", padx=(10, 0))

        self.scroll = ctk.CTkScrollableFrame(
            self, orientation="horizontal",
            fg_color="transparent", height=210,
            scrollbar_button_color=BORDER_DARK,
            scrollbar_button_hover_color=TEXT_3,
        )
        self.scroll.pack(fill="x")

    def add_card(self, entry, on_click):
        card = MiniVideoCard(self.scroll, entry, on_click)
        card.pack(side="left", padx=(0, 10), pady=4)
        self.cards.append(card)
        return card
