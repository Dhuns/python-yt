# -*- coding: utf-8 -*-
"""
app.py — 메인 App 클래스.

레이아웃 한 눈에
    ┌──┬─ 헤더 ───────────────────────────────┐
    │N │  페이지 라벨 + 검색창 + 검색 버튼          │
    │a ├─────────────┬─────────────────────┤
    │v │ 좌측 패널    │ 우측 메인 영역          │
    │  │ (인기 영상   │ (Welcome/Detail/      │
    │  │  /검색 결과) │  Search/Downloads/   │
    │  │             │  Settings 중 하나)    │
    │  ├─────────────┴─────────────────────┤
    │  │ 푸터: 상태 + 진행률 (다운로드 중)         │
    └──┴───────────────────────────────────┘

스레딩 규칙
    네트워크 호출(검색, 다운로드, 자막, Gemini, 썸네일)은 모두 워커 스레드.
    GUI 갱신은 반드시 self.after(0, lambda: ...) 로 메인 스레드로 넘김.

코드 섹션
    1. 초기화 / 의존성 체크
    2. 레이아웃 빌드 (헤더 / 바디 / 푸터)
    3. 페이지별 pane 빌드 (Welcome / Detail / Search / Downloads / Settings)
    4. 글로벌 스크롤 디스패처
    5. 트렌딩 / 검색 / 카드 렌더링
    6. 영상 선택 / 상세 표시
    7. AI 요약 워커
    8. 다운로드 워커
    9. PDF 내보내기
"""

import json
import os
import subprocess
import textwrap
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, filedialog

import customtkinter as ctk

from config import *
import services as svc
from widgets import (VideoCard, TabButton, NavSidebar,
                      FeaturedHero, MiniVideoCard, HorizontalRow)

ctk.set_appearance_mode("light")


