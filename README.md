# YouTube Insight Dashboard

유튜브 영상을 **검색 → 자막·댓글 AI 요약 → MP4/MP3 다운로드 → PDF 저장**까지
한 앱에서 처리하는 CustomTkinter 데스크톱 대시보드.

> A조 파이썬 팀 프로젝트 (전동훈 · 박재성 · 이서진 · 정우진)
> 2026년 1학기

---

## 빠른 시작

```bash
# 1. 의존성 설치
pip install -r requirements.txt

# 2. ffmpeg 설치 (다운로드/MP3 변환에 필요)
brew install ffmpeg              # macOS
# Windows / Linux 는 https://ffmpeg.org 참고

# 3. Gemini API 키 등록 — 프로젝트 루트에 .env 생성
echo 'GEMINI_API_KEY=발급받은_키' > .env

# 4. 실행
python youtube_dashboard_mvp.py
```

Gemini API 키는 [Google AI Studio](https://aistudio.google.com)에서 무료 발급.

---

## 코드 구조

```
youtube-dashboard/
├── youtube_dashboard_mvp.py   ← 진입점 (실행 파일)
├── config.py                  ← 색상/폰트/경로/기본값 상수
├── services.py                ← yt-dlp · Gemini · PDF · 썸네일 (백엔드)
├── widgets.py                 ← 재사용 가능한 UI 컴포넌트
├── app.py                     ← 메인 App 클래스 (레이아웃 + 이벤트)
│
├── requirements.txt           ← 파이썬 의존성
├── run.sh                     ← .env 자동 로드 + 실행 스크립트
├── .env                       ← API 키 (gitignore 됨)
│
├── DEMO.md                    ← 시연 가이드 (발표용)
├── README.md                  ← 이 파일
├── PROGRESS.md                ← 단계별 진행 노트
├── CLAUDE.md                  ← Claude Code 작업 지침
│
├── downloads/                 ← 받은 영상/음성 저장 위치
└── docs/                      ← 보고서·스크린샷 모음
```

---

## 화면

```
┌────┬─ 헤더: 검색창 + 페이지 라벨 ──────────────────┐
│ ▶  │                                              │
│ ⌂  ├─ 좌측 패널 ────┬─ 메인 영역 ──────────────────┤
│ ⌕  │ TRENDING / SEARCH│ Home  : Featured Hero + 가로 row │
│ ↓  │ 인기 영상 카드   │ Detail: 영상 메타 + 탭(요약/댓글/정보)│
│ ⚙  │ #1 ─────       │ Search: 카테고리 칩 그리드         │
│    │ #2 ─────       │ Down  : 다운로드 파일 목록         │
│    │ #3 ─────       │ Set   : 옵션 + API 상태           │
│    │  ⋮             │                                  │
│    ├──────────────┴──────────────────────────────┤
│    │ 푸터: 상태 메시지 + 진행률 (얇음)                  │
└────┴─────────────────────────────────────────────┘
```

좌측 narrow nav에 로고 + 4개 아이콘 (홈/검색/다운로드/설정).
각 아이콘은 실제 페이지를 가짐.

---

## 핵심 기능

| | 기능 | 사용 라이브러리 |
|--|------|-----------|
| 1 | 키워드 / URL 검색 + 인기 영상 자동 로드 | `yt-dlp` |
| 2 | 자막 + 인기 댓글 자동 수집 | `yt-dlp` |
| 3 | **영상 클릭 시 AI 요약 자동 시작** (Gemini 5단계 폴백) | `google-genai` |
| 4 | MP4 / MP3 다운로드 (앨범아트 임베드) | `yt-dlp` + `ffmpeg` |
| + | 결과를 PDF 노트로 내보내기 | `fpdf2` |

---

## 개발 방식

- **2주차 구상서 → 14주차 발표 계획서 → 구현**의 흐름. `docs/`에 보고서 PDF·DOCX 보존.
- 모든 네트워크 호출은 **워커 스레드**에서 실행, GUI 갱신은 `self.after(0, ...)`로 메인 스레드 위임.
- API 키는 `.env`로 분리. 절대 코드에 하드코딩 X.
- Gemini는 5개 모델 폴백 (`2.5-flash → 2.0-flash → 2.0-flash-lite → 1.5-flash → 1.5-flash-8b`) — 무료 quota 초과 자동 우회.

---

## 시연 안내

발표 당일에는 **`DEMO.md`** 를 참고하세요.
화면 단계별 시연 시나리오, 멘트 예시, 자주 묻는 질문이 정리되어 있습니다.

---

## 주의

저작권/이용약관이 허용하는 콘텐츠(본인 영상·CC 라이선스 등)에만 사용하세요.
Gemini API는 무료 한도가 있으므로 발표 직전 과도한 테스트 호출은 피해주세요.
