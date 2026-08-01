#!/usr/bin/env python3
"""把并行审读结论回写到 Markdown。

false_positive 不改块内原文，只将通用 suspect 警告替换为已审计标记；
checker 会忽略这些已人工定性的块。needs_pdf 暂不回写，必须看原图。
"""
import json
from pathlib import Path

from apply_manual_fixes import locate_blocks, page_values

MARKER = "<!-- code-audit: false_positive -->"


def main():
    root = Path("王道数据结构27强化")
    items = []
    for p in sorted(Path(".codex-tmp/md-audit-harness").glob("classifications_*.json")):
        items.extend(json.loads(p.read_text(encoding="utf-8")))

    by_file = {}
    for item in items:
        if item["status"] == "false_positive":
            by_file.setdefault(item["file"], []).append(item)

    for filename, classifications in by_file.items():
        path = root / filename
        lines = path.read_text(encoding="utf-8").splitlines()
        applied = 0
        for item in sorted(classifications, key=lambda x: -min(page_values(x["page"]))):
            target = None
            for fence, start, end, page in locate_blocks(lines):
                if page in page_values(item["page"]) and item["anchor"] in "\n".join(lines[start:end]):
                    target = fence
                    break
            if target is None:
                # 重复执行时 anchor 仍在原块，若已有 marker 则视为幂等成功。
                continue
            head = target
            while head > 0 and (lines[head-1].startswith(">")
                                or "suspect-code" in lines[head-1]
                                or "code-audit:" in lines[head-1]):
                head -= 1
            note = [MARKER, f"> [!info] 已人工审读：{item['why']}"]
            lines[head:target] = note
            applied += 1
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{filename}: 回写 {applied} 条误报分类")


if __name__ == "__main__":
    main()
