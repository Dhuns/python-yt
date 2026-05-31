# -*- coding: utf-8 -*-
"""
services.py — 백엔드 함수 모음.

UI를 그리는 코드(app.py, widgets.py)는 여기 함수만 호출하면 됨.
모든 함수는 **동기**이며 네트워크 호출이 들어가므로 반드시
워커 스레드(threading.Thread)에서 호출해야 GUI가 멈추지 않음.

제공 함수
    fetch_trending(count)        인기 영상 목록 (yt-dlp + 폴백 검색)
    search_videos(keyword, count) 키워드/URL 검색
    download_video(url, audio_only=, progress_hook=)  MP4 또는 MP3 다운로드
    fetch_subtitles(url)         자막 텍스트 추출
    fetch_comments(url, count)   인기 댓글 리스트
    summarize_video(subtitle)    Gemini 영상 요약
    summarize_comments(list)     Gemini 댓글 반응 요약
    load_thumbnail(url, w, h)    PhotoImage (썸네일 로드)
    export_pdf(path, ...)        요약을 PDF로 저장

    fmt_duration(seconds)        "1:42" 같이 포맷
    fmt_views(count)             "1.2M회" 같이 포맷
    get_video_url(entry)         entry dict → 정상 YouTube URL
    pick_thumbnail_url(entry)    entry dict → 썸네일 URL 후보 1개

    GEMINI_OK / yt_dlp / PIL_OK / REQ_OK / FPDF_OK
        선택적 라이브러리 설치 여부 (체크용 플래그)
"""

import os
import io
from datetime import datetime

from config import (
    DOWNLOAD_DIR, SUBS_DIR, SEARCH_COUNT, COMMENT_COUNT, GEMINI_API_KEY,
)

# ── 선택적 의존성 ────────────────────────────────────────────────────────────
try:
    import yt_dlp
except ImportError:
    yt_dlp = None

try:
    from PIL import Image, ImageTk
    PIL_OK = True
except ImportError:
    PIL_OK = False

try:
    import requests
    REQ_OK = True
except ImportError:
    REQ_OK = False

# Gemini SDK — 여러 모델 폴백 (무료 quota 분산)
# 가벼운 모델부터 시도해서 한도 초과 시 다음 모델로 폴백
GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-1.5-flash",
    "gemini-1.5-flash-8b",
]
GEMINI_OK = False
_gemini_call = None
try:
    from google import genai as _genai_new
    def _gemini_call(key, prompt):
        client = _genai_new.Client(api_key=key)
        last_err = None
        for model in GEMINI_MODELS:
            try:
                return client.models.generate_content(
                    model=model, contents=prompt
                ).text
            except Exception as ex:
                last_err = ex
                # 429(quota), 503(서버 과부하), 404(모델 없음)면 다음 모델로
                msg = str(ex)
                if any(x in msg for x in ("429", "503", "404", "RESOURCE_EXHAUSTED",
                                            "UNAVAILABLE", "NOT_FOUND")):
                    continue
                raise   # 다른 에러는 즉시 노출
        raise last_err
    GEMINI_OK = True
except ImportError:
    try:
        import google.generativeai as _genai_old
        def _gemini_call(key, prompt):
            _genai_old.configure(api_key=key)
            last_err = None
            for model in GEMINI_MODELS:
                try:
                    return _genai_old.GenerativeModel(model).generate_content(prompt).text
                except Exception as ex:
                    last_err = ex
                    msg = str(ex)
                    if any(x in msg for x in ("429", "503", "404", "RESOURCE_EXHAUSTED")):
                        continue
                    raise
            raise last_err
        GEMINI_OK = True
    except ImportError:
        pass

try:
    from fpdf import FPDF
    FPDF_OK = True
except ImportError:
    FPDF_OK = False


# ── 의존성 체크 ──────────────────────────────────────────────────────────────
def missing_deps():
    miss = []
    if not yt_dlp: miss.append("yt-dlp")
    if not PIL_OK: miss.append("Pillow")
    if not REQ_OK: miss.append("requests")
    return miss


# ── 포맷 헬퍼 ────────────────────────────────────────────────────────────────
def fmt_duration(sec):
    if not sec: return "--:--"
    s = int(sec); h = s // 3600; m = (s % 3600) // 60; s = s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_views(n):
    if not n: return "조회수 정보 없음"
    n = int(n)
    if n >= 100_000_000: return f"{n/100_000_000:.1f}억회"
    if n >= 10_000:      return f"{n/10_000:.1f}만회"
    if n >= 1_000:       return f"{n/1_000:.1f}천회"
    return f"{n:,}회"


