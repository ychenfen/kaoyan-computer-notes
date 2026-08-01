#!/usr/bin/env python3
"""从 MinerU 的 content_list.json 重建 Markdown，而不是修补它拍平后的 .md。

为什么不用 MinerU 的 .md：它把一个函数拆成多个 code 块、给碎片套随机语言标签
（实测出现 erlang / javascript），拍平成 markdown 后代码围栏就碎了。
content_list.json 保留了 type / sub_type / text_level / page_idx / bbox，
在这一层合并才干净。

产出带 <!-- page N --> 标记，方便跟原 PDF 对照。
用法：build_md_from_content.py <stem> --out out.md --title "标题"
"""
import argparse
import json
import re
from pathlib import Path

import clean_mineru_md as C   # 复用水印清洗和缩进重建

WORK = Path(".mineru_work")


def load_items(stem: str):
    """按页码顺序返回所有条目，page 换算成整册绝对页码。"""
    items = []
    for segdir in sorted(WORK.glob(f"{stem}.p*")):
        m = re.search(r"\.p(\d{4})-(\d{4})$", segdir.name)
        if not m:
            continue
        offset = int(m.group(1)) - 1
        cl = next(segdir.rglob("*_content_list.json"), None)
        if not cl:
            continue
        for it in json.loads(cl.read_text(encoding="utf-8")):
            it["_page"] = offset + int(it.get("page_idx", 0)) + 1
            items.append(it)
    items.sort(key=lambda x: x["_page"])
    return items


def clean_text(s: str) -> str:
    out = C.strip_watermark(s or "")
    return "" if out is None else out.strip()


_FENCE_RE = re.compile(r"^\s*```\w*\s*$")


def code_lines(body: str):
    """取出 code_body 里的真实代码行，剥掉 MinerU 套的假围栏和硬换行尾空格。"""
    out = []
    for raw in (body or "").splitlines():
        if _FENCE_RE.match(raw):
            continue                      # 丢掉 ```erlang / ```javascript 这种
        line = raw.rstrip()
        line = re.sub(r"\s+$", "", line)  # markdown 硬换行的尾随空格
        cleaned = C.strip_watermark(line)
        if cleaned is None:
            continue
        out.append(cleaned)
    return out


def emit_code(buf: list[str]) -> list[str]:
    """把攒起来的代码行输出成一个围栏。

    顺序有讲究：先去 markdown 转义和粘连 → 补被水印吃掉的 // → 补漏掉的花括号
    → 最后才按花括号深度重建缩进（缩进依赖花括号，所以必须放最后）。
    """
    body = [C.fix_missing_comma(C.unescape_md(C.fix_glued(l))) for l in buf]
    body = [C.restore_lost_comment(l) for l in body]
    # 标点规范化要放在 restore_lost_comment 之后 —— 那一步依赖 // 的位置来切分
    body = [C.normalize_code_punct(l) for l in body]
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    if not body:
        return []
    body = C.repair_braces(body)
    return ["```c", *C.reindent_c(body), "```", ""]


def build(stem: str, title: str) -> str:
    items = load_items(stem)
    out = [f"# {title}", ""]
    cur_page = None
    pending_page = None
    code_buf: list[str] = []

    def flush():
        """把攒着的代码行吐成围栏。"""
        nonlocal code_buf
        if code_buf:
            out.extend(emit_code(code_buf))
            code_buf = []

    def emit_page_marker():
        """页码标记推迟到真正要写非代码内容时才落 —— 否则跨页的函数会被切断。"""
        nonlocal pending_page, cur_page
        if pending_page is not None:
            out.append(f"<!-- page {pending_page} -->")
            out.append("")
            cur_page = pending_page
            pending_page = None

    for it in items:
        typ = it.get("type")

        if typ == "page_number":
            continue                      # 页脚，丢

        if it["_page"] != (pending_page if pending_page is not None else cur_page):
            pending_page = it["_page"]

        if typ == "code":
            # 连续的 code 条目视为同一个逻辑代码块，攒着一起出围栏。
            # 关键：不在这里 flush，也不落页码标记 —— 函数经常跨页，
            # 早期版本在页面切换时无条件 flush，把一个函数劈成
            # 花括号 +2 / -2 的两半（实测页13/页14 的折半查找）。
            code_buf.extend(code_lines(it.get("code_body", "")))
            continue

        flush()
        emit_page_marker()

        if typ == "text":
            txt = clean_text(it.get("text", ""))
            if not txt:
                continue
            lvl = it.get("text_level")
            if lvl:
                # MinerU 在这份材料里只给出 text_level=2 一档，映射成 ## 即可
                # （# 留给整册标题）
                out.append("#" * max(2, int(lvl)) + " " + txt)
            else:
                out.append(txt)
            out.append("")

        elif typ == "table":
            tb = clean_text(it.get("table_body", ""))
            cap = clean_text(" ".join(it.get("table_caption") or []))
            if cap:
                out.append(f"**{cap}**")
                out.append("")
            if tb:
                out.append(tb)
                out.append("")

        elif typ in ("image", "equation"):
            p = it.get("img_path")
            if p:
                alt = "公式" if typ == "equation" else "图"
                out.append(f"![{alt} p{cur_page}]({p})")
                out.append("")

    flush()
    emit_page_marker()

    # 压连续空行
    final, blank = [], 0
    for line in out:
        if line.strip():
            blank = 0
            final.append(line)
        else:
            blank += 1
            if blank <= 1:
                final.append("")
    return "\n".join(final).strip() + "\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("stem")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--title", required=True)
    a = p.parse_args()
    a.out.write_text(build(a.stem, a.title), encoding="utf-8")
    print(f"-> {a.out} ({a.out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
