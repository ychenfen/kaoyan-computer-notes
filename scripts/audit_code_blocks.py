#!/usr/bin/env python3
"""从 MinerU 的 content_list.json 里收集所有代码块，做 C 语法体检，标出可疑的。

每个块带绝对页码和 bbox，可以据此把原图对应区域裁出来人工核对。
用法：audit_code_blocks.py <讲义 stem> [--json out.json]
"""
import argparse
import json
import re
from pathlib import Path

WORK = Path(".mineru_work")


def collect(stem: str):
    """扫所有分段目录，返回 [(绝对页码, bbox, code_body)]。"""
    blocks = []
    for segdir in sorted(WORK.glob(f"{stem}.p*")):
        m = re.search(r"\.p(\d{4})-(\d{4})$", segdir.name)
        if not m:
            continue
        offset = int(m.group(1)) - 1          # 段起始页(0基)
        cl = next(segdir.rglob("*_content_list.json"), None)
        if not cl:
            continue
        for item in json.loads(cl.read_text(encoding="utf-8")):
            if item.get("type") != "code":
                continue
            body = item.get("code_body") or ""
            if not body.strip():
                continue
            page = offset + int(item.get("page_idx", 0)) + 1
            bbox = json.loads(item["bbox"]) if isinstance(item.get("bbox"), str) else item.get("bbox")
            blocks.append({"page": page, "bbox": bbox, "body": body})
    return blocks


# --- C 语法体检 -----------------------------------------------------------

CTRL = re.compile(r"^\s*(if|for|while|else\s+if|switch)\s*\(")


def check(body: str):
    """返回问题标签列表。空列表 = 看起来没毛病。"""
    problems = []
    lines = [l for l in body.splitlines() if l.strip()]
    text = "\n".join(lines)

    # 去掉围栏行再看
    code_lines = [l for l in lines if not l.strip().startswith("```")]
    if not code_lines:
        return ["空块"]

    # 1. 花括号不平衡
    depth = text.count("{") - text.count("}")
    if depth != 0:
        problems.append(f"花括号不平衡({depth:+d})")

    # 2. 圆括号不平衡
    if text.count("(") != text.count(")"):
        problems.append(f"圆括号不平衡({text.count('(') - text.count(')'):+d})")

    # 3. 方括号不平衡（下标丢失的典型症状）
    if text.count("[") != text.count("]"):
        problems.append(f"方括号不平衡({text.count('[') - text.count(']'):+d})")

    # 4. 一行里出现两个语句 + 控制关键字（两栏交错的典型症状）
    for l in code_lines:
        s = l.strip()
        if s.count(";") >= 1 and CTRL.search(s) and not s.startswith(("if", "for", "while", "else", "switch")):
            problems.append("疑似两栏交错")
            break

    # 5. 控制语句后既没有 { 也没有语句体（漏了左花括号）
    for i, l in enumerate(code_lines):
        s = l.strip()
        if CTRL.match(s) and s.endswith(")"):
            nxt = code_lines[i + 1].strip() if i + 1 < len(code_lines) else ""
            if nxt and not nxt.startswith("{") and ";" not in nxt and not nxt.startswith("//"):
                problems.append("控制语句后疑似漏 {")
                break

    # 6. 函数签名后直接跟声明、中间没有 {
    for i, l in enumerate(code_lines):
        s = l.strip()
        if re.match(r"^(int|void|char|float|double|long|struct\s+\w+\s*\*?)\s+\w+\s*\(.*\)\s*$", s):
            nxt = code_lines[i + 1].strip() if i + 1 < len(code_lines) else ""
            if nxt and not nxt.startswith("{"):
                problems.append("函数签名后漏 {")
                break

    # 7. 错误的语言标签（MinerU 有时标成 javascript/python）
    if re.search(r"```(javascript|python|java|json)", text):
        problems.append("语言标签错")

    # 8. 中文夹在代码里且没有注释符
    for l in code_lines:
        s = l.strip()
        if re.search(r"[一-鿿]", s) and "//" not in s and not s.startswith(("/*", "*")):
            # 「输出res数组」这种原文就是中文伪代码，不算错；但带分号/等号的算
            if re.search(r"[;={}]", s):
                problems.append("中文与代码混行且无注释符")
                break

    return problems


def main():
    p = argparse.ArgumentParser()
    p.add_argument("stem")
    p.add_argument("--json", type=Path)
    a = p.parse_args()

    blocks = collect(a.stem)
    flagged = []
    for b in blocks:
        probs = check(b["body"])
        if probs:
            b["problems"] = probs
            flagged.append(b)

    print(f"代码块总数: {len(blocks)}")
    print(f"体检不过: {len(flagged)}  ({len(flagged) * 100 // max(1, len(blocks))}%)")
    print()
    tally = {}
    for b in flagged:
        for pr in b["problems"]:
            key = re.sub(r"\([^)]*\)", "", pr)
            tally[key] = tally.get(key, 0) + 1
    for k, v in sorted(tally.items(), key=lambda x: -x[1]):
        print(f"  {v:4d}  {k}")

    if a.json:
        a.json.write_text(json.dumps(flagged, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n明细 -> {a.json}")


if __name__ == "__main__":
    main()
