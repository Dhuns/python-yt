#!/bin/bash
# YouTube Insight Dashboard 실행 스크립트
# tkinter가 있는 시스템 python3로 실행합니다.

cd "$(dirname "$0")"

# GEMINI_API_KEY가 있으면 자동 적용 (.env 파일 우선)
if [ -f .env ]; then
  export $(grep -v '^#' .env | xargs)
fi

/opt/homebrew/bin/python3 youtube_dashboard_mvp.py
