#!/usr/bin/env python3
"""给体检不通过的代码块加上「需核对原文」警告标记。

为什么必须做这一步：
OCR 出来的代码最危险的失效模式不是乱码，而是**看起来合理但语义错误**。
实测到的例子：p88 的快速排序，两栏排版让 OCR 把 `j--` 和 `i++` 换到了对方
行上，结果是一段能读通、但排出来结果错的快排。这种直接背下来就废了。

所以对每个可疑块，在上方插一条带原文页码的警告。用户看到标记就知道
「这块要翻 PDF 核一眼」，而不是默认可信。

用法：annotate_suspect_code.py file.md [--dry-run]
"""
import argparse
import re
from pathlib import Path

import check_code_blocks as K

REASON_ZH = {
    "brace": "花括号不平衡",
    "paren": "小括号不平衡",
    "merged": "疑似两条语句被读进同一行",
    "zh_nocmt": "中文出现在代码行但缺注释符",
    "empty": "围栏内无内容",
    "stray_zh": "整行中文夹在代码中间",
    "lone_char": "疑似花括号被 OCR 读成单个字符",
}

MARKER = "<!-- suspect-code -->"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    text = a.src.read_text(encoding="utf-8")
    if MARKER in text:
        print(f"{a.src.name}: 已经标注过，先去掉旧标记再跑")
        return

    lines = text.splitlines()
    blocks = K.scan(a.src)

    # 从后往前插，避免行号位移
    inserts = []
    for b in blocks:
        issues = b["issues"]
        if not issues:
            continue
        kinds = []
        for kind in ("brace", "paren", "merged", "zh_nocmt", "lone_char", "stray_zh", "empty"):
            if any(i.startswith(kind) for i in issues):
                kinds.append(REASON_ZH.get(kind, kind))
        page = b.get("page")
        loc = f"原文第 {page} 页" if page else "原文页码未知"
        note = (
            f"{MARKER}\n"
            f"> [!warning] 这段代码需要核对{('（' + loc + '）') if page else ''}\n"
            f"> OCR 体检未通过：{('；'.join(kinds))}。"
            f"扫描件的两栏排版（代码 + 右侧注释）有时会被交错读取，"
            f"产生看起来合理但语义错误的代码。背之前请对照原文。"
        )
        # b["line"] 是 body 首行的 1 基行号，围栏本身在其上一行
        inserts.append((b["line"] - 1, note))

    for idx, note in sorted(inserts, reverse=True):
        lines.insert(idx, note)

    out = "\n".join(lines) + "\n"
    print(f"{a.src.name}: {len(blocks)} 块，标注 {len(inserts)} 块")
    if not a.dry_run:
        a.src.write_text(out, encoding="utf-8")


if __name__ == "__main__":
    main()
