#!/usr/bin/env bash
# 从 .mineru_work 的分段结果重建最终 Markdown 并部署到讲义目录。
# 不重跑 OCR —— 改清洗/修复规则后直接跑这个即可。
set -uo pipefail
cd "$(dirname "$0")"

PY=.venv-ocr/bin/python
DIR="王道数据结构27强化"

deploy() {
  local stem="$1" final="$2" title="$3"
  local assets="$DIR/${final%.md}.assets"

  echo "==== $title ===="
  $PY build_md_from_content.py "$stem" --out "$DIR/$final" --title "$title" || return 1

  # 汇总各段的图片
  rm -rf "$assets"; mkdir -p "$assets"
  for d in .mineru_work/"$stem".p*; do
    [ -d "$d" ] || continue
    for img in "$d"/*/ocr/images; do
      [ -d "$img" ] && cp -n "$img"/* "$assets"/ 2>/dev/null
    done
  done
  # content_list 里的图片路径是 images/xxx，改成 <名字>.assets/xxx
  /usr/bin/sed -i '' "s|](images/|](${final%.md}.assets/|g" "$DIR/$final"

  local n; n=$(ls "$assets" 2>/dev/null | wc -l | tr -d ' ')
  rmdir "$assets" 2>/dev/null
  echo "  -> $DIR/$final  ($(wc -l < "$DIR/$final" | tr -d ' ') 行, 图 $n 张)"
  $PY audit_md_code.py "$DIR/$final"
}

# C语言基础知识补充.md 是人工逐页转写的，不由本脚本生成，别覆盖。
deploy "一休算法课程讲义（学员版）_扫描版"          "一休算法课程讲义.md"  "一休算法课程讲义"
deploy "算法题讲义（新版，近几次直播会用到）"        "算法题讲义.md"        "算法题讲义"

echo ""
ls -lh "$DIR"/*.md
