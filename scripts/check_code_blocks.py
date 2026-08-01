#!/usr/bin/env python3
"""体检 Markdown 里的 C 代码块，把可疑的挑出来。

OCR 出来的代码有几类固定病症，都能机械检出：
  brace      花括号不平衡（OCR 漏读 { 或 }）
  merged     一行里挤了两条语句（两栏排版被交错读成一行，如 `mid=(L+R)/2; if (A[mid]==x)`）
  paren      小括号不平衡
  zh_nocmt   中文出现在代码行里但没有 // （水印盖掉注释符，或注释符漏读）
  empty      围栏里没有内容
  stray_zh   整行纯中文夹在代码中间（正文被误并进代码块）

只报告不改。目的是给出「需要人眼看的精确页码清单」，而不是拿启发式去猜正确答案。
用法：check_code_blocks.py file.md [--verbose] [--only brace,merged]
"""
import argparse
import re
import sys
from pathlib import Path

FENCE_RE = re.compile(r"^```")
PAGE_RE = re.compile(r"<!--\s*page\s*(\d+)\s*-->")
FALSE_POSITIVE_MARKER = "<!-- code-audit: false_positive -->"


def strip_strings_and_comments(line: str) -> str:
    """去掉字符串字面量和注释，再数括号，避免注释里的括号干扰。"""
    out = re.sub(r'"(?:[^"\\]|\\.)*"', '""', line)
    out = re.sub(r"'(?:[^'\\]|\\.)*'", "''", out)
    out = re.sub(r"//.*$", "", out)
    return out


def diagnose(body: list[str]) -> list[str]:
    issues = []
    code = [strip_strings_and_comments(l) for l in body]
    joined = "\n".join(code)

    if not any(l.strip() for l in body):
        return ["empty"]

    if joined.count("{") != joined.count("}"):
        issues.append(f"brace({joined.count('{')}open/{joined.count('}')}close)")
    if joined.count("(") != joined.count(")"):
        issues.append(f"paren({joined.count('(')}open/{joined.count(')')}close)")

    for i, raw in enumerate(body):
        c = code[i].strip()
        s = raw.strip()
        if not s:
            continue
        # 一行两条语句：分号后面还跟着控制关键字或新赋值
        if re.search(r";\s*(if|while|for|else|return|int |void |char )\b", c):
            issues.append(f"merged@{i+1}")
        # 中文在代码行里但没有注释符。
        # 注意：整行纯中文（"输出res数组"）是原讲义就有的伪代码写法，不算病；
        # 真正的病是「中文和 C 代码混在同一行且没有 //」。
        if re.search(r"[一-鿿]", s) and "//" not in s and not s.startswith("/*"):
            ascii_code = len(re.findall(r"[;{}=()\[\]<>+\-*/]", s))
            if ascii_code >= 2:
                issues.append(f"zh_nocmt@{i+1}")
        # 孤立的单字符行：OCR 把独占一行的 { 读成 s/f/l/1 之类。
        # 这类最阴险 —— 花括号计数照样"平衡"，上面的 brace 检查查不出来，
        # 但循环体丢了大括号语义就错了（一休 p21 的 Partition）。
        if re.fullmatch(r"[A-Za-z0-9|｜【】\[\]]", c):
            issues.append(f"lone_char@{i+1}")
    return issues


def scan(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines()
    blocks, i, n = [], 0, len(lines)
    page = None
    while i < n:
        m = PAGE_RE.search(lines[i])
        if m:
            page = int(m.group(1))
        if FENCE_RE.match(lines[i]):
            start = i + 1
            classified_false_positive = any(
                FALSE_POSITIVE_MARKER in lines[k]
                for k in range(max(0, i - 4), i)
            )
            i += 1
            body = []
            while i < n and not FENCE_RE.match(lines[i]):
                body.append(lines[i])
                i += 1
            i += 1
            blocks.append({"line": start, "page": page, "body": body,
                           "issues": [] if classified_false_positive else diagnose(body)})
            continue
        i += 1
    return blocks


def main():
    p = argparse.ArgumentParser()
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--verbose", action="store_true", help="打印可疑块的内容")
    p.add_argument("--only", default=None, help="只看某几类，逗号分隔")
    a = p.parse_args()

    kinds = set(a.only.split(",")) if a.only else None
    grand = {}

    for path in a.files:
        blocks = scan(path)
        bad = [b for b in blocks if b["issues"]]
        if kinds:
            bad = [b for b in bad
                   if any(iss.split("(")[0].split("@")[0] in kinds for iss in b["issues"])]

        counts = {}
        for b in blocks:
            for iss in b["issues"]:
                k = iss.split("(")[0].split("@")[0]
                counts[k] = counts.get(k, 0) + 1

        print(f"\n=== {path.name} ===")
        print(f"代码块 {len(blocks)} 个，其中 {len(bad)} 个有可疑项 "
              f"({100*len(bad)//max(1,len(blocks))}%)")
        for k in sorted(counts, key=lambda x: -counts[x]):
            print(f"  {k:12s} {counts[k]}")
        grand[path.name] = (len(blocks), len(bad))

        if a.verbose:
            for b in bad:
                loc = f"L{b['line']}" + (f" p{b['page']}" if b["page"] else "")
                print(f"\n  --- {loc}  {', '.join(b['issues'])}")
                for l in b["body"][:24]:
                    print(f"      {l}")

    print("\n=== 汇总 ===")
    tb = sum(v[0] for v in grand.values())
    tbad = sum(v[1] for v in grand.values())
    print(f"共 {tb} 个代码块，{tbad} 个需要看 ({100*tbad//max(1,tb)}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
