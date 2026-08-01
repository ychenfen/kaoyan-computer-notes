#!/usr/bin/env bash
# 把 王道数据结构27强化/ 下三份扫描讲义 OCR 成 Markdown。
# 可反复跑：已完成的块会复用缓存，只补没跑完的。
set -euo pipefail

cd "$(dirname "$0")"

# shellcheck disable=SC1090
source ~/.config/mistral/secret.env

if [ "${MISTRAL_API_KEY:-}" = "REDACTED_REPLACE_LOCALLY" ] || [ -z "${MISTRAL_API_KEY:-}" ]; then
  echo "MISTRAL_API_KEY 还是占位符。先编辑 ~/.config/mistral/secret.env 填真实 key。" >&2
  exit 1
fi

PY=.venv-ocr/bin/python
DIR="王道数据结构27强化"

run() {
  local pdf="$1" out="$2"
  echo ""
  echo "======== $pdf ========"
  $PY mistral_ocr_v2.py "$DIR/$pdf" --out "$DIR/$out" --chunk-pages 25
}

# C语言基础知识补充.md 已人工逐页转写完成（质量更高），不要覆盖。
# 若想要 Mistral 版做对照，输出到别的文件名：
#   $PY mistral_ocr_v2.py "$DIR/C语言基础知识补充_扫描版.pdf" --out "$DIR/C语言基础知识补充.mistral.md"

run "一休算法课程讲义（学员版）_扫描版.pdf"          "一休算法课程讲义.md"
run "算法题讲义（新版，近几次直播会用到）.pdf"        "算法题讲义.md"

echo ""
echo "全部完成："
ls -lh "$DIR"/*.md
