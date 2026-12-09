#!/usr/bin/env bash
set -euo pipefail

SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
echo "========================================"
echo " 公众号写作发布（人味版）安装"
echo "========================================"

PY=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then PY="$candidate"; break; fi
done
if [ -z "$PY" ]; then
  echo "没有找到 Python。请先安装 Python 3.10+：https://www.python.org/downloads/"
  exit 1
fi
VERSION="$("$PY" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
"$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)' || {
  echo "需要 Python 3.10 或更高版本，当前是 $VERSION。"
  exit 1
}
echo "Python $VERSION"

echo "安装 Python 依赖..."
"$PY" -m pip install --user --quiet requests pyyaml

TARGETS=("$HOME/.qoder/skills/wechat-human-writer")
for sub in ".claude/skills" ".codex/skills"; do
  if [ -d "$HOME/$sub" ]; then TARGETS+=("$HOME/$sub/wechat-human-writer"); fi
done
if [ -n "${SKILLS_ROOT:-}" ]; then
  TARGETS=("$SKILLS_ROOT/wechat-human-writer")
fi

for target in "${TARGETS[@]}"; do
  if [ "$(cd "$(dirname "$target")" 2>/dev/null && pwd)" = "$SOURCE" ]; then continue; fi
  mkdir -p "$target"
  echo "复制到 $target"
  cp -R "$SOURCE"/. "$target"/
  rm -rf "$target/dist"
  find "$target" -type d -name "__pycache__" -prune -exec rm -rf {} + 2>/dev/null || true
done

PRIMARY="${TARGETS[0]}"
WP_YAML="$PRIMARY/vendor/wechat-publisher/wechat-publisher.yaml"
AGNES_CFG="$PRIMARY/vendor/agnes/config.json"

if [ ! -f "$WP_YAML" ]; then
  echo
  echo "公众号配置（直接回车可跳过，之后再改 $WP_YAML）"
  read -r -p "AppID: " APP_ID
  read -r -s -p "AppSecret（输入时不显示）: " APP_SECRET; echo
  read -r -p "作者名（可回车跳过）: " AUTHOR
  AUTHOR="${AUTHOR:-我的公众号}"
  mkdir -p "$(dirname "$WP_YAML")"
  cat > "$WP_YAML" <<EOF
default: main

accounts:
  main:
    name: "我的公众号"
    app_id: "$APP_ID"
    app_secret: "$APP_SECRET"
    author: "$AUTHOR"
    theme: "refined-blue"
    image_style: "hand-drawn-blue"

image_generation:
  generator: "agnes-image"
EOF
  echo "已写入公众号配置"
else
  echo "已存在公众号配置，跳过"
fi

if [ ! -f "$AGNES_CFG" ]; then
  echo
  echo "Agnes 配置（直接回车可跳过）"
  read -r -s -p "Agnes API Key（sk-开头，输入时不显示）: " AGNES_KEY; echo
  mkdir -p "$(dirname "$AGNES_CFG")"
  cat > "$AGNES_CFG" <<EOF
{
  "api_key": "$AGNES_KEY",
  "base_url": "https://apihub.agnes-ai.com/v1",
  "image_model": "agnes-image-2.5-flash",
  "video_model": "agnes-video-2.5-flash",
  "timeout": 360
}
EOF
  echo "已写入 Agnes 配置"
else
  echo "已存在 Agnes 配置，跳过"
fi

for target in "${TARGETS[@]:1}"; do
  [ -f "$target/vendor/wechat-publisher/wechat-publisher.yaml" ] || cp "$WP_YAML" "$target/vendor/wechat-publisher/wechat-publisher.yaml"
  [ -f "$target/vendor/agnes/config.json" ] || cp "$AGNES_CFG" "$target/vendor/agnes/config.json"
done

echo
echo "运行自检..."
set +e
"$PY" "$PRIMARY/scripts/run.py" selfcheck
CODE=$?
set -e

echo
if [ "$CODE" -eq 0 ]; then
  echo "安装完成。新开一个 AI 助手会话，说：用公众号写作发布，写一篇……"
else
  echo "文件已装好，但自检没通过。看上面的提示补 AppSecret、IP 白名单或 Agnes Key。"
fi
exit "$CODE"