class App(ctk.CTk):
    def __init__(self):
        """App 인스턴스 1회 생성 — 윈도우 설정 + 상태 변수 + 레이아웃 빌드."""
        super().__init__()
        self.title("YouTube Insight Dashboard")
        self.geometry(f"{WINDOW_W}x{WINDOW_H}")
        self.minsize(1100, 720)
        self.configure(fg_color=BG)

        # ─ 상태 변수 ────────────────────────────────────────────────────
        self.results          = []     # 좌측 패널에 표시되는 영상 entry 리스트
        self.cards            = []     # VideoCard 위젯 (results와 1:1 매칭)
        self.selected_idx     = None   # 선택된 카드 인덱스 (None = 미선택)
        self.detail_thumb_ref = None   # 큰 썸네일 PhotoImage 강한 참조 (gc 방지)
        self._req_id          = 0      # 영상 선택마다 +1 — stale Gemini 결과 차단

        # ─ 보고서(12주차 정의서) 명시 5개 데이터 필드 ───────────────────
        # 이름을 그대로 유지해 보고서·코드 일치성 확보.
        self.video_url       = ""      # 사용자가 입력/선택한 유튜브 링크
        self.history_data    = {}      # {영상 제목 : 다운로드 횟수} — JSON 영속
        self.summary_text    = ""      # 자막 기반 영상 요약 문장
        self.comment_text    = ""      # 인기 댓글 시청자 반응 요약
        self.related_videos  = []      # 추천 화면에 보여줄 관련 영상 목록
        self._load_history()

        # ─ 런타임 설정 (Settings 페이지에서 변경, 메모리만) ─────────────
        self.settings = dict(DEFAULTS)

        # ─ 레이아웃 + 초기 트렌딩 로드 ────────────────────────────────
        # 스크롤은 CTkScrollableFrame이 자체 처리 (별도 코드 불필요).
        self._build()
        self._first_check()
        self.after(300, self._load_trending)   # 살짝 늦춰 UI 렌더 후 호출

        # ─ Tk 9.0 macOS 휠/트랙패드 호환 — 글로벌 스크롤 핸들러 ────────
        # CTk 5.2.2는 Tk 8.6 기준이라 Tk 9.0의 <TouchpadScroll> 신규 이벤트를
        # 모름. 그래서 트랙패드 스크롤이 무시됨. 직접 이벤트를 잡아 처리.
        self._install_scroll_handlers()

    # ── history_data 영속화 (JSON 파일) ──────────────────────────────────────
    # 12주차 보고서 "history_data (딕셔너리): 영상 제목과 다운로드 횟수를
    # 쌍으로 저장한 데이터"를 그대로 구현. 앱 재시작 후에도 유지되도록 파일에 저장.
    _HISTORY_PATH = os.path.join(PROJECT_DIR, "history.json")

    def _load_history(self):
        """앱 시작 시 history.json → self.history_data."""
        try:
            if os.path.exists(self._HISTORY_PATH):
                with open(self._HISTORY_PATH, encoding="utf-8") as f:
                    self.history_data = json.load(f)
        except Exception:
            self.history_data = {}

    def _save_history(self):
        """다운로드 완료 시 self.history_data → history.json."""
        try:
            with open(self._HISTORY_PATH, "w", encoding="utf-8") as f:
                json.dump(self.history_data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # ── 의존성 1회 체크 (앱 시작 직후 상태바에 경고) ────────────────────────
    def _first_check(self):
        miss = svc.missing_deps()
        if miss:
            self.set_status(f"설치 필요: pip install {' '.join(miss)}", "warn")
        elif not GEMINI_API_KEY:
            self.set_status("GEMINI_API_KEY 미설정 (요약 기능 사용 불가)", "warn")

    # ── 전체 레이아웃 조립 ──────────────────────────────────────────────────
    def _build(self):
        """좌측 narrow nav + 우측 메인 영역(헤더/바디/푸터)."""
        # 좌측: 아이콘 nav (full height)
        self.nav = NavSidebar(self, on_action=self._nav_action)
        self.nav.pack(side="left", fill="y")
        ctk.CTkFrame(self, fg_color=BORDER, width=1, corner_radius=0
                     ).pack(side="left", fill="y")  # nav 우측 경계선

        # 우측 메인 컨테이너 (이 안에 헤더/바디/푸터가 세로로 쌓임)
        self._main = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self._main.pack(side="left", fill="both", expand=True)

        self._build_header()
        self._build_body()
        self._build_footer()

    # ── Nav 클릭 → 페이지 전환 ──────────────────────────────────────────────
    def _nav_action(self, kind):
        """좌측 nav 아이콘 클릭 핸들러. 5개 pane 중 하나를 우측에 표시."""
        # 모든 pane 한 번에 숨김 (place_forget은 idempotent)
        for p in (self.welcome_pane, self.detail_pane, self.search_pane,
                  self.downloads_pane, self.settings_pane):
            try: p.place_forget()
            except Exception: pass

        # kind별로 해당 pane을 노출 + 헤더 라벨 갱신
        if kind == "home":
            self.welcome_pane.place(relx=0, rely=0, relwidth=1, relheight=1)
            self._set_page("홈")
        elif kind == "search":
            self.search_pane.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.search_entry.focus_set()
            self._set_page("검색")
        elif kind == "download":
            self.downloads_pane.place(relx=0, rely=0, relwidth=1, relheight=1)
            self._refresh_downloads()   # 매번 파일 목록 새로 스캔
            self._set_page("다운로드")
        elif kind == "settings":
            self.settings_pane.place(relx=0, rely=0, relwidth=1, relheight=1)
            self._refresh_settings()
            self._set_page("설정")

    # ── 헤더 (슬림 — 검색 only) ──────────────────────────────────────────────
    def _build_header(self):
        hdr = ctk.CTkFrame(self._main, fg_color=SURFACE, height=58,
                            corner_radius=0)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkFrame(self._main, fg_color=BORDER, height=1,
                     corner_radius=0).pack(fill="x")

        inner = ctk.CTkFrame(hdr, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=24, pady=10)

        # 동적 페이지 라벨 (좌측)
        self.page_label = ctk.CTkLabel(
            inner, text="홈", font=(FONT_FAMILY, 14, "bold"),
            text_color=TEXT, anchor="w", width=140,
        )
        self.page_label.pack(side="left")

        # 검색창 (간결)
        search_frame = ctk.CTkFrame(
            inner, fg_color=SURFACE_2,
            border_color=BORDER, border_width=1,
            corner_radius=10, height=38,
        )
        search_frame.pack(side="left", fill="x", expand=True, padx=(0, 12))
        search_frame.pack_propagate(False)

        ctk.CTkLabel(search_frame, text="🔍",
                     font=(FONT_FAMILY, 12), text_color=TEXT_3
                     ).pack(side="left", padx=(12, 4))

        self.search_var = tk.StringVar()
        self.search_entry = ctk.CTkEntry(
            search_frame, textvariable=self.search_var,
            placeholder_text="검색어 또는 URL",
            font=F_BODY, fg_color="transparent", border_width=0,
            text_color=TEXT, placeholder_text_color=TEXT_3,
        )
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.search_entry.bind("<Return>", lambda _: self.on_search())

        ctk.CTkButton(
            inner, text="검색", width=72, height=38,
            font=F_SM_B, fg_color=BRAND, hover_color=BRAND_HOV,
            text_color=TEXT_INV, corner_radius=10,
            command=self.on_search,
        ).pack(side="left")

    def _set_page(self, name):
        """헤더 페이지 라벨 갱신."""
        self.page_label.configure(text=name)

    # ── 바디 ─────────────────────────────────────────────────────────────────
    def _build_body(self):
        body = ctk.CTkFrame(self._main, fg_color=BG, corner_radius=0)
        body.pack(fill="both", expand=True)

        # 좌측 패널
        left = ctk.CTkFrame(body, fg_color=SIDEBAR_BG, width=SIDEBAR_W,
                             corner_radius=0)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)

        # 좌측 헤더 (모드 라벨 + 제목 + 카운트)
        lh = ctk.CTkFrame(left, fg_color="transparent")
        lh.pack(fill="x", padx=16, pady=(14, 12))

        title_col = ctk.CTkFrame(lh, fg_color="transparent")
        title_col.pack(side="left")
        self.left_mode = ctk.CTkLabel(
            title_col, text="TRENDING",
            font=(FONT_FAMILY, 10, "bold"), text_color=TEXT_3,
            anchor="w",
        )
        self.left_mode.pack(anchor="w")
        self.left_title = ctk.CTkLabel(
            title_col, text="인기 영상",
            font=(FONT_FAMILY, 15, "bold"), text_color=TEXT,
            anchor="w",
        )
        self.left_title.pack(anchor="w", pady=(2, 0))

        self.count_lbl = ctk.CTkLabel(
            lh, text="", font=(FONT_FAMILY, 11, "bold"),
            text_color=TEXT_3,
        )
        self.count_lbl.pack(side="right", pady=(10, 0))

        # 부제는 검색 모드에서만 표시 — 인기 영상은 자명하므로 제거
        self.left_sub = ctk.CTkLabel(
            left, text="", font=F_XS, text_color=TEXT_3, anchor="w",
        )

        # 카드 리스트
        self.card_list = ctk.CTkScrollableFrame(
            left, fg_color="transparent",
            scrollbar_button_color=BORDER_DARK,
            scrollbar_button_hover_color=BRAND_LIGHT,
        )
        self.card_list.pack(fill="both", expand=True, padx=0, pady=(0, 12))

        # 글로벌 디스패처에 등록
        self._left_panel = left

        # 구분선
        ctk.CTkFrame(body, fg_color=BORDER, width=1, corner_radius=0
                     ).pack(side="left", fill="y")

        # 우측 패널
        self.right = ctk.CTkFrame(body, fg_color=BG, corner_radius=0)
        self.right.pack(side="left", fill="both", expand=True)

        self._build_welcome_pane()
        self._build_detail_pane()
        self._build_search_pane()
        self._build_downloads_pane()
        self._build_settings_pane()

    # ── Welcome 화면 — 간결한 헤더 + Featured Hero ────────────────────────────
    def _build_welcome_pane(self):
        self.welcome_pane = ctk.CTkScrollableFrame(
            self.right, fg_color="transparent",
            scrollbar_button_color=BORDER_DARK,
            scrollbar_button_hover_color=TEXT_3,
        )
        self.welcome_pane.place(relx=0, rely=0, relwidth=1, relheight=1)

        PAD = 36

        # 페이지 제목 (단순)
        ph_top = ctk.CTkFrame(self.welcome_pane, fg_color="transparent")
        ph_top.pack(fill="x", padx=PAD, pady=(32, 18))
        ctk.CTkLabel(ph_top, text="오늘의 인기",
                     font=(FONT_FAMILY, 26, "bold"),
                     text_color=TEXT, anchor="w"
                     ).pack(anchor="w")
        ctk.CTkLabel(ph_top, text=datetime.now().strftime("%Y년 %m월 %d일"),
                     font=F_SM, text_color=TEXT_3, anchor="w"
                     ).pack(anchor="w", pady=(4, 0))

        # Featured Hero placeholder
        self.featured_host = ctk.CTkFrame(self.welcome_pane, fg_color="transparent")
        self.featured_host.pack(fill="x", padx=PAD, pady=(0, 28))

        ph = ctk.CTkFrame(
            self.featured_host, fg_color=SURFACE_2,
            corner_radius=16, border_width=1, border_color=BORDER,
            height=FEATURED_THUMB_H + 40,
        )
        ph.pack(fill="x")
        ph.pack_propagate(False)
        ctk.CTkLabel(ph, text="불러오는 중…",
                     font=F_BODY, text_color=TEXT_3
                     ).place(relx=0.5, rely=0.5, anchor="center")
        self._featured_placeholder = ph
        self._featured_widget = None

        # 가로 row 호스트 (트렌딩 로드 후 채워짐)
        self.trending_row_host = ctk.CTkFrame(self.welcome_pane, fg_color="transparent")
        self.trending_row_host.pack(fill="x", padx=PAD, pady=(0, 28))
        self.trending_row_widget = None

    def update_welcome_featured(self, entry):
        """트렌딩 로드 완료 시 호출 — #1 영상으로 Featured Hero 채움."""
        # placeholder 제거
        if self._featured_placeholder is not None:
            self._featured_placeholder.destroy()
            self._featured_placeholder = None
        # 기존 hero 제거
        if self._featured_widget is not None:
            self._featured_widget.destroy()

        hero = FeaturedHero(self.featured_host, entry, on_click=self.on_select)
        hero.pack(fill="x")
        self._featured_widget = hero

        # 썸네일 비동기 로드
        url = svc.pick_thumbnail_url(entry, "hq")
        if url:
            threading.Thread(
                target=self._load_featured_thumb, args=(hero, url),
                daemon=True,
            ).start()

        # Hero 추가 후 Welcome 휠 재바인딩

    def _load_featured_thumb(self, hero, url):
        photo = svc.load_thumbnail(url, FEATURED_THUMB_W, FEATURED_THUMB_H)
        if photo:
            self.after(0, lambda: hero.set_thumbnail(photo))

    def update_welcome_row(self, entries):
        """Welcome 가로 row 갱신 (Featured Hero 다음 영상들)."""
        if self.trending_row_widget is not None:
            self.trending_row_widget.destroy()

        row = HorizontalRow(self.trending_row_host,
                             title="더 많은 인기 영상",
                             count_label=f"{len(entries)}개")
        row.pack(fill="x")
        self.trending_row_widget = row
        # 가로 스크롤 등록 (등록 즉시 자손에 바인딩)
        # Welcome 전체도 다시 바인딩 (새 위젯들이 추가됐으므로)

        def _on_card_click(entry):
            # entries 안에서 해당 entry의 results 인덱스 찾아서 select
            for i, e in enumerate(self.results):
                if e is entry or e.get("id") == entry.get("id"):
                    self.on_select(i); return

        for entry in entries:
            card = row.add_card(entry, _on_card_click)
            url = svc.pick_thumbnail_url(entry, "mq")
            if url:
                threading.Thread(
                    target=self._load_mini_thumb, args=(card, url),
                    daemon=True,
                ).start()

    def _load_mini_thumb(self, card, url):
        photo = svc.load_thumbnail(url, MiniVideoCard.THUMB_W, MiniVideoCard.THUMB_H)
        if photo:
            self.after(0, lambda: card.set_thumbnail(photo))

    # ── 상세 화면 (평탄, 카드 중첩 제거) ─────────────────────────────────────
    def _build_detail_pane(self):
        self.detail_pane = ctk.CTkFrame(self.right, fg_color="transparent")

        scroll = ctk.CTkScrollableFrame(
            self.detail_pane, fg_color="transparent",
            scrollbar_button_color=BORDER_DARK,
            scrollbar_button_hover_color=TEXT_3,
        )
        scroll.pack(fill="both", expand=True)
        self.detail_scroll = scroll

        PAD_X = 36   # 좌우 여백 통일

        # ── 상단: 썸네일 + 메타 (카드 없음, 직접 배치) ──────────────────
        top = ctk.CTkFrame(scroll, fg_color="transparent")
        top.pack(fill="x", padx=PAD_X, pady=(32, 24))

        thumb_box = ctk.CTkFrame(
            top, fg_color=SURFACE_3,
            width=DETAIL_THUMB_W, height=DETAIL_THUMB_H, corner_radius=12,
        )
        thumb_box.pack(side="left")
        thumb_box.pack_propagate(False)

        self.detail_thumb = tk.Label(thumb_box, bg=SURFACE_3, relief="flat",
                                      highlightthickness=0, bd=0)
        self.detail_thumb.place(relx=0, rely=0, relwidth=1, relheight=1)

        # 메타 컬럼
        meta = ctk.CTkFrame(top, fg_color="transparent")
        meta.pack(side="left", fill="both", expand=True, padx=(28, 0))

        # 채널 — 무채색 칩
        self.d_channel_chip = ctk.CTkLabel(
            meta, text="", font=(FONT_FAMILY, 12, "bold"),
            text_color=TEXT_2, fg_color=SURFACE_3, corner_radius=999,
        )
        self.d_channel_chip.pack(anchor="w", ipadx=10, ipady=3)

        # 제목 — 한글 시스템 폰트로 큼지막하게
        self.d_title = ctk.CTkLabel(
            meta, text="", font=(FONT_KR, 22, "bold"), text_color=TEXT,
            wraplength=460, justify="left", anchor="nw",
        )
        self.d_title.pack(anchor="w", fill="x", pady=(14, 0))

        # 메타 — 인라인 텍스트 (칩 제거)
        self.d_stats = ctk.CTkLabel(
            meta, text="", font=(FONT_FAMILY, 12), text_color=TEXT_2, anchor="w",
        )
        self.d_stats.pack(anchor="w", fill="x", pady=(10, 0))

        # 액션 — 다운로드/분석/PDF 인라인 (푸터에서 이동)
        act = ctk.CTkFrame(meta, fg_color="transparent")
        act.pack(anchor="w", fill="x", pady=(20, 0))

        # 다운로드 (메인)
        ctk.CTkButton(
            act, text="⬇  MP4 받기", height=38, width=110,
            font=F_SM_B, fg_color=BRAND, hover_color=BRAND_HOV,
            text_color=TEXT_INV, corner_radius=8,
            command=self._quick_dl_video,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            act, text="🎵  MP3", height=38, width=80,
            font=F_SM_B, fg_color="transparent", hover_color=SURFACE_3,
            text_color=TEXT, border_width=1, border_color=BORDER_DARK,
            corner_radius=8,
            command=self._quick_dl_audio,
        ).pack(side="left", padx=(0, 12))

        # 다시 분석
        self.retry_btn = ctk.CTkButton(
            act, text="↻  다시 분석", height=38, width=100,
            font=F_SM_B, fg_color="transparent", hover_color=SURFACE_3,
            text_color=TEXT_2, border_width=1, border_color=BORDER,
            corner_radius=8,
            command=self.on_retry_analysis,
        )
        self.retry_btn.pack(side="left", padx=(0, 6))

        # PDF
        ctk.CTkButton(
            act, text="📄  PDF", height=38, width=80,
            font=F_SM_B, fg_color="transparent", hover_color=SURFACE_3,
            text_color=TEXT_2, border_width=1, border_color=BORDER,
            corner_radius=8,
            command=self.on_export_pdf,
        ).pack(side="left")

        # ── 구분선 ──────────────────────────────────────────────────────
        ctk.CTkFrame(scroll, fg_color=BORDER, height=1,
                     corner_radius=0).pack(fill="x", padx=PAD_X)

        # ── 탭 바 (직접 배치, 카드 없음) ────────────────────────────────
        tab_bar = ctk.CTkFrame(scroll, fg_color="transparent")
        tab_bar.pack(fill="x", padx=PAD_X, pady=(20, 0))

        self._tab_btns = {}
        for label, key in [("영상 요약", "summary"),
                            ("댓글 요약", "comments"),
                            ("상세 정보", "info")]:
            b = TabButton(tab_bar, label, lambda k=key: self._switch_tab(k))
            b.pack(side="left", padx=(0, 4))
            self._tab_btns[key] = b

        # ── 탭 콘텐츠 (헤더 + 본문 카드 구조) ──────────────────────────
        self._tabs = {}
        tab_host = ctk.CTkFrame(scroll, fg_color="transparent")
        tab_host.pack(fill="both", expand=True, padx=PAD_X, pady=(12, 36))

        # 영상 요약 + 댓글 요약 — 헤더 카드 + 본문 텍스트
        tab_meta = [
            ("summary",  "AI 영상 요약",   "✨", BRAND,
             "Gemini AI가 자막을 분석한 결과"),
            ("comments", "댓글 반응 분석", "💬", "#0ea5e9",
             "인기 댓글 시청자 반응 요약"),
        ]
        for key, title, icon, color, subtitle in tab_meta:
            f = ctk.CTkFrame(tab_host, fg_color="transparent")

            # 카드 컨테이너 (헤더 + 본문 한 묶음)
            card = ctk.CTkFrame(
                f, fg_color=SURFACE, corner_radius=14,
                border_width=1, border_color=BORDER,
            )
            card.pack(fill="both", expand=True)

            # ─ 헤더 영역 ────────────────────────────────────
            head = ctk.CTkFrame(card, fg_color="transparent")
            head.pack(fill="x", padx=22, pady=(20, 14))

            # 컬러 아이콘 배지
            badge = ctk.CTkFrame(head, fg_color=color,
                                  width=38, height=38, corner_radius=10)
            badge.pack(side="left")
            badge.pack_propagate(False)
            ctk.CTkLabel(badge, text=icon,
                         font=(FONT_FAMILY, 17),
                         text_color="white"
                         ).place(relx=0.5, rely=0.5, anchor="center")

            # 헤더 텍스트 (제목 + 부제)
            head_text = ctk.CTkFrame(head, fg_color="transparent")
            head_text.pack(side="left", padx=(14, 0))
            ctk.CTkLabel(head_text, text=title,
                         font=(FONT_FAMILY, 15, "bold"),
                         text_color=TEXT, anchor="w"
                         ).pack(anchor="w")
            ctk.CTkLabel(head_text, text=subtitle,
                         font=(FONT_FAMILY, 11),
                         text_color=TEXT_3, anchor="w"
                         ).pack(anchor="w", pady=(2, 0))

            # ─ 구분선 ───────────────────────────────────────
            ctk.CTkFrame(card, fg_color=BORDER, height=1, corner_radius=0
                         ).pack(fill="x", padx=22)

            # ─ 본문 (한글 시스템 폰트 + 넓은 행간) ──────────
            txt = ctk.CTkTextbox(
                card, fg_color="transparent", text_color=TEXT,
                font=(FONT_KR, 14), wrap="word",
                border_width=0,
                scrollbar_button_color=BORDER_DARK,
                scrollbar_button_hover_color=TEXT_3,
            )
            txt.pack(fill="both", expand=True, padx=10, pady=(6, 14))
            # 한글 가독성을 위해 줄 간격(spacing1/3) + 내부 padding 확보
            try:
                txt._textbox.configure(spacing1=4, spacing3=6,
                                        padx=14, pady=8)
            except Exception:
                pass
            txt.configure(state="disabled")

            self._tabs[key] = {"frame": f, "text": txt}

        # 상세 정보 — 카드 레이아웃 (텍스트박스 X, _populate_info_tab이 채움)
        info_f = ctk.CTkFrame(tab_host, fg_color="transparent")
        self.info_host = info_f
        self._tabs["info"] = {"frame": info_f, "text": None}

        self._switch_tab("summary")

        # ── 관련 영상 row 호스트 (related_videos 채워지면 가로 row 추가) ─
        self.related_host = ctk.CTkFrame(scroll, fg_color="transparent")
        self.related_host.pack(fill="x", padx=PAD_X, pady=(0, 36))

    # ── Search pane (별도 화면) ──────────────────────────────────────────────
    def _build_search_pane(self):
        self.search_pane = ctk.CTkScrollableFrame(
            self.right, fg_color="transparent",
            scrollbar_button_color=BORDER_DARK,
            scrollbar_button_hover_color=TEXT_3,
        )

        PAD = 36

        # 큰 헤더
        hd = ctk.CTkFrame(self.search_pane, fg_color="transparent")
        hd.pack(fill="x", padx=PAD, pady=(40, 6))
        ctk.CTkLabel(hd, text="검색", font=(FONT_FAMILY, 28, "bold"),
                     text_color=TEXT, anchor="w"
                     ).pack(anchor="w")
        ctk.CTkLabel(hd, text="키워드나 URL을 위 검색창에 입력하세요.",
                     font=F_BODY, text_color=TEXT_2, anchor="w"
                     ).pack(anchor="w", pady=(6, 0))

        # 카테고리 섹션
        ctk.CTkLabel(self.search_pane, text="추천 키워드",
                     font=(FONT_FAMILY, 12, "bold"), text_color=TEXT_3,
                     anchor="w"
                     ).pack(anchor="w", padx=PAD, pady=(32, 12))

        cat_card = ctk.CTkFrame(self.search_pane, fg_color="transparent")
        cat_card.pack(fill="x", padx=PAD)

        categories = [
            ("🎵", "최신 인기곡", "#a78bfa"),
            ("🎮", "게임 리뷰", "#6366f1"),
            ("📰", "오늘 뉴스", "#0ea5e9"),
            ("⚽", "스포츠 하이라이트", "#22c55e"),
            ("🎬", "영화 리뷰", "#f59e0b"),
            ("🍳", "요리 레시피", "#ef4444"),
            ("✈️", "여행 브이로그", "#06b6d4"),
            ("📚", "공부 자극", "#8b5cf6"),
        ]
        # 2열 그리드
        for i, (icon, label, color) in enumerate(categories):
            tile = ctk.CTkFrame(
                cat_card, fg_color=SURFACE, corner_radius=12,
                border_width=1, border_color=BORDER, cursor="hand2",
                height=72,
            )
            r, c = divmod(i, 2)
            tile.grid(row=r, column=c, sticky="nsew",
                       padx=(0 if c == 0 else 6, 6 if c == 0 else 0),
                       pady=(0, 8))
            tile.pack_propagate(False)
            cat_card.grid_columnconfigure(c, weight=1)

            inner = ctk.CTkFrame(tile, fg_color="transparent")
            inner.pack(fill="both", expand=True, padx=18, pady=12)

            # 컬러 아이콘 배지
            ic_bg = ctk.CTkFrame(inner, fg_color=color, width=40, height=40,
                                  corner_radius=10)
            ic_bg.pack(side="left")
            ic_bg.pack_propagate(False)
            ctk.CTkLabel(ic_bg, text=icon, font=(FONT_FAMILY, 18),
                         text_color="white"
                         ).place(relx=0.5, rely=0.5, anchor="center")

            ctk.CTkLabel(inner, text=label, font=F_BODY_B,
                         text_color=TEXT, anchor="w"
                         ).pack(side="left", padx=(14, 0))

            # 클릭 바인딩
            def _bind(t, l):
                handler = lambda _e, kw=l: self._search_with(kw)
                for w in [t] + self._all_children(t):
                    try: w.bind("<Button-1>", handler)
                    except Exception: pass
            _bind(tile, label)

        # 끝 여백
        ctk.CTkFrame(self.search_pane, fg_color="transparent", height=24
                     ).pack(fill="x")

        # 검색 페이지 카드 추가 후 휠 바인딩

    def _all_children(self, widget):
        out = []
        for c in widget.winfo_children():
            out.append(c); out.extend(self._all_children(c))
        return out

    def _search_with(self, keyword):
        """카테고리 칩 클릭 시 호출 — 검색창 채우고 검색 실행."""
        self.search_var.set(keyword)
        self.on_search()

    # ── Downloads pane (실제 파일 목록 페이지) ───────────────────────────────
    def _build_downloads_pane(self):
        self.downloads_pane = ctk.CTkScrollableFrame(
            self.right, fg_color="transparent",
            scrollbar_button_color=BORDER_DARK,
            scrollbar_button_hover_color=TEXT_3,
        )

    def _refresh_downloads(self):
        # 기존 내용 제거
        for w in self.downloads_pane.winfo_children():
            w.destroy()

        PAD = 36

        # 헤더
        hd = ctk.CTkFrame(self.downloads_pane, fg_color="transparent")
        hd.pack(fill="x", padx=PAD, pady=(32, 8))
        ctk.CTkLabel(hd, text="다운로드", font=(FONT_FAMILY, 26, "bold"),
                     text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(hd, text=DOWNLOAD_DIR, font=F_SM,
                     text_color=TEXT_3, anchor="w").pack(anchor="w", pady=(4, 0))

        # Finder 열기 + 새로고침 버튼
        btn_row = ctk.CTkFrame(self.downloads_pane, fg_color="transparent")
        btn_row.pack(fill="x", padx=PAD, pady=(12, 24))

        ctk.CTkButton(btn_row, text="Finder에서 열기", width=130, height=34,
                      font=F_SM_B, fg_color=BRAND, hover_color=BRAND_HOV,
                      text_color=TEXT_INV, corner_radius=8,
                      command=lambda: subprocess.Popen(["open", DOWNLOAD_DIR])
                      ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btn_row, text="새로고침", width=80, height=34,
                      font=F_SM_B, fg_color="transparent",
                      hover_color=SURFACE_3, text_color=TEXT_2,
                      border_width=1, border_color=BORDER_DARK,
                      corner_radius=8, command=self._refresh_downloads
                      ).pack(side="left")

        # 파일 목록
        os.makedirs(DOWNLOAD_DIR, exist_ok=True)
        files = sorted(
            [f for f in os.listdir(DOWNLOAD_DIR)
             if not f.startswith(".") and not f.startswith("_")
             and os.path.isfile(os.path.join(DOWNLOAD_DIR, f))],
            key=lambda f: os.path.getmtime(os.path.join(DOWNLOAD_DIR, f)),
            reverse=True,
        )

        if not files:
            empty = ctk.CTkFrame(
                self.downloads_pane, fg_color=SURFACE_2,
                corner_radius=16, border_width=1, border_color=BORDER,
                height=180,
            )
            empty.pack(fill="x", padx=PAD, pady=(8, 32))
            empty.pack_propagate(False)
            ctk.CTkLabel(empty, text="아직 받은 파일이 없습니다",
                         font=F_BODY_B, text_color=TEXT_2
                         ).place(relx=0.5, rely=0.45, anchor="center")
            ctk.CTkLabel(empty,
                         text="영상을 선택하고 하단 '다운로드' 버튼을 눌러보세요",
                         font=F_SM, text_color=TEXT_3
                         ).place(relx=0.5, rely=0.62, anchor="center")
            return

        # 파일 카운트
        ctk.CTkLabel(self.downloads_pane,
                     text=f"파일 {len(files)}개",
                     font=F_SM_B, text_color=TEXT_3,
                     anchor="w").pack(anchor="w", padx=PAD, pady=(0, 8))

        # 파일 리스트
        list_card = ctk.CTkFrame(
            self.downloads_pane, fg_color=SURFACE,
            corner_radius=14, border_width=1, border_color=BORDER,
        )
        list_card.pack(fill="x", padx=PAD, pady=(0, 32))

        for i, fn in enumerate(files):
            self._make_file_row(list_card, fn, last=(i == len(files) - 1))

        # 파일 행들 추가 후 휠 재바인딩

    def _make_file_row(self, parent, filename, last=False):
        fpath = os.path.join(DOWNLOAD_DIR, filename)
        size  = os.path.getsize(fpath)
        mtime = datetime.fromtimestamp(os.path.getmtime(fpath))
        ext   = os.path.splitext(filename)[1].lower()

        # 아이콘 (확장자별)
        if ext in (".mp4", ".mkv", ".webm", ".mov"):
            icon = "🎬"
        elif ext in (".mp3", ".m4a", ".wav", ".flac"):
            icon = "🎵"
        elif ext in (".jpg", ".png", ".webp"):
            icon = "🖼️"
        else:
            icon = "📄"

        row = ctk.CTkFrame(parent, fg_color="transparent", cursor="hand2")
        row.pack(fill="x", padx=14, pady=10)

        ctk.CTkLabel(row, text=icon, font=(FONT_FAMILY, 20)
                     ).pack(side="left", padx=(0, 14))

        col = ctk.CTkFrame(row, fg_color="transparent")
        col.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(col, text=filename, font=F_BODY_B,
                     text_color=TEXT, anchor="w", justify="left"
                     ).pack(anchor="w", fill="x")

        # 보고서 변수 history_data — 파일명에서 확장자 떼고 횟수 조회
        title_key = os.path.splitext(filename)[0]
        dl_count = self.history_data.get(title_key, 0)
        meta_text = (f"{self._fmt_size(size)}  ·  "
                     f"{mtime.strftime('%Y-%m-%d %H:%M')}")
        if dl_count > 0:
            meta_text += f"  ·  다운로드 {dl_count}회"
        ctk.CTkLabel(col, text=meta_text,
                     font=F_XS, text_color=TEXT_3, anchor="w"
                     ).pack(anchor="w", pady=(2, 0))

        ctk.CTkButton(row, text="열기", width=60, height=28,
                      font=F_XS, fg_color="transparent",
                      hover_color=BRAND_BG, text_color=TEXT_BRAND,
                      border_width=1, border_color=BORDER,
                      corner_radius=6,
                      command=lambda p=fpath: subprocess.Popen(["open", p])
                      ).pack(side="right")

        # 구분선
        if not last:
            ctk.CTkFrame(parent, fg_color=BORDER, height=1,
                         corner_radius=0).pack(fill="x", padx=14)

    @staticmethod
    def _fmt_size(n):
        for unit in ("B", "KB", "MB", "GB"):
            if n < 1024:
                return f"{n:.1f} {unit}"
            n /= 1024
        return f"{n:.1f} TB"

    # ── Settings pane ────────────────────────────────────────────────────────
    def _build_settings_pane(self):
        self.settings_pane = ctk.CTkScrollableFrame(
            self.right, fg_color="transparent",
            scrollbar_button_color=BORDER_DARK,
            scrollbar_button_hover_color=TEXT_3,
        )

    def _refresh_settings(self):
        for w in self.settings_pane.winfo_children():
            w.destroy()

        PAD = 36

        ctk.CTkLabel(self.settings_pane, text="설정",
                     font=(FONT_FAMILY, 28, "bold"),
                     text_color=TEXT, anchor="w"
                     ).pack(anchor="w", padx=PAD, pady=(40, 28))

        # ── 1. 동작 옵션 (인터랙티브) ────────────────────────────────────
        self._settings_section_label("동작")

        opt_card = ctk.CTkFrame(self.settings_pane, fg_color=SURFACE,
                                 corner_radius=12, border_width=1,
                                 border_color=BORDER)
        opt_card.pack(fill="x", padx=PAD, pady=(0, 20))

        # 자동 분석 스위치
        self._settings_switch_row(
            opt_card,
            title="영상 클릭 시 자동 분석",
            desc="OFF로 두면 영상을 골라도 AI 요약·댓글 분석을 자동으로 시작하지 않습니다.",
            key="auto_analyze",
            divider=True,
        )

        # 기본 다운로드 형식
        self._settings_radio_row(
            opt_card,
            title="기본 다운로드 형식",
            desc="앱 시작 시 선택되어 있는 형식",
            key="default_fmt",
            options=[("video", "영상 (MP4)"), ("audio", "음성 (MP3)")],
            divider=True,
        )

        # 검색 결과 개수 슬라이더
        self._settings_slider_row(
            opt_card,
            title="검색 결과 개수",
            desc="한 번에 가져올 영상 수",
            key="search_count",
            from_=5, to=25, divider=True,
        )

        # 댓글 분석 개수 슬라이더
        self._settings_slider_row(
            opt_card,
            title="댓글 분석 개수",
            desc="요약 시 분석할 인기 댓글 수",
            key="comment_count",
            from_=10, to=50, divider=False,
        )

        # ── 2. Gemini API ────────────────────────────────────────────────
        self._settings_section_label("Gemini API")
        self._settings_static_card(
            [("상태",
              "✓ 설정됨" if GEMINI_API_KEY else "✗ 미설정",
              EMERALD if GEMINI_API_KEY else ROSE),
             ("키",
              (GEMINI_API_KEY[:6] + "·" * 12 + GEMINI_API_KEY[-4:])
              if GEMINI_API_KEY else "—",
              TEXT_2),
             ("SDK", "google-genai" if svc.GEMINI_OK else "미설치", TEXT_2)],
            action=("`.env` 파일 열기",
                    lambda: subprocess.Popen(["open",
                        os.path.join(PROJECT_DIR, ".env")])),
        )

        # ── 3. 폴더 ──────────────────────────────────────────────────────
        self._settings_section_label("폴더")
        self._settings_static_card(
            [("다운로드 위치", DOWNLOAD_DIR, TEXT_2),
             ("프로젝트", PROJECT_DIR, TEXT_2)],
            action=("프로젝트 폴더 열기",
                    lambda: subprocess.Popen(["open", PROJECT_DIR])),
        )

        # ── 4. 의존성 ────────────────────────────────────────────────────
        self._settings_section_label("의존성")
        deps = [("yt-dlp", "✓" if svc.yt_dlp else "✗"),
                ("Pillow", "✓" if svc.PIL_OK else "✗"),
                ("requests", "✓" if svc.REQ_OK else "✗"),
                ("fpdf2", "✓" if svc.FPDF_OK else "✗")]
        self._settings_static_card(
            [(name, status, EMERALD if status == "✓" else ROSE)
             for name, status in deps],
        )

        # ── 5. 정보 ──────────────────────────────────────────────────────
        self._settings_section_label("정보")
        self._settings_static_card(
            [("앱", "YouTube Insight Dashboard"),
             ("조", "A조 — 전동훈 · 박재성 · 이서진 · 정우진"),
             ("학기", "2026년 1학기 파이썬 팀 프로젝트")],
        )

        # 끝 여백
        ctk.CTkFrame(self.settings_pane, fg_color="transparent", height=20
                     ).pack(fill="x")

        # 설정 위젯들 추가 후 휠 재바인딩

    def _settings_section_label(self, text):
        ctk.CTkLabel(self.settings_pane, text=text,
                     font=(FONT_FAMILY, 12, "bold"), text_color=TEXT_3,
                     anchor="w"
                     ).pack(anchor="w", padx=36, pady=(8, 8))

    def _settings_switch_row(self, parent, title, desc, key, divider=True):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=14)

        text_col = ctk.CTkFrame(row, fg_color="transparent")
        text_col.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(text_col, text=title, font=F_BODY_B,
                     text_color=TEXT, anchor="w"
                     ).pack(anchor="w")
        ctk.CTkLabel(text_col, text=desc, font=F_SM,
                     text_color=TEXT_3, anchor="w", justify="left",
                     wraplength=420
                     ).pack(anchor="w", pady=(2, 0))

        var = tk.BooleanVar(value=self.settings[key])
        sw = ctk.CTkSwitch(row, text="", variable=var,
                            progress_color=BRAND,
                            button_color="white",
                            button_hover_color="white",
                            command=lambda: self.settings.__setitem__(key, var.get()))
        sw.pack(side="right")

        if divider:
            ctk.CTkFrame(parent, fg_color=BORDER, height=1,
                         corner_radius=0).pack(fill="x", padx=18)

    def _settings_radio_row(self, parent, title, desc, key, options, divider=True):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=14)

        text_col = ctk.CTkFrame(row, fg_color="transparent")
        text_col.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(text_col, text=title, font=F_BODY_B,
                     text_color=TEXT, anchor="w"
                     ).pack(anchor="w")
        ctk.CTkLabel(text_col, text=desc, font=F_SM,
                     text_color=TEXT_3, anchor="w"
                     ).pack(anchor="w", pady=(2, 0))

        seg_values = [label for _, label in options]
        var_to_value = {label: val for val, label in options}
        seg = ctk.CTkSegmentedButton(
            row, values=seg_values,
            fg_color=SURFACE_3, selected_color=BRAND,
            selected_hover_color=BRAND_HOV,
            unselected_color=SURFACE_3, unselected_hover_color=SURFACE_2,
            text_color=TEXT, font=F_SM_B,
            corner_radius=8, height=32,
            command=lambda label: self._set_setting_and_sync(
                key, var_to_value[label]),
        )
        # 현재값에 해당하는 라벨 찾기
        current_label = next(
            (lbl for val, lbl in options if val == self.settings[key]),
            seg_values[0])
        seg.set(current_label)
        seg.pack(side="right")

        if divider:
            ctk.CTkFrame(parent, fg_color=BORDER, height=1,
                         corner_radius=0).pack(fill="x", padx=18)

    def _set_setting_and_sync(self, key, value):
        """라디오 row의 콜백 — settings dict 갱신 (현재 추가 동기화 X)."""
        self.settings[key] = value

    def _settings_slider_row(self, parent, title, desc, key, from_, to, divider=True):
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="x", padx=18, pady=14)

        top = ctk.CTkFrame(wrap, fg_color="transparent")
        top.pack(fill="x")
        ctk.CTkLabel(top, text=title, font=F_BODY_B,
                     text_color=TEXT, anchor="w"
                     ).pack(side="left")

        val_lbl = ctk.CTkLabel(top, text=f"{self.settings[key]}개",
                                font=F_BODY_B, text_color=TEXT_BRAND)
        val_lbl.pack(side="right")

        ctk.CTkLabel(wrap, text=desc, font=F_SM,
                     text_color=TEXT_3, anchor="w"
                     ).pack(anchor="w", pady=(2, 8))

        def _on_change(v):
            iv = int(v)
            self.settings[key] = iv
            val_lbl.configure(text=f"{iv}개")

        slider = ctk.CTkSlider(
            wrap, from_=from_, to=to,
            number_of_steps=to - from_,
            progress_color=BRAND, button_color=BRAND,
            button_hover_color=BRAND_HOV, fg_color=SURFACE_3,
            command=_on_change,
        )
        slider.set(self.settings[key])
        slider.pack(fill="x")

        if divider:
            ctk.CTkFrame(parent, fg_color=BORDER, height=1,
                         corner_radius=0).pack(fill="x", padx=18, pady=(8, 0))

    def _settings_static_card(self, items, action=None):
        card = ctk.CTkFrame(self.settings_pane, fg_color=SURFACE,
                             corner_radius=12, border_width=1,
                             border_color=BORDER)
        card.pack(fill="x", padx=36, pady=(0, 20))

        for i, item in enumerate(items):
            if len(item) == 3:
                label, value, color = item
            else:
                label, value = item; color = TEXT_2
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=18, pady=12)
            ctk.CTkLabel(row, text=label, font=F_BODY,
                         text_color=TEXT, anchor="w", width=140
                         ).pack(side="left")
            ctk.CTkLabel(row, text=value, font=F_BODY,
                         text_color=color, anchor="w"
                         ).pack(side="left", fill="x", expand=True)
            if i < len(items) - 1:
                ctk.CTkFrame(card, fg_color=BORDER, height=1,
                             corner_radius=0).pack(fill="x", padx=18)

        if action:
            label, fn = action
            ctk.CTkButton(self.settings_pane, text=label, height=34,
                          font=F_SM_B, fg_color="transparent",
                          hover_color=BRAND_BG, text_color=TEXT_BRAND,
                          border_width=1, border_color=BRAND_BORDER,
                          corner_radius=8, command=fn
                          ).pack(anchor="w", padx=36, pady=(0, 16))

    # ── 통합 retry ───────────────────────────────────────────────────────────
    def on_retry_analysis(self):
        if self.selected_idx is None: return
        entry = self.results[self.selected_idx]
        self._req_id += 1
        rid = self._req_id
        self._kickoff_summary(entry, rid)
        self._kickoff_comments(entry, rid)
        self.set_status("다시 분석 중…")

    def _switch_tab(self, key):
        for k, v in self._tabs.items():
            v["frame"].pack_forget()
            self._tab_btns[k].set_active(k == key)
        self._tabs[key]["frame"].pack(fill="both", expand=True)

    def _tab_write(self, key, text):
        t = self._tabs[key].get("text")
        if t is None: return  # info 탭은 카드 기반이라 무시
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", text)
        t.configure(state="disabled")

    def _populate_info_tab(self, entry):
        """정보 탭을 시각적 카드들로 채움."""
        for w in self.info_host.winfo_children():
            w.destroy()

        title    = entry.get("title", "")
        channel  = entry.get("channel") or entry.get("uploader") or ""
        duration = svc.fmt_duration(entry.get("duration"))
        views    = svc.fmt_views(entry.get("view_count"))
        url      = svc.get_video_url(entry)

        # ── 헤더 카드 (다른 탭과 통일) ────────────────────────────────────
        header_card = ctk.CTkFrame(
            self.info_host, fg_color=SURFACE, corner_radius=14,
            border_width=1, border_color=BORDER,
        )
        header_card.pack(fill="x", pady=(8, 14))

        head = ctk.CTkFrame(header_card, fg_color="transparent")
        head.pack(fill="x", padx=22, pady=18)

        badge = ctk.CTkFrame(head, fg_color="#10b981",
                              width=38, height=38, corner_radius=10)
        badge.pack(side="left")
        badge.pack_propagate(False)
        ctk.CTkLabel(badge, text="ⓘ", font=(FONT_FAMILY, 18, "bold"),
                     text_color="white"
                     ).place(relx=0.5, rely=0.5, anchor="center")

        head_text = ctk.CTkFrame(head, fg_color="transparent")
        head_text.pack(side="left", padx=(14, 0))
        ctk.CTkLabel(head_text, text="영상 상세 정보",
                     font=(FONT_FAMILY, 15, "bold"),
                     text_color=TEXT, anchor="w"
                     ).pack(anchor="w")
        ctk.CTkLabel(head_text, text="메타데이터 + URL + 빠른 분석",
                     font=(FONT_FAMILY, 11),
                     text_color=TEXT_3, anchor="w"
                     ).pack(anchor="w", pady=(2, 0))

        # ── 통계 3개 카드 (재생시간 / 조회수 / 채널) ─────────────────────
        stats_row = ctk.CTkFrame(self.info_host, fg_color="transparent")
        stats_row.pack(fill="x", pady=(0, 14))

        stats = [
            ("재생시간", duration),
            ("조회수",   views),
            ("채널",     channel),
        ]
        for i, (label, value) in enumerate(stats):
            card = ctk.CTkFrame(
                stats_row, fg_color=SURFACE, corner_radius=12,
                border_width=1, border_color=BORDER,
            )
            card.grid(row=0, column=i, sticky="nsew",
                       padx=(0 if i == 0 else 8, 0))
            stats_row.grid_columnconfigure(i, weight=1, uniform="s")

            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(fill="x", padx=18, pady=14)

            ctk.CTkLabel(inner, text=label, font=F_XS,
                         text_color=TEXT_3, anchor="w"
                         ).pack(anchor="w")

            ctk.CTkLabel(inner,
                text=textwrap.shorten(value, width=20, placeholder="…") if value else "—",
                font=(FONT_KR, 16, "bold"), text_color=TEXT, anchor="w"
                ).pack(anchor="w", pady=(6, 0))

        # ── 제목 카드 ────────────────────────────────────────────────────
        title_card = ctk.CTkFrame(
            self.info_host, fg_color=SURFACE, corner_radius=12,
            border_width=1, border_color=BORDER,
        )
        title_card.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(title_card, text="제목", font=F_XS,
                     text_color=TEXT_3, anchor="w"
                     ).pack(anchor="w", padx=18, pady=(14, 4))
        ctk.CTkLabel(title_card, text=title,
                     font=(FONT_KR, 14, "bold"), text_color=TEXT,
                     anchor="w", justify="left", wraplength=560
                     ).pack(anchor="w", padx=18, pady=(0, 14), fill="x")

        # ── URL 카드 ─────────────────────────────────────────────────────
        url_card = ctk.CTkFrame(
            self.info_host, fg_color=SURFACE, corner_radius=12,
            border_width=1, border_color=BORDER,
        )
        url_card.pack(fill="x", pady=(0, 12))

        u_top = ctk.CTkFrame(url_card, fg_color="transparent")
        u_top.pack(fill="x", padx=18, pady=(14, 4))
        ctk.CTkLabel(u_top, text="URL", font=F_XS,
                     text_color=TEXT_3, anchor="w"
                     ).pack(side="left")

        ctk.CTkButton(
            u_top, text="브라우저에서 열기", width=140, height=24,
            font=F_XS, fg_color="transparent", hover_color=BRAND_BG,
            text_color=TEXT_BRAND, border_width=1, border_color=BRAND_BORDER,
            corner_radius=6,
            command=lambda u=url: subprocess.Popen(["open", u]),
        ).pack(side="right")

        ctk.CTkLabel(url_card, text=url,
                     font=(FONT_FAMILY, 12), text_color=TEXT_2,
                     anchor="w", justify="left", wraplength=560
                     ).pack(anchor="w", padx=18, pady=(0, 14), fill="x")

        # 정보 탭 카드들 추가 후 휠 재바인딩

    def _quick_dl_video(self):
        """detail 화면의 'MP4 받기' 버튼 핸들러."""
        self._start_download(audio_only=False)

    def _quick_dl_audio(self):
        """detail 화면의 'MP3' 버튼 핸들러."""
        self._start_download(audio_only=True)

    # ── 푸터 (슬림 — 상태 + 진행률 only, 형식/다운로드는 detail로 이동) ──────
    def _build_footer(self):
        ctk.CTkFrame(self._main, fg_color=BORDER, height=1,
                     corner_radius=0).pack(fill="x")

        foot = ctk.CTkFrame(self._main, fg_color=SURFACE, height=36,
                             corner_radius=0)
        foot.pack(fill="x")
        foot.pack_propagate(False)

        inner = ctk.CTkFrame(foot, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=20, pady=8)

        # 상태 (좌측, status bar 통합)
        self._sv = tk.StringVar(value="")
        self._sl = ctk.CTkLabel(inner, textvariable=self._sv,
                                 font=F_SM, text_color=TEXT_3, anchor="w")
        self._sl.pack(side="left", fill="x", expand=True)

        # 진행률 (우측, 다운로드 중에만 의미)
        self.prog_pct = ctk.CTkLabel(inner, text="", font=F_SM,
                                      text_color=TEXT_BRAND, width=40)
        self.prog_pct.pack(side="right", padx=(8, 0))

        self.prog = ctk.CTkProgressBar(
            inner, height=4, corner_radius=2, width=160,
            progress_color=BRAND, fg_color=SURFACE_3,
        )
        self.prog.pack(side="right", pady=8)
        self.prog.set(0)

    # ── 상태 / 진행률 ────────────────────────────────────────────────────────
    def set_status(self, text, kind="info"):
        colors = {"info": TEXT_2, "warn": AMBER, "ok": EMERALD, "err": ROSE}
        self.after(0, lambda: (
            self._sv.set(text),
            self._sl.configure(text_color=colors.get(kind, TEXT_2)),
        ))

    def set_progress(self, v):
        def _apply():
            self.prog.set(v)
            self.prog_pct.configure(text=f"{int(v * 100)}%" if v > 0 else "")
        self.after(0, _apply)

    # ── 범용 스크롤 핸들러 (macOS · Windows · Linux 모두) ──────────────────
    def _install_scroll_handlers(self):
        """플랫폼별 스크롤 이벤트를 모두 잡아 픽셀 단위로 yview_moveto.

        잡는 이벤트
            <TouchpadScroll>  macOS 트랙패드 (Tk 9.0+)
            <MouseWheel>      모든 플랫폼의 마우스 휠 / Win·macOS 트랙패드
            <Button-4>/<5>    Linux X11 휠 위/아래
            <Up>/<Down>       모든 플랫폼 키보드 fallback

        픽셀 단위(`yview_moveto`)로 스크롤 → 트랙패드/휠이 자연스럽게 부드러움.
        `yview_scroll(N, 'units')`는 줄 단위라 트랙패드 느낌이 끊김.
        """
        def _find_innermost(x, y):
            """(x,y)의 가장 안쪽 스크롤 영역 찾기. → (frame, orient) 또는 None."""
            scrollables = [
                (self.card_list, "y"), (self.welcome_pane, "y"),
                (self.detail_scroll, "y"), (self.search_pane, "y"),
                (self.downloads_pane, "y"), (self.settings_pane, "y"),
            ]
            if self.trending_row_widget is not None:
                scrollables.append((self.trending_row_widget.scroll, "x"))

            candidates = []
            for sf, orient in scrollables:
                try:
                    if not sf.winfo_exists() or not sf.winfo_viewable():
                        continue
                    wx, wy = sf.winfo_rootx(), sf.winfo_rooty()
                    ww, wh = sf.winfo_width(), sf.winfo_height()
                    if wx <= x <= wx + ww and wy <= y <= wy + wh:
                        candidates.append((ww * wh, sf, orient))
                except Exception:
                    continue
            if not candidates:
                return None, None
            candidates.sort(key=lambda c: c[0])   # 가장 안쪽 우선
            return candidates[0][1], candidates[0][2]

        def _scroll_pixels(x, y, dy_pixels):
            """(x,y)의 가장 안쪽 영역을 dy_pixels(부호) 만큼 픽셀 스크롤."""
            sf, orient = _find_innermost(x, y)
            if sf is None: return
            canvas = getattr(sf, "_parent_canvas", None)
            if canvas is None: return
            try:
                bbox = canvas.bbox("all")
                if not bbox: return
                if orient == "y":
                    total = bbox[3] - bbox[1]
                    if total <= 0: return
                    view = canvas.yview()
                    visible_ratio = view[1] - view[0]
                    delta_ratio = dy_pixels / total
                    new_top = max(0.0,
                                   min(1.0 - visible_ratio, view[0] + delta_ratio))
                    canvas.yview_moveto(new_top)
                else:
                    total = bbox[2] - bbox[0]
                    if total <= 0: return
                    view = canvas.xview()
                    visible_ratio = view[1] - view[0]
                    delta_ratio = dy_pixels / total
                    new_left = max(0.0,
                                    min(1.0 - visible_ratio, view[0] + delta_ratio))
                    canvas.xview_moveto(new_left)
            except Exception:
                pass

        # ── macOS 트랙패드 (Tk 9.0+) ────────────────────────────────────
        # Tk 9.0의 <TouchpadScroll> delta는 32비트에 X·Y가 패킹됨:
        #   high 16 bits = X 델타 (signed short)
        #   low  16 bits = Y 델타 (signed short)
        # 그대로 곱하면 X 델타가 끼었을 때 거대한 값이 나와서
        # 맨 위/아래로 튀는 현상 발생. 비트 마스킹으로 분리.
        def _unpack16(v):
            v = v & 0xFFFF
            return v - 0x10000 if v >= 0x8000 else v   # signed 16-bit

        def _on_touchpad(e):
            raw = e.delta or 0
            dy_raw = _unpack16(raw)            # 하위 16비트 = Y
            dx_raw = _unpack16(raw >> 16)      # 상위 16비트 = X
            # 가장 안쪽 영역이 가로면 X 사용, 그 외엔 Y
            sf, orient = _find_innermost(e.x_root, e.y_root)
            if sf is None: return
            if orient == "x":
                d = dx_raw if dx_raw else dy_raw
            else:
                d = dy_raw
            dy = -int(d * 6)                   # 한 틱당 6px
            if dy == 0: return
            _scroll_pixels(e.x_root, e.y_root, dy)

        # ── 마우스 휠 (모든 플랫폼) ────────────────────────────────────
        # 플랫폼별 delta 스케일:
        #   Windows  : 120의 배수 (한 노치 = 120) → 1 노치 = 60px
        #   macOS 휠 : 작은 정수 (1~5)             → 1 = 30px
        #   Linux    : 보통 Button-4/5 이지만 일부는 MouseWheel도 보냄
        def _on_wheel(e):
            d = e.delta or 0
            if abs(d) >= 120:
                dy = -int(d / 2)        # Windows
            else:
                dy = -int(d * 30)        # macOS / Linux 마우스 휠
            if dy == 0: return
            _scroll_pixels(e.x_root, e.y_root, dy)

        # ── Linux X11 휠 (Button-4 = 위, Button-5 = 아래) ──────────────
        def _on_button4(e):
            _scroll_pixels(e.x_root, e.y_root, -60)
        def _on_button5(e):
            _scroll_pixels(e.x_root, e.y_root, 60)

        # ── 키보드 ↑↓ fallback (포커스 영역 / 마우스 위치 기준) ───────
        def _on_key_up(_e):
            _scroll_pixels(self.winfo_pointerx(), self.winfo_pointery(), -40)
        def _on_key_down(_e):
            _scroll_pixels(self.winfo_pointerx(), self.winfo_pointery(), 40)

        bindings = [
            ("<MouseWheel>",     _on_wheel),
            ("<TouchpadScroll>", _on_touchpad),   # Tk 9.0 macOS만 발화
            ("<Button-4>",       _on_button4),    # Linux X11
            ("<Button-5>",       _on_button5),    # Linux X11
            ("<KeyPress-Up>",    _on_key_up),
            ("<KeyPress-Down>",  _on_key_down),
        ]
        for ev, h in bindings:
            try:
                self.bind_all(ev, h, add="+")
            except Exception:
                # 일부 이벤트는 플랫폼에 따라 존재하지 않을 수 있음
                # (예: macOS에 Button-4/5 없음, Win에 TouchpadScroll 없음)
                pass

    # ── 트렌딩 로드 (앱 시작 시 1회) ─────────────────────────────────────────
    def _load_trending(self):
        """좌측 헤더를 'TRENDING' 모드로 바꾸고 워커 실행."""
        if svc.yt_dlp is None: return
        self.left_mode.configure(text="TRENDING")
        self.left_title.configure(text="인기 영상")
        self.set_status("인기 영상을 불러오는 중…")
        threading.Thread(target=self._trending_worker, daemon=True).start()

    def _trending_worker(self):
        """별도 스레드: 인기 영상 수집 → 좌측 카드 + Welcome Hero/Row 채움."""
        try:
            results = svc.fetch_trending(count=self.settings["search_count"])
            self.results = results
            # 좌측 카드 (랭킹 표시)
            self.after(0, lambda: self._render_results(show_rank=True))
            if results:
                # Welcome #1 — 큰 Featured Hero
                self.after(0, lambda: self.update_welcome_featured(results[0]))
                # Welcome 가로 row — 2위부터 최대 12개
                if len(results) > 1:
                    self.after(0,
                        lambda: self.update_welcome_row(results[1:13]))
            self.set_status(f"인기 영상 {len(results)}개 불러옴", "ok")
        except Exception as ex:
            self.set_status(f"트렌딩 로드 실패: {ex}", "err")

    # ── 검색 ─────────────────────────────────────────────────────────────────
    def on_search(self):
        """검색 트리거. 헤더 검색창 Enter 또는 카테고리 칩 클릭에서 호출됨."""
        kw = self.search_var.get().strip()
        if not kw: return
        if svc.yt_dlp is None:
            messagebox.showerror("오류", "yt-dlp 미설치"); return
        self.left_mode.configure(text="SEARCH")
        self.left_title.configure(text=f"'{kw}'")
        self.set_status("검색 중…")
        self._clear_results()
        threading.Thread(target=self._search_worker, args=(kw,), daemon=True).start()

    def _clear_results(self):
        for c in self.cards:
            try: c.destroy()
            except Exception: pass
        self.cards = []
        self.results = []
        self.selected_idx = None
        self.count_lbl.configure(text="")
        self.welcome_pane.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.detail_pane.place_forget()

    def _search_worker(self, kw):
        try:
            results = svc.search_videos(kw, count=self.settings["search_count"])
            self.results = results
            self.after(0, lambda: self._render_results(show_rank=False))
            self.set_status(f"{len(results)}개 영상을 찾았습니다", "ok")
        except Exception as ex:
            self.set_status(f"검색 실패: {ex}", "err")

    def _render_results(self, show_rank=False):
        # 기존 카드 정리
        for c in self.cards:
            try: c.destroy()
            except Exception: pass
        self.cards = []

        self.count_lbl.configure(text=f"{len(self.results)}개")
        for i, entry in enumerate(self.results):
            card = VideoCard(
                self.card_list, idx=i, entry=entry,
                on_click=self.on_select, on_hover=self._on_card_hover,
                rank=(i + 1) if show_rank else None,
            )
            card.pack(fill="x", padx=8, pady=(0, 4))
            self.cards.append(card)

            url = svc.pick_thumbnail_url(entry, "mq")
            if url:
                threading.Thread(
                    target=self._load_card_thumb, args=(url, i),
                    daemon=True,
                ).start()

        # 새 카드들에 휠 바인딩 적용 (렌더 후 위젯 트리가 안정된 다음)

    def _load_card_thumb(self, url, idx):
        photo = svc.load_thumbnail(url, CARD_THUMB_W, CARD_THUMB_H)
        if photo and idx < len(self.cards):
            self.after(0, lambda: self.cards[idx].set_thumbnail(photo))

    def _on_card_hover(self, idx, enter):
        if idx < len(self.cards):
            self.cards[idx].set_hover(enter)

    # ── 영상 선택 → 상세 표시 + 자동 분석 트리거 ─────────────────────────────
    def on_select(self, idx):
        """좌측 카드 / Featured Hero / 가로 row 클릭 시 공통 진입점."""
        # 이전 선택 카드 하이라이트 해제
        if self.selected_idx is not None and self.selected_idx < len(self.cards):
            self.cards[self.selected_idx].set_selected(False)
        self.selected_idx = idx
        self.cards[idx].set_selected(True)
        self._show_detail(self.results[idx])

    def _show_detail(self, entry):
        self.welcome_pane.place_forget()
        self.detail_pane.place(relx=0, rely=0, relwidth=1, relheight=1)

        title    = entry.get("title", "")
        channel  = entry.get("channel") or entry.get("uploader") or ""
        duration = svc.fmt_duration(entry.get("duration"))
        views    = svc.fmt_views(entry.get("view_count"))

        # 보고서 변수: video_url — 선택된 영상 URL 저장
        self.video_url = svc.get_video_url(entry)
        # 새 영상이므로 이전 요약/관련 영상 비움
        self.summary_text   = ""
        self.comment_text   = ""
        self.related_videos = []

        self.d_channel_chip.configure(text=channel)
        self.d_title.configure(text=title)
        self.d_stats.configure(text=f"{duration}   ·   {views}")

        self.detail_thumb.configure(image="")
        self.detail_thumb_ref = None
        url = svc.pick_thumbnail_url(entry, "hq")
        if url:
            threading.Thread(target=self._load_detail_thumb,
                             args=(url,), daemon=True).start()

        self._populate_info_tab(entry)
        self._switch_tab("summary")

        # ── 자동 분석 (settings에서 OFF 가능) ───────────────────────────
        self._req_id += 1
        rid = self._req_id
        if self.settings["auto_analyze"]:
            self._kickoff_summary(entry, rid)
            self._kickoff_comments(entry, rid)
            self.set_status("AI 분석 중…")
        else:
            self._tab_write("summary",
                "자동 분석이 꺼져 있습니다.\n"
                "상단의 '다시 분석' 버튼을 눌러 시작하세요.")
            self._tab_write("comments",
                "자동 분석이 꺼져 있습니다.\n"
                "상단의 '다시 분석' 버튼을 눌러 시작하세요.")

        # 관련 영상 수집 — 보고서 변수 related_videos 채움
        threading.Thread(target=self._related_worker,
                         args=(entry, rid), daemon=True).start()

    def _kickoff_summary(self, entry, rid):
        """자막 → 요약 워커 시작 (영상 클릭 시 자동, 또는 버튼 클릭)."""
        if not svc.GEMINI_OK:
            self._tab_write("summary", "google-genai 패키지가 설치되어 있지 않습니다.")
            return
        if not GEMINI_API_KEY:
            self._tab_write("summary",
                "GEMINI_API_KEY가 설정되지 않았습니다.\n"
                "설정 페이지에서 .env 파일을 열어 키를 등록해 주세요.")
            return
        self._tab_write("summary", "자막을 가져오는 중…")
        threading.Thread(target=self._summary_worker,
                         args=(entry, rid), daemon=True).start()

    def _kickoff_comments(self, entry, rid):
        if not svc.GEMINI_OK or not GEMINI_API_KEY:
            self._tab_write("comments", "Gemini API가 설정되지 않았습니다.")
            return
        self._tab_write("comments", "댓글을 가져오는 중…")
        threading.Thread(target=self._comment_worker,
                         args=(entry, rid), daemon=True).start()

    def _load_detail_thumb(self, url):
        photo = svc.load_thumbnail(url, DETAIL_THUMB_W, DETAIL_THUMB_H)
        if photo:
            self.detail_thumb_ref = photo
            self.after(0, lambda: self.detail_thumb.configure(
                image=photo, width=0, height=0))

    # ── AI 분석 워커 (자막/댓글 → Gemini) ────────────────────────────────────
    # 워커는 모두 워커 스레드에서 실행됨. rid 비교로 stale 결과 차단.
    # 사용자가 도중에 다른 영상을 클릭하면 self._req_id가 바뀌므로
    # 이전 워커의 결과는 GUI에 반영되지 않고 조용히 폐기된다.
    def _summary_worker(self, entry, rid):
        """자막 → Gemini 영상 요약. self._req_id가 변하면 결과 폐기."""
        if rid != self._req_id: return
        url = svc.get_video_url(entry)
        try:
            text = svc.fetch_subtitles(url)
        except Exception as ex:
            if rid == self._req_id:
                self.after(0, lambda: self._tab_write("summary", f"❌  자막 수집 실패: {ex}"))
            return

        if rid != self._req_id: return
        if not text:
            self.after(0, lambda: self._tab_write(
                "summary",
                "이 영상은 자막이 없거나 자동 생성 자막이 비활성화되어 있습니다.\n"
                "다른 영상을 선택해 보세요."))
            return

        try:
            result = svc.summarize_video(text)
            if rid == self._req_id:
                # 보고서 변수 summary_text 채움
                self.summary_text = result
                self.after(0, lambda: self._tab_write(
                    "summary", result))
                self.set_status("요약 완료", "ok")
        except Exception as ex:
            if rid == self._req_id:
                self.after(0, lambda: self._tab_write("summary", f"❌  Gemini 오류: {ex}"))
                self.set_status(f"Gemini 오류: {ex}", "err")

    def _comment_worker(self, entry, rid):
        if rid != self._req_id: return
        url = svc.get_video_url(entry)
        try:
            comments = svc.fetch_comments(url, count=self.settings["comment_count"])
        except Exception as ex:
            if rid == self._req_id:
                self.after(0, lambda: self._tab_write("comments", f"❌  댓글 수집 실패: {ex}"))
            return

        if rid != self._req_id: return
        if not comments:
            self.after(0, lambda: self._tab_write(
                "comments", "댓글이 없거나 비활성화된 영상입니다."))
            return

        try:
            result = svc.summarize_comments(comments)
            if rid == self._req_id:
                # 보고서 변수 comment_text 채움
                self.comment_text = result
                self.after(0, lambda: self._tab_write(
                    "comments", result))
                self.set_status("댓글 요약 완료", "ok")
        except Exception as ex:
            if rid == self._req_id:
                self.after(0, lambda: self._tab_write("comments", f"❌  Gemini 오류: {ex}"))
                self.set_status(f"Gemini 오류: {ex}", "err")

    # ── 관련 영상 수집 워커 ─────────────────────────────────────────────────
    # 보고서 변수 related_videos: 추천 화면에 보여줄 관련 동영상 목록.
    # 채널명을 키워드로 ytsearch5 호출 → 자기 자신 제외 → 최대 5개.
    def _related_worker(self, entry, rid):
        """관련 영상 검색 (채널명 우선, 없으면 제목 첫 3단어)."""
        if rid != self._req_id: return
        channel = entry.get("channel") or entry.get("uploader") or ""
        query = channel or " ".join(entry.get("title", "").split()[:3])
        if not query: return
        try:
            cur_id = entry.get("id", "")
            results = svc.search_videos(query, count=6)
            related = [r for r in results if r.get("id") != cur_id][:5]
            if rid != self._req_id: return
            self.related_videos = related
            self.after(0, lambda: self._render_related(related))
        except Exception:
            pass

    def _render_related(self, entries):
        """detail_pane 하단에 '관련 영상' 가로 row 렌더."""
        # 기존 row 정리
        for w in self.related_host.winfo_children():
            w.destroy()
        if not entries: return

        row = HorizontalRow(self.related_host, title="관련 영상",
                             count_label=f"{len(entries)}개")
        row.pack(fill="x")

        def _on_click(picked):
            # 관련 영상 클릭 → 카드 선택 해제 + 그 영상으로 detail 새로 그림
            if self.selected_idx is not None and self.selected_idx < len(self.cards):
                self.cards[self.selected_idx].set_selected(False)
            self.selected_idx = None
            self._show_detail(picked)

        for entry in entries:
            card = row.add_card(entry, _on_click)
            url = svc.pick_thumbnail_url(entry, "mq")
            if url:
                threading.Thread(target=self._load_mini_thumb,
                                 args=(card, url), daemon=True).start()

        # 새 row 추가 후 휠 재바인딩

    # ── 다운로드 트리거 ──────────────────────────────────────────────────────
    def _start_download(self, audio_only):
        """detail의 MP4/MP3 버튼이 호출. 영상 선택 + 의존성 확인 후 워커 시작."""
        if self.selected_idx is None:
            messagebox.showinfo("안내", "먼저 영상을 선택하세요."); return
        if svc.yt_dlp is None:
            messagebox.showerror("오류", "yt-dlp 미설치"); return
        url = svc.get_video_url(self.results[self.selected_idx])
        self.set_progress(0)
        self.set_status("다운로드 준비 중…")
        threading.Thread(target=self._dl_worker,
                         args=(url, audio_only), daemon=True).start()

    def _dl_worker(self, url, audio_only):
        """별도 스레드: yt-dlp로 다운로드 실행. 진행률은 _dl_hook에서 갱신."""
        try:
            svc.download_video(url, audio_only=audio_only,
                                progress_hook=self._dl_hook)
            self.set_progress(1.0)
            kind = "MP3" if audio_only else "MP4"
            self.set_status(f"{kind} 다운로드 완료  →  {DOWNLOAD_DIR}", "ok")

            # 보고서 변수 history_data 갱신 — {영상 제목: 다운로드 횟수}
            if self.selected_idx is not None \
                    and self.selected_idx < len(self.results):
                title = self.results[self.selected_idx].get(
                    "title", "Unknown")
                self.history_data[title] = \
                    self.history_data.get(title, 0) + 1
                self._save_history()
        except Exception as ex:
            self.set_status(f"다운로드 실패: {ex}", "err")

    def _dl_hook(self, d):
        st = d.get("status")
        if st == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done  = d.get("downloaded_bytes", 0)
            if total:
                frac = done / total
                self.set_progress(frac)
                spd = d.get("speed") or 0
                spd_mb = spd / (1024 * 1024) if spd else 0
                self.set_status(f"다운로드 중  {int(frac*100)}%  ({spd_mb:.1f} MB/s)")
        elif st == "finished":
            self.set_status("변환·후처리 중…")

    # ── PDF ──────────────────────────────────────────────────────────────────
    def on_export_pdf(self):
        if not svc.FPDF_OK:
            messagebox.showerror("오류", "pip install fpdf2"); return
        if self.selected_idx is None:
            messagebox.showinfo("안내", "먼저 영상을 선택하세요."); return

        entry = self.results[self.selected_idx]
        # 보고서 변수 summary_text · comment_text 를 직접 사용
        summary  = self.summary_text or \
                   self._tabs["summary"]["text"].get("1.0", "end").strip()
        comments = self.comment_text or \
                   self._tabs["comments"]["text"].get("1.0", "end").strip()

        path = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF 파일", "*.pdf")],
            initialfile=f"{entry.get('title', 'summary')[:40]}.pdf",
        )
        if not path: return

        title   = entry.get("title", "")
        channel = entry.get("channel") or entry.get("uploader", "")

        def _worker():
            try:
                svc.export_pdf(path, title, channel, summary, comments)
                self.set_status(f"PDF 저장 완료: {path}", "ok")
            except Exception as ex:
                self.set_status(f"PDF 저장 실패: {ex}", "err")

        threading.Thread(target=_worker, daemon=True).start()
