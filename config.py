# -*- coding: utf-8 -*-
"""
config.py — 앱 전체에서 공유하는 상수 모음.

여기 모인 것:
    경로            DOWNLOAD_DIR, SUBS_DIR, PROJECT_DIR
    API 키 로드      .env 자동 파싱 → GEMINI_API_KEY
    색상 팔레트     라이트 테마 (BG, SURFACE, BRAND, TEXT 계열 등)
    폰트 튜플       F_BODY, F_H1, F_HERO 등
    레이아웃 사이즈  WINDOW_W/H, NAV_W, SIDEBAR_W 등
    런타임 기본값    DEFAULTS (앱 실행 중 settings 페이지에서 변경 가능)

다른 모듈에서:
    from config import *
"""

import os

# ── 경로 ─────────────────────────────────────────────────────────────────────
PROJECT_DIR  = os.path.dirname(os.path.abspath(__file__))
DOWNLOAD_DIR = os.path.join(PROJECT_DIR, "downloads")
SUBS_DIR     = os.path.join(DOWNLOAD_DIR, "_subs")

# ── 검색 설정 (기본값 — settings 페이지에서 런타임 변경 가능) ──────────────
SEARCH_COUNT = 15           # ytsearch{N}: 검색 결과 개수
COMMENT_COUNT = 30          # 분석할 댓글 개수

# 런타임 설정 (앱 인스턴스가 읽고 씀)
DEFAULTS = {
    "search_count":  SEARCH_COUNT,
    "comment_count": COMMENT_COUNT,
    "auto_analyze":  True,         # 영상 클릭 시 자동 AI 분석
    "default_fmt":   "video",      # 기본 다운로드 형식: "video" | "audio"
}

# ── API ──────────────────────────────────────────────────────────────────────
# .env 파일을 자동 로드
def _load_env():
    env_path = os.path.join(PROJECT_DIR, ".env")
    if not os.path.exists(env_path):
        return
    for line in open(env_path, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

_load_env()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# ── 색상 팔레트 (라이트 테마, 세련된 보라 액센트) ─────────────────────────────
# 배경 / 표면
BG           = "#fafbfc"     # 최외각 배경
SURFACE      = "#ffffff"     # 카드/패널 흰색
SURFACE_2    = "#f8f9fb"     # 약간 어두운 면 (입력)
SURFACE_3    = "#f1f3f7"     # 더 어두운 면 (구분 박스)
SIDEBAR_BG   = "#f9fafb"     # 좌측 패널 배경

# 보라 브랜드 컬러
BRAND        = "#6d28d9"     # 메인 보라
BRAND_HOV    = "#5b21b6"     # 진한 보라 (hover)
BRAND_LIGHT  = "#8b5cf6"     # 연한 보라
BRAND_BG     = "#f5f3ff"     # 보라 배경 (옅음)
BRAND_BG_2   = "#ede9fe"     # 보라 배경 (진함)
BRAND_BORDER = "#c4b5fd"     # 보라 경계선

# 보조 컬러
INDIGO       = "#4f46e5"     # 댓글 요약 버튼
INDIGO_HOV   = "#3730a3"
PINK         = "#ec4899"     # 그라데이션 보조
EMERALD      = "#059669"     # 성공
AMBER        = "#d97706"     # 경고
ROSE         = "#dc2626"     # 오류

# 텍스트
TEXT         = "#0f172a"     # 가장 진한 텍스트
TEXT_2       = "#475569"     # 중간 텍스트
TEXT_3       = "#94a3b8"     # 옅은 텍스트
TEXT_BRAND   = "#6d28d9"     # 보라 텍스트
TEXT_INV     = "#ffffff"     # 버튼 위 흰색 텍스트

# 경계선
BORDER       = "#e5e7eb"     # 일반 경계
BORDER_HOV   = "#d1d5db"     # 호버 경계
BORDER_DARK  = "#cbd5e1"     # 더 진한 경계

# ── 폰트 (Linear/Notion 참고 — 한 단계씩 크게) ───────────────────────────────
FONT_FAMILY = "Helvetica"

# 한국어 가독성 좋은 시스템 폰트 (탭 본문 등 긴 한글 표시)
import sys as _sys
if _sys.platform == "darwin":
    FONT_KR = "Apple SD Gothic Neo"
elif _sys.platform.startswith("win"):
    FONT_KR = "Malgun Gothic"
else:
    FONT_KR = "Noto Sans CJK KR"

F_HERO    = (FONT_FAMILY, 32, "bold")    # 히어로 타이틀 (welcome)
F_DISPLAY = (FONT_FAMILY, 25, "bold")    # 큰 헤딩
F_TITLE   = (FONT_FAMILY, 19, "bold")    # 영상 제목
F_H1      = (FONT_FAMILY, 16, "bold")    # 카드 제목
F_H2      = (FONT_FAMILY, 14, "bold")    # 섹션 제목
F_BODY_L  = (FONT_FAMILY, 14)            # 본문 큰
F_BODY    = (FONT_FAMILY, 13)            # 본문
F_BODY_B  = (FONT_FAMILY, 13, "bold")    # 본문 볼드
F_SM      = (FONT_FAMILY, 12)            # 작은 텍스트
F_SM_B    = (FONT_FAMILY, 12, "bold")    # 작은 볼드
F_XS      = (FONT_FAMILY, 11)            # 라벨/배지
F_LOGO    = (FONT_FAMILY, 19, "bold")    # 로고 텍스트
F_RANK    = (FONT_FAMILY, 22, "bold")    # 카드 랭킹 번호
F_RANK_BIG = (FONT_FAMILY, 56, "bold")   # 히어로 랭킹 번호

# ── 사이즈 ───────────────────────────────────────────────────────────────────
WINDOW_W     = 1440
WINDOW_H     = 900
NAV_W        = 72            # 좌측 아이콘 nav 폭 (VS Code / Spotify 스타일)
SIDEBAR_W    = 400

CARD_THUMB_W = 104
CARD_THUMB_H = 60

DETAIL_THUMB_W = 400
DETAIL_THUMB_H = 225

FEATURED_THUMB_W = 480       # Welcome featured hero
FEATURED_THUMB_H = 270

# ── 카테고리 ─────────────────────────────────────────────────────────────────
# 검색창 아래 빠른 검색 칩
CATEGORIES = [
    ("🎵", "음악"),
    ("🎮", "게임"),
    ("📰", "뉴스"),
    ("⚽", "스포츠"),
    ("🎬", "영화"),
    ("🍳", "요리"),
    ("✈️", "여행"),
    ("📚", "공부"),
]
