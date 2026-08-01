#!/usr/bin/env bash
# 4 连接并行 + 断点续传，把 MinerU 的 VLM 权重拉下来。
#
# 为什么不用 MinerU 自带的下载：modelscope 的下载器断线后从 0 重来
# （实测下到 1259MB 断掉、回退到 242MB，白跑 57 分钟）。
# 这里按每个分片已有字节数算 Range 续接，断了只补差额。
#
# 实测：单连接 487 KB/s，4 连接合计 ~848 KB/s，8 连接被服务端限并发反而掉到 217 KB/s。
set -uo pipefail

TOTAL=2312126640
CONNS=4
URL="https://www.modelscope.cn/api/v1/models/OpenDataLab/MinerU2.5-Pro-2605-1.2B/repo?Revision=master&FilePath=model.safetensors"
DEST="$HOME/.cache/modelscope/models/OpenDataLab--MinerU2.5-Pro-2605-1.2B/snapshots/master/model.safetensors"
PARTDIR="$HOME/.cache/mineru_model_parts"

mkdir -p "$PARTDIR" "$(dirname "$DEST")"

CHUNK=$(( (TOTAL + CONNS - 1) / CONNS ))

part_start() { echo $(( $1 * CHUNK )); }
part_end()   { local e=$(( ($1 + 1) * CHUNK - 1 )); [ "$e" -ge "$TOTAL" ] && e=$(( TOTAL - 1 )); echo "$e"; }
part_len()   { echo $(( $(part_end "$1") - $(part_start "$1") + 1 )); }
have()       { [ -f "$PARTDIR/p$1" ] && stat -f %z "$PARTDIR/p$1" || echo 0; }

fetch_part() {
  local i="$1" tries=0
  local want; want=$(part_len "$i")
  while :; do
    local got; got=$(have "$i")
    [ "$got" -ge "$want" ] && { echo "  p$i 完成 ($got/$want)"; return 0; }
    tries=$((tries + 1))
    if [ "$tries" -gt 60 ]; then echo "  p$i 重试超限，停在 $got/$want" >&2; return 1; fi
    local from=$(( $(part_start "$i") + got ))
    local to; to=$(part_end "$i")
    curl -sL --retry 3 --retry-delay 2 --connect-timeout 20 --max-time 600 \
         --speed-limit 10240 --speed-time 30 \
         -r "$from-$to" "$URL" >> "$PARTDIR/p$i" 2>/dev/null
    sleep 1
  done
}

echo "目标 $((TOTAL/1024/1024)) MB，分 $CONNS 片并行"
for i in $(seq 0 $((CONNS - 1))); do fetch_part "$i" & done
wait

# 校验每片
ok=1
for i in $(seq 0 $((CONNS - 1))); do
  g=$(have "$i"); w=$(part_len "$i")
  if [ "$g" -ne "$w" ]; then echo "p$i 不完整: $g/$w" >&2; ok=0; fi
done
[ "$ok" -eq 1 ] || { echo "有分片没下完，重跑本脚本即可续传。" >&2; exit 1; }

cat "$PARTDIR"/p0 "$PARTDIR"/p1 "$PARTDIR"/p2 "$PARTDIR"/p3 > "$DEST"
SIZE=$(stat -f %z "$DEST")
if [ "$SIZE" -ne "$TOTAL" ]; then
  echo "合并后大小不对: $SIZE != $TOTAL" >&2; exit 1
fi
rm -f "$(dirname "$DEST")/model.safetensors.incomplete"
rm -rf "$PARTDIR"
echo "OK: $DEST ($((SIZE/1024/1024)) MB)"
