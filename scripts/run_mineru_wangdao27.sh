#!/usr/bin/env bash
# 用 MinerU 把 王道数据结构27强化/ 下的扫描讲义转成 Markdown，再跑清洗。
#
# 踩过的坑，别改回去：
#   -b pipeline  MinerU 默认是 hybrid-engine(VLM, 2.2GB)，modelscope 下载器无断点续传，
#                断线从 0 重来（实测下到 1259MB 断掉回退 242MB，白跑 57 分钟）。
#                pipeline 后端模型小 20 倍、推理约 6.3s/页。
#   -m ocr       这几份 PDF 有文字层，但里面只有斜排水印。auto 模式可能判成 txt
#                直接把水印当正文吐出来。必须强制 OCR。
#   -f False     跳过 unimernet 公式模型（约 500MB+）。这份讲义全是 C 代码没有 LaTeX，
#                下它纯浪费。表格识别 -t 保留，双列对照表要用。
#   -l ch        只对 pipeline 后端生效（hybrid 后端会忽略）。
#
# 分段跑：每 50 页一段单独落盘，中途挂了重跑只补没完成的段。
set -uo pipefail

cd "$(dirname "$0")"

export MINERU_MODEL_SOURCE=modelscope

MINERU=.venv-mineru/bin/mineru
PY=.venv-ocr/bin/python
DIR="王道数据结构27强化"
WORK=".mineru_work"
DEV="${MINERU_DEVICE:-mps}"
# STEP=50 会被系统内存压力打死：实测 50 页跑到 OCR-rec 52% 时 worker 被 kill
# （空错误信息 + leaked semaphore），机器 24GB 但常驻应用占 19GB、swap 只剩 379MB。
# 15 页一段能塞进余量。
STEP="${STEP:-15}"

mkdir -p "$WORK"

# 用法: run <pdf 文件名> <总页数> <最终 md 名>
run() {
  local pdf="$1" pages="$2" final="$3"
  local stem="${pdf%.pdf}"
  echo ""
  echo "======== $pdf ($pages 页) ========"

  local start=0 seg=1 segdirs=() failed=0
  while [ "$start" -lt "$pages" ]; do
    local end=$(( start + STEP - 1 ))
    [ "$end" -ge "$pages" ] && end=$(( pages - 1 ))
    # 段目录按页码区间命名，不按序号 —— 这样改 STEP 不会让已完成的段全部失效
    local tag; tag=$(printf 'p%04d-%04d' $((start+1)) $((end+1)))
    local segdir="$WORK/${stem}.$tag"
    local segmd="$segdir/$stem/ocr/$stem.md"

    if [ -f "$segmd" ] && [ -s "$segmd" ]; then
      echo "[$tag] 复用已有结果"
    else
      printf "[%s] 跑 OCR ... " "$tag"
      rm -rf "$segdir"
      # 内存压力下 worker 可能被 kill，重试两次
      local ok=0 try
      for try in 1 2 3; do
        $MINERU -p "$DIR/$pdf" -o "$segdir" -b pipeline -m ocr -l ch -d "$DEV" \
                -f False -s "$start" -e "$end" > "$WORK/${stem}.$tag.log" 2>&1
        if [ -s "$segmd" ]; then ok=1; break; fi
        echo -n "第${try}次失败 "
        rm -rf "$segdir"; sleep 5
      done
      if [ "$ok" -ne 1 ]; then
        echo "放弃，看 $WORK/${stem}.$tag.log"
        failed=$(( failed + 1 ))
        start=$(( end + 1 )); seg=$(( seg + 1 ))
        continue
      fi
      echo "ok"
    fi
    segdirs+=("$segdir")
    start=$(( end + 1 )); seg=$(( seg + 1 ))
  done
  [ "$failed" -gt 0 ] && echo "  注意：$failed 段最终失败，这些页在产出里缺失。重跑脚本会只补它们。" >&2

  # bash 3.2 + set -u：空数组展开会报错，先挡住
  if [ "${#segdirs[@]}" -eq 0 ]; then
    echo "  一段都没成功，跳过合并。" >&2
    return 1
  fi

  # 图片汇总到一个 assets 目录
  local assets="$DIR/${final%.md}.assets"
  rm -rf "$assets"; mkdir -p "$assets"
  for d in "${segdirs[@]}"; do
    if [ -d "$d/$stem/ocr/images" ]; then
      cp -n "$d/$stem/ocr/images"/* "$assets"/ 2>/dev/null || true
    fi
  done

  # 从 content_list.json 重建，而不是拼接各段的 .md。
  # 原因：MinerU 的 .md 是扁平化产物，代码围栏边界靠版面模型猜，一个函数
  # 常被切成「半个围栏 + 散落正文行」，还会跨页乱并；JSON 里 code 是独立的
  # code_body 字段、标题有 text_level、页眉页脚是独立 type（水印大本营）。
  # 实测换成 JSON 重建 + 跨页接回后，可疑代码块从 54% 降到 33%。
  $PY build_md_from_json.py --work "$WORK" --stem "$stem" \
      --title "${final%.md}" -o "$DIR/$final"
  # 图片引用路径改成 <名字>.assets/
  /usr/bin/sed -i '' "s|](images/|](${final%.md}.assets/|g" "$DIR/$final"
  # 给体检不通过的代码块打「需核对原文」警告 —— 最危险的失效模式是
  # 看起来合理但语义错误（两栏排版把 j-- / i++ 换到对方行），必须显式标出来
  $PY annotate_suspect_code.py "$DIR/$final"

  rmdir "$assets" 2>/dev/null || true
  echo "-> $DIR/$final  ($(wc -l < "$DIR/$final") 行)"
}

# C语言基础知识补充.md 已人工逐页转写，质量更高，不要覆盖。
run "一休算法课程讲义（学员版）_扫描版.pdf"          193  "一休算法课程讲义.md"
run "算法题讲义（新版，近几次直播会用到）.pdf"        264  "算法题讲义.md"

# 重建会覆盖 Markdown，必须在最后重放已对照 PDF 确认的人工校对层。
# 校对内容按 (file, page, anchor) 存在 manual_code_fixes.json，可幂等重放。
$PY apply_manual_fixes.py --dir "$DIR"
$PY apply_code_classifications.py

echo ""
echo "完成："
ls -lh "$DIR"/*.md