def get_video_url(entry):
    """검색 결과 entry에서 실제 YouTube URL을 추출."""
    url = entry.get("webpage_url") or entry.get("url") or entry.get("id", "")
    if url and not url.startswith("http"):
        url = f"https://www.youtube.com/watch?v={url}"
    return url


def pick_thumbnail_url(entry, quality="mq"):
    """entry에서 가장 큰 썸네일 URL을 고름."""
    thumbs = entry.get("thumbnails") or []
    ordered = sorted(
        [t for t in thumbs if t.get("url")],
        key=lambda t: t.get("width", 0) or 0,
        reverse=True,
    )
    if ordered:
        return ordered[0]["url"]
    vid = entry.get("id", "")
    if vid:
        q = "hqdefault" if quality == "hq" else "mqdefault"
        return f"https://img.youtube.com/vi/{vid}/{q}.jpg"
    return None


# ── 0. 트렌딩 ────────────────────────────────────────────────────────────────
def fetch_trending(count=SEARCH_COUNT):
    """유튜브 인기 영상 — 트렌딩 페이지 시도 후 폴백 검색."""
    if not yt_dlp:
        raise RuntimeError("yt-dlp 미설치")

    # 시도 1: 정식 트렌딩 페이지 (자주 redirect됨)
    opts = {"quiet": True, "extract_flat": "in_playlist",
            "skip_download": True, "playlistend": count}
    for url in (
        "https://www.youtube.com/feed/trending",
        "https://www.youtube.com/feed/explore",
    ):
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
            entries = [e for e in (info.get("entries") or []) if e]
            if entries:
                return entries[:count]
        except Exception:
            continue

    # 폴백: 한국 인기 영상 검색
    try:
        return search_videos("한국 인기 영상", count=count)
    except Exception:
        return []


# ── 1. 검색 ──────────────────────────────────────────────────────────────────
def search_videos(keyword, count=SEARCH_COUNT):
    """키워드 또는 URL → 영상 entry 리스트."""
    if not yt_dlp:
        raise RuntimeError("yt-dlp 미설치")
    query = keyword if keyword.startswith("http") else f"ytsearch{count}:{keyword}"
    opts = {"quiet": True, "extract_flat": "in_playlist", "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(query, download=False)
    entries = info.get("entries") if "entries" in info else [info]
    return [e for e in entries if e]


# ── 2. 다운로드 ──────────────────────────────────────────────────────────────
def download_video(url, audio_only=False, progress_hook=None):
    """영상 또는 음성만 다운로드. ffmpeg 필요."""
    if not yt_dlp:
        raise RuntimeError("yt-dlp 미설치")
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)

    opts = {
        "outtmpl":   os.path.join(DOWNLOAD_DIR, "%(title)s.%(ext)s"),
        "quiet":     True,
        "noprogress": True,
        "noplaylist": True,
    }
    if progress_hook:
        opts["progress_hooks"] = [progress_hook]

    if audio_only:
        opts["format"] = "bestaudio/best"
        opts["writethumbnail"] = True
        opts["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"},
            {"key": "EmbedThumbnail"},
        ]
    else:
        opts["format"] = "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b[ext=mp4]/b"
        opts["merge_output_format"] = "mp4"

    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    return DOWNLOAD_DIR


