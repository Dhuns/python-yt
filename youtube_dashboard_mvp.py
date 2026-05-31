# -*- coding: utf-8 -*-
"""
YouTube Insight Dashboard — 진입점.

이 파일을 실행하면 앱이 시작됩니다.
    $ python youtube_dashboard_mvp.py

코드 구조 (한 눈에)
    config.py     색상 팔레트 / 폰트 / 경로 / 런타임 기본값
    services.py   yt-dlp · Gemini · PDF · 썸네일 (백엔드 함수)
    widgets.py    재사용 가능한 커스텀 UI 컴포넌트
    app.py        메인 App 클래스 (레이아웃 + 이벤트 핸들러)
    youtube_dashboard_mvp.py    이 파일 — App().mainloop()
"""

from app import App


if __name__ == "__main__":
    App().mainloop()
