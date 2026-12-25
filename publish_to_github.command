#!/bin/bash
set -e
cd "$(dirname "$0")"

PY="python3"
if [ -x ".venv/bin/python3" ]; then
  PY=".venv/bin/python3"
fi

EXTRA_FLAGS="--sync --snapshot"
if [[ "$*" != *"--no-xhs"* ]]; then
  EXTRA_FLAGS="$EXTRA_FLAGS --xhs"
fi

echo "正在同步 0713 × 十个勤天最新数据并导出静态页面..."
"$PY" export_static.py $EXTRA_FLAGS

git add docs/ data/artists.json data/local-snapshot.json
if git diff --cached --quiet; then
  echo "数据已是最新，无需推送。"
else
  git commit -m "chore: sync WithYUAN updates ($(date '+%Y-%m-%d %H:%M'))"
  git push
  echo "已推送到 GitHub Pages！"
fi
