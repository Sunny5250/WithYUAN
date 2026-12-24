#!/bin/bash
set -e
cd "$(dirname "$0")"

PY="python3"
if [ -x ".venv/bin/python3" ]; then
  PY=".venv/bin/python3"
fi

echo "正在同步最新数据并导出静态页面..."
"$PY" export_static.py --sync

git add docs/
if git diff --cached --quiet; then
  echo "数据已是最新，无需推送。"
else
  git commit -m "chore: sync WithYUAN updates ($(date '+%Y-%m-%d %H:%M'))"
  git push
  echo "已推送到 GitHub Pages！"
fi