# ── 3. 자막 수집 ─────────────────────────────────────────────────────────────
def fetch_subtitles(url):
    """영상 URL → 자막 텍스트(한글 또는 영어, 자동/수동 자막)."""
    if not yt_dlp:
        return ""
    os.makedirs(SUBS_DIR, exist_ok=True)

    # 기존 파일 정리
    for fn in os.listdir(SUBS_DIR):
        try: os.remove(os.path.join(SUBS_DIR, fn))
        except Exception: pass

    opts = {
        "quiet": True, "skip_download": True,
        "writesubtitles": True, "writeautomaticsub": True,
        "subtitleslangs": ["ko", "en"],
        "outtmpl": os.path.join(SUBS_DIR, "%(id)s.%(ext)s"),
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception:
        pass

    for fn in os.listdir(SUBS_DIR):
        if not fn.endswith((".vtt", ".srt")):
            continue
        fp = os.path.join(SUBS_DIR, fn)
        try:
            raw = open(fp, encoding="utf-8", errors="ignore").read()
            lines = []
            for ln in raw.splitlines():
                ln = ln.strip()
                if not ln: continue
                if "-->" in ln: continue
                if ln.isdigit(): continue
                if ln.startswith("WEBVTT"): continue
                if ln.startswith("Kind:") or ln.startswith("Language:"): continue
                lines.append(ln)
            os.remove(fp)
            text = " ".join(lines)
            # 중복 줄 제거 (자동 자막의 흔한 문제)
            words = text.split()
            dedup = []
            for w in words:
                if not dedup or dedup[-1] != w:
                    dedup.append(w)
            return " ".join(dedup)
        except Exception:
            continue
    return ""


# ── 4. 댓글 수집 ─────────────────────────────────────────────────────────────
def fetch_comments(url, count=COMMENT_COUNT):
    if not yt_dlp:
        return []
    opts = {
        "quiet": True, "skip_download": True, "getcomments": True,
        "extractor_args": {
            "youtube": {"comment_sort": ["top"], "max_comments": [str(count)]},
        },
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    return [
        c.get("text", "").strip()
        for c in (info.get("comments") or [])[:count]
        if c.get("text", "").strip()
    ]


# ── 5. Gemini AI ─────────────────────────────────────────────────────────────
def summarize_video(subtitle_text):
    """자막 텍스트 → 자연스러운 요약 (길이는 영상 내용에 맞춰)."""
    if not GEMINI_OK:
        raise RuntimeError("google-genai 미설치")
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY 미설정")
    prompt = (
        "다음은 유튜브 영상의 자막입니다. 핵심 내용을 한국어로 간결하게 "
        "요약해 주세요. 길이는 영상의 분량과 내용에 맞춰 자연스럽게, "
        "보통 4~7문장 정도가 적당합니다. 불필요한 도입부 없이 바로 "
        "내용부터 시작하세요.\n\n"
        + subtitle_text[:9000]
    )
    return _gemini_call(GEMINI_API_KEY, prompt).strip()


def summarize_comments(comments):
    """댓글 리스트 → 자연스러운 반응 요약."""
    if not GEMINI_OK:
        raise RuntimeError("google-genai 미설치")
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY 미설정")
    joined = "\n".join(f"- {c}" for c in comments)
    prompt = (
        "다음은 유튜브 영상의 인기 댓글입니다. 시청자들의 전반적인 반응과 "
        "주요 의견, 분위기를 한국어로 자연스럽게 정리해 주세요. "
        "보통 4~6문장이 적당하며, 의견이 갈리는 부분이 있다면 함께 짚어 "
        "주세요. 도입부 없이 바로 시작하세요.\n\n"
        + joined[:6000]
    )
    return _gemini_call(GEMINI_API_KEY, prompt).strip()


# ── 6. 썸네일 다운로드 ───────────────────────────────────────────────────────
def load_thumbnail(url, width, height):
    """URL → ImageTk.PhotoImage. PIL 또는 requests 미설치 시 None."""
    if not (PIL_OK and REQ_OK):
        return None
    try:
        data = requests.get(url, timeout=8).content
        img  = Image.open(io.BytesIO(data)).convert("RGB").resize(
            (width, height), Image.LANCZOS
        )
        return ImageTk.PhotoImage(img)
    except Exception:
        return None


# ── 7. PDF 내보내기 ──────────────────────────────────────────────────────────
def export_pdf(path, video_title, channel, summary, comments_summary):
    if not FPDF_OK:
        raise RuntimeError("fpdf2 미설치")

    pdf = FPDF()
    pdf.add_page()

    korean_font = False
    for fp in [
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
        "/Library/Fonts/NanumGothic.ttf",
        "NanumGothic.ttf",
        "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    ]:
        if os.path.exists(fp):
            try:
                pdf.add_font("KR", "", fp)
                pdf.set_font("KR", size=12)
                korean_font = True
                break
            except Exception:
                continue
    if not korean_font:
        pdf.set_font("Helvetica", size=12)

    pdf.set_font_size(18)
    pdf.multi_cell(0, 10, video_title)
    pdf.set_font_size(11)
    pdf.cell(0, 8, f"채널: {channel}", ln=True)
    pdf.cell(0, 8, f"생성: {datetime.now().strftime('%Y-%m-%d %H:%M')}", ln=True)
    pdf.ln(6)
    pdf.set_font_size(14); pdf.cell(0, 10, "■ AI 영상 요약", ln=True)
    pdf.set_font_size(11); pdf.multi_cell(0, 7, summary or "(없음)")
    pdf.ln(4)
    pdf.set_font_size(14); pdf.cell(0, 10, "■ 댓글 요약", ln=True)
    pdf.set_font_size(11); pdf.multi_cell(0, 7, comments_summary or "(없음)")
    pdf.output(path)
