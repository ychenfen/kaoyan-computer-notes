#!/usr/bin/env python3
"""把人工校核过的代码块覆盖回 Markdown。

为什么要这个文件：
对照原 PDF 逐页校代码很贵，但重建一次 md 就全没了。所以校核结果存在
manual_code_fixes.json 里，每次重建后重跑本脚本覆盖回去 —— 幂等，可反复跑。

每条 fix 用 (file, page, anchor) 定位代码块：anchor 是块内一段唯一子串。
覆盖后在块上方留一条「已人工校对」的说明，替掉自动生成的警告标记。

用法：apply_manual_fixes.py [--fixes FILE ...] [--dir 王道数据结构27强化]

不显式传 --fixes 时，会同时读取主人工层 manual_code_fixes.json
和长时审读检查点中的 fixes_*.json。
"""
import argparse
import json
import re
from pathlib import Path

FENCE_RE = re.compile(r"^```")
PAGE_RE = re.compile(r"<!--\s*page\s*(\d+)\s*-->")
VERIFIED = "<!-- verified-by-hand -->"


def page_values(spec) -> set[int]:
    """接受 45、"45" 或跨页 "45-46"。"""
    s = str(spec)
    if "-" not in s:
        return {int(s)}
    start, end = (int(x) for x in s.split("-", 1))
    return set(range(start, end + 1))


def first_page(spec) -> int:
    return min(page_values(spec))


def locate_blocks(lines):
    """返回 [(fence_start_idx, body_start, body_end, page)]，索引为 0 基。"""
    out, i, n, page = [], 0, len(lines), None
    while i < n:
        m = PAGE_RE.search(lines[i])
        if m:
            page = int(m.group(1))
        if FENCE_RE.match(lines[i]):
            fence = i
            i += 1
            start = i
            while i < n and not FENCE_RE.match(lines[i]):
                i += 1
            out.append((fence, start, i, page))
            i += 1
            continue
        i += 1
    return out


def apply_to_file(path: Path, fixes: list[dict]) -> int:
    lines = path.read_text(encoding="utf-8").splitlines()
    applied = 0

    # 从后往前改，避免行号位移
    for fix in sorted(fixes, key=lambda f: -first_page(f["page"])):
        blocks = locate_blocks(lines)
        target = None
        wanted_pages = page_values(fix["page"])
        for fence, start, end, page in blocks:
            if page not in wanted_pages:
                continue
            if fix["anchor"] in "\n".join(lines[start:end]):
                target = (fence, start, end)
                break
        if target is None:
            print(f"  [跳过] p{fix['page']} 找不到含 {fix['anchor']!r} 的代码块")
            continue

        fence, start, end = target
        # 往上吃掉自动生成的警告块（suspect-code 标记 + 紧随的 > 引用行）
        head = fence
        while head - 1 >= 0 and (lines[head - 1].startswith(">")
                                 or "suspect-code" in lines[head - 1]
                                 or VERIFIED in lines[head - 1]):
            head -= 1

        note = [
            VERIFIED,
            f"> [!success] 已结合原文第 {fix['page']} 页及 Markdown 上下文人工校对",
            f"> {fix['why']}",
        ]
        new = note + ["```c"] + fix["code"].splitlines() + ["```"]
        lines[head:end + 1] = new
        applied += 1

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return applied


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixes", type=Path, action="append", default=None)
    ap.add_argument("--dir", type=Path, default=Path("王道数据结构27强化"))
    a = ap.parse_args()

    fix_paths = a.fixes or (
        [Path("manual_code_fixes.json")]
        + sorted(Path(".codex-tmp/md-audit-harness").glob("fixes_*.json"))
    )
    all_fixes = []
    for fix_path in fix_paths:
        loaded = json.loads(fix_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, list):
            raise ValueError(f"{fix_path}: 顶层必须是 JSON 数组")
        all_fixes.extend(loaded)
        print(f"载入 {fix_path}: {len(loaded)} 条")
    # 并行审读可能重新校对同一块；后加载的批次覆盖旧结论。
    deduped = {}
    for f in all_fixes:
        deduped[(f["file"], str(f["page"]), f["anchor"])] = f

    by_file: dict[str, list] = {}
    for f in deduped.values():
        by_file.setdefault(f["file"], []).append(f)

    for fname, fixes in by_file.items():
        p = a.dir / fname
        if not p.exists():
            print(f"{fname}: 文件不存在，跳过")
            continue
        n = apply_to_file(p, fixes)
        print(f"{fname}: 应用 {n}/{len(fixes)} 条人工校核")


if __name__ == "__main__":
    main()
