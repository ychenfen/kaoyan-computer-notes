#!/usr/bin/env python3
"""对最终 Markdown 里的 ```c 围栏做 C 语法体检，按页码报出可疑块。

跟 audit_code_blocks.py 的区别：那个审的是 MinerU 的原始分块（一个函数被拆成
多块，碎片本身花括号必然不平衡，误报率极高）。这个审的是合并后的成品。

用法：audit_md_code.py final.md [--json out.json]
"""
import argparse
import json
import re
from pathlib import Path

CTRL = re.compile(r"^\s*(if|for|while|switch|else\s+if)\s*\(")
FUNC_SIG = re.compile(
    r"^(?:int|void|char|float|double|long|short|unsigned|struct\s+\w+|\w+)\s*\*?\s*\w+\s*\([^;]*\)\s*$"
)
# 原文本来就有的中文伪代码，不算错
PSEUDO_OK = re.compile(r"^(输出|打印|返回|交换|其余|以下|同上|省略|略)")


def blocks_of(md: str):
    """返回 [(起始行号, 页码, [代码行])]"""
    out, page = [], 0
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        m = re.match(r"<!--\s*page\s+(\d+)\s*-->", lines[i].strip())
        if m:
            page = int(m.group(1)); i += 1; continue
        if lines[i].strip().startswith("```"):
            start, body = i + 1, []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                body.append(lines[i]); i += 1
            i += 1
            out.append((start + 1, page, body))
            continue
        i += 1
    return out


def check(body):
    probs = []
    lines = [l for l in body if l.strip()]
    if not lines:
        return ["空块"]
    text = "\n".join(lines)

    for name, o, c in (("花括号", "{", "}"), ("圆括号", "(", ")"), ("方括号", "[", "]")):
        d = text.count(o) - text.count(c)
        if d != 0:
            probs.append(f"{name}不平衡({d:+d})")

    for idx, l in enumerate(lines):
        s = l.strip()
        # 一行里既有完整语句又有控制头 —— 两栏被交错读进一行的典型症状
        if ";" in s and CTRL.search(s) and not CTRL.match(s):
            probs.append("疑似两栏交错"); break

    for idx, l in enumerate(lines):
        s = l.strip()
        if FUNC_SIG.match(s) and not s.startswith(("if", "for", "while", "else", "switch", "return")):
            nxt = lines[idx + 1].strip() if idx + 1 < len(lines) else ""
            if nxt and not nxt.startswith("{"):
                probs.append("函数签名后漏 {"); break

    for l in lines:
        s = l.strip()
        if re.search(r"[一-鿿]", s) and "//" not in s and not s.startswith(("/*", "*", "#")):
            if PSEUDO_OK.match(s):
                continue
            if re.search(r"[;={}()]", s):
                probs.append("中文与代码混行且无注释符"); break

    return probs


def main():
    p = argparse.ArgumentParser()
    p.add_argument("md", type=Path)
    p.add_argument("--json", type=Path)
    a = p.parse_args()

    bl = blocks_of(a.md.read_text(encoding="utf-8"))
    flagged = []
    for line_no, page, body in bl:
        probs = check(body)
        if probs:
            flagged.append({"line": line_no, "page": page, "problems": probs,
                            "body": "\n".join(body)})

    print(f"{a.md.name}")
    print(f"  代码围栏: {len(bl)}")
    print(f"  体检不过: {len(flagged)} ({len(flagged)*100//max(1,len(bl))}%)")
    tally = {}
    for f in flagged:
        for pr in f["problems"]:
            tally[re.sub(r'\([^)]*\)', '', pr)] = tally.get(re.sub(r'\([^)]*\)', '', pr), 0) + 1
    for k, v in sorted(tally.items(), key=lambda x: -x[1]):
        print(f"    {v:4d}  {k}")
    if a.json:
        a.json.write_text(json.dumps(flagged, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  明细 -> {a.json}")


if __name__ == "__main__":
    main()
