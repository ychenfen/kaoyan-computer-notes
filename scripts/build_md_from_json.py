#!/usr/bin/env python3
"""从 MinerU 的 content_list.json 重建 Markdown。

为什么不用 MinerU 直接产出的 .md：
  那个 .md 是扁平化的，代码块围栏边界靠版面模型猜，经常把一个函数切成
  「半个围栏 + 一堆散落正文行」，还会跨页合并。而 content_list.json 里
  code 是独立的 code_body 字段、标题有显式 text_level、页眉页脚是独立
  type（水印主要藏在那儿），信息量大得多。

产出带 <!-- page N --> 标记，方便对着原 PDF 页码核对。

用法：
    build_md_from_json.py --work .mineru_work --stem "算法题讲义（新版...）" -o out.md
"""
import argparse
import json
import re
from pathlib import Path

import clean_mineru_md as C

SEG_RE = re.compile(r"\.p(\d{4})-(\d{4})$")


def find_segments(work: Path, stem: str):
    """按页码顺序返回 (起始页1基, content_list.json 路径)。"""
    segs = []
    for d in work.iterdir():
        if not d.is_dir() or not d.name.startswith(stem + ".p"):
            continue
        m = SEG_RE.search(d.name)
        if not m:
            continue
        hits = list(d.rglob("*_content_list.json"))
        if hits:
            segs.append((int(m.group(1)), hits[0]))
    segs.sort(key=lambda t: t[0])
    return segs


def clean_text(s: str) -> str:
    """正文过水印清洗。"""
    out = []
    for line in s.splitlines():
        c = C.strip_watermark(line)
        if c is None:
            continue
        # 正文中嵌入的代码字段同样会把小写 l 读成数字 1。
        # 只修正 `->` 后的固定字段名，不做普通文本的 1/l 猜测。
        c = re.sub(r"(?<=->)1chi1d\b|(?<=->)1child\b", "lchild", c)
        c = re.sub(r"(?<=->)rchi1d\b", "rchild", c)
        c = re.sub(r"(?<=->)1eft\b", "left", c)
        c = re.sub(r"(?<=->)1ink\b", "link", c)
        out.append(c)
    return "\n".join(out).strip()


def clean_code(body: str) -> str:
    """代码块：剥水印 + 修补已知的机械性错误 + 按花括号重建缩进。

    只做有把握的修补。花括号不平衡、两栏交错这类需要理解算法才能定夺的，
    留给 check_code_blocks.py 标出来人工核。
    """
    lines = body.splitlines()
    # 去掉 code_body 自带的围栏
    if lines and lines[0].strip().startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip().startswith("```"):
        lines = lines[:-1]

    fixed = []
    for line in lines:
        c = C.strip_watermark(line)
        if c is None:
            continue
        # 逐段核对后确认的独占一行水印/花括号误读残片。
        # 它们出现的位置均在函数体中，作为 C 语句不合法。
        if c.strip() in {"m", "研", "7", "了"}:
            continue
        c = normalize_code_chars(c)          # Unicode 减号/波浪/全角括号 -> ASCII
        c = C.fix_glued(c)
        c = C.restore_lost_comment(c)
        c = C.fix_zh_without_comment(c)
        for piece in split_comment_ate_stmt(c):   # 被注释吞掉的语句救回来
            fixed.extend(C.split_merged(piece))

    while fixed and not fixed[0].strip():
        fixed.pop(0)
    while fixed and not fixed[-1].strip():
        fixed.pop()

    # 同一代码块已明确声明大写 C 数组时，后续孤立的 `c[...]`
    # 只能是 OCR 大小写误读。限定在块内有声明、且没有小写 c 声明才修。
    joined = "\n".join(fixed)
    if re.search(r"\bint\s+C\s*\[", joined) and not re.search(r"\bint\s+c\s*\[", joined):
        fixed = [re.sub(r"\bc(?=\s*\[)", "C", line) for line in fixed]

    fixed = fix_brace_read_as_letter(fixed)
    fixed = insert_missing_func_brace(fixed)
    fixed = close_dangling_braces(fixed)
    return "\n".join(C.reindent_c(fixed))


# MinerU 会给 code_body 里的 markdown 特殊字符加转义（B\_Search、L \~ mid-1），
# 代码围栏里这些反斜杠是噪声，而且会让函数签名正则匹配不上。
_MD_ESCAPE_RE = re.compile(r"\\([_*~\[\]`#\-+.!|])")


def unescape_md(s: str) -> str:
    return _MD_ESCAPE_RE.sub(r"\1", s)


# OCR 把数学符号读成 Unicode 变体，代码里这些是编译不过的硬错误：
#   U+2212 MINUS SIGN、en/em dash -> ASCII '-'
#   U+FF5E 全角波浪、U+223C TILDE OPERATOR -> '~'
#   全角括号/逗号/分号 -> 半角
_UNI_FIX = {
    "−": "-", "–": "-", "—": "-", "‐": "-", "‑": "-", "－": "-", "﹣": "-",
    "～": "~", "∼": "~", "〜": "~",
    "（": "(", "）": ")", "；": ";", "，": ",",
    "＝": "=", "＜": "<", "＞": ">", "［": "[", "］": "]",
    "＋": "+", "＊": "*", "／": "/", "％": "%", "！": "!", "＆": "&",
}
_UNI_RE = re.compile("|".join(map(re.escape, _UNI_FIX)))

# 逐段阅读 Markdown 后确认的 OCR 字形误读。这些形式在 C 代码里
# 要么根本不可能合法，要么由同页上的类型/字段定义唯一确定。
# 只在 code_body 内修，不对正文做泛化的 `1 -> l` 替换。
_OCR_CODE_FIXES = [
    (re.compile(r"\bwhi1e\b"), "while"),
    (re.compile(r"(?<=->)1ink\b"), "link"),
    (re.compile(r"(?<=->)1chi1d\b|(?<=->)1child\b"), "lchild"),
    (re.compile(r"(?<=->)rchi1d\b"), "rchild"),
    (re.compile(r"(?<=->)1eft\b"), "left"),
    (re.compile(r"\b1eft\b"), "left"),
    (re.compile(r"\b1en\b"), "len"),
    (re.compile(r"\btai1\b"), "tail"),
    (re.compile(r"\bs1ow\b"), "slow"),
    (re.compile(r"\b1ink(?:list|1ist)\b"), "linklist"),
    (re.compile(r"\bma11oc\b"), "malloc"),
    (re.compile(r"(?<=->)va1\b"), "val"),
    (re.compile(r"\bMAxv\b"), "MAXV"),
    # OCR 把逻辑或 `||` 读成 Il / II / ll。只在两侧有空白时替换。
    (re.compile(r"(?<=\s)(?:Il|II|ll)(?=\s)"), "||"),
    # 三数组题中 C 的长度参数是小写 l，OCR 稳定读成数字 1。
    (re.compile(r"(int\s+[Cc]\[\]\s*,\s*int\s+)1\b"), r"\1l"),
    (re.compile(r"\bk\s*<\s*1\s*-\s*1\b"), "k < l - 1"),
    # 同一条声明中第二个变量前不能再出现 int。
    (re.compile(r"\bint\s+dist\[MAXV\]\s*,\s*int\s+path\[MAXV\]"),
     "int dist[MAXV], path[MAXV]"),
]


# OCR 把注释符 // 的第二个斜杠读成别的字符：/1 // 1/ // ／／ 等
_BROKEN_CMT_RE = re.compile(r"(?<![:/\w])/\s*[1lI|]\s+(?=[一-鿿])")


def normalize_code_chars(s: str) -> str:
    """只在代码行的「代码部分」替换，注释里的中文标点保持原样。"""
    out = []
    for line in s.splitlines():
        # 先救回被读坏的注释符（"/1 复制 B 中剩余..." -> "// 复制 B 中剩余..."）
        line = _BROKEN_CMT_RE.sub("// ", line)
        head, sep, tail = line.partition("//")
        head = _UNI_RE.sub(lambda m: _UNI_FIX[m.group(0)], head)
        line = head + sep + tail
        for rx, replacement in _OCR_CODE_FIXES:
            line = rx.sub(replacement, line)
        out.append(line)
    return "\n".join(out)


# 注释吞掉了代码语句：`// 将基准值A[L] 与A[i]交换 swap(A[L], A[i]);`
# 扫描件里注释和代码同列时会被读成一行，结果那条语句被注释掉 —— 语义直接错。
_CMT_ATE_STMT_RE = re.compile(
    r"^(?P<ind>\s*)(?P<cmt>//.*?)\s+"
    r"(?P<stmt>(?:[A-Za-z_]\w*\s*\([^;]*\)|[A-Za-z_][\w\[\]\.\->]*\s*=[^;]+|return\b[^;]*)\s*;)\s*$"
)


def split_comment_ate_stmt(line: str) -> list[str]:
    m = _CMT_ATE_STMT_RE.match(line)
    if not m:
        return [line]
    return [f"{m.group('ind')}{m.group('cmt')}", f"{m.group('ind')}{m.group('stmt')}"]


def brace_depth(code: str) -> int:
    """净花括号深度。字符串/注释里的括号不算。"""
    depth = 0
    for line in code.splitlines():
        s = C.strip_strings_and_comments(line) if hasattr(C, "strip_strings_and_comments") else line
        s = re.sub(r"//.*$", "", s)
        depth += s.count("{") - s.count("}")
    return depth


# 函数签名：返回类型 + 名字 + 参数表，且不以 ; 结尾（不是声明）
_C_KW = r"if|else|while|for|switch|case|do|return|break|continue|sizeof|typedef"
FUNC_SIG_RE = re.compile(
    r"^\s*(?:static\s+|inline\s+)?"
    r"(?!(?:" + _C_KW + r")\b)"                      # 返回类型位不能是控制关键字
    r"(?:void|int|char|float|double|long|short|unsigned|struct\s+\w+|\w+)\s*\**\s*"
    r"\**(?!(?:" + _C_KW + r")\b)\w+\s*"             # 函数名位也不能是
    r"\([^;{}]*\)\s*$"
)
CTRL_OPEN_RE = re.compile(r"^\s*(?:if|while|for|switch|else\s+if)\s*\(.*\)\s*$")


def code_lines(body: str) -> list[str]:
    ls = body.splitlines()
    if ls and ls[0].strip().startswith("```"):
        ls = ls[1:]
    if ls and ls[-1].strip().startswith("```"):
        ls = ls[:-1]
    return ls


def effective_depth(body: str) -> int:
    """补上缺失的函数体 { 之后的净花括号深度。

    OCR 常把函数签名后的 { 整个丢掉。那时 raw 深度算出来是 0（"平衡"），
    跨页切割就检测不到了。必须先补再算。
    """
    lines = fix_brace_read_as_letter(code_lines(body))
    lines = insert_missing_func_brace(lines)
    return brace_depth("\n".join(lines))


def looks_incomplete(body: str) -> bool:
    """这个代码块明显没写完（下一页还有）。

    不靠括号计数 —— OCR 常把函数签名后的 { 整个丢掉，那时深度是 0，
    看起来"平衡"其实缺了一大块。改看最后一行是不是悬空的构造。
    """
    ls = [l for l in code_lines(body) if l.strip() and not l.strip().startswith("//")]
    if not ls:
        return False
    last = re.sub(r"//.*$", "", ls[-1]).rstrip()
    if not last:
        return False
    if last.endswith(("{", ",", "&&", "||", "+", "-", "*", "=", "(")):
        return True
    if FUNC_SIG_RE.match(last) or CTRL_OPEN_RE.match(last):
        return True
    return False


# OCR 把独占一行的 { 读成别的字符：s S f t l i 1 5 【 ( 等。
# 单个字母/符号独占一行在 C 里永远不合法，所以只要上一行是悬空的控制语句
# 或函数签名，就能安全断定它本来是 {。
# 这类错误特别阴险：它让花括号计数"平衡"，体检查不出来，但循环体丢了大括号
# 语义就错了（一休 p21 的 Partition 就是 `while (i < j)` 后面跟了个 `s`）。
_LONE_JUNK_RE = re.compile(r"^\s*[sSftlLiI15tr\[\(【｛]\s*$")


def fix_brace_read_as_letter(lines: list[str]) -> list[str]:
    out = []
    for i, line in enumerate(lines):
        if _LONE_JUNK_RE.match(line):
            prev = ""
            for k in range(len(out) - 1, -1, -1):
                if out[k].strip():
                    prev = re.sub(r"//.*$", "", out[k]).rstrip()
                    break
            if (CTRL_OPEN_RE.match(prev) or FUNC_SIG_RE.match(prev) or prev.endswith(")")
                    or re.match(r"^\s*typedef\s+struct(?:\s+\w+)?\s*$", prev)):
                out.append(re.sub(r"\S", "{", line, count=1))
                continue
        out.append(line)
    return out


def close_dangling_braces(lines: list[str]) -> list[str]:
    """块开头是完整函数定义、结尾却少 } 的，补齐。

    跨页合并已经跑过，所以此时还缺 } 的要么是讲义本来只截了片段（那种块
    开头不是函数签名，不动它），要么就是 OCR 把末尾的 } 丢了 —— 后者补回来
    是安全的：一个以函数签名开头、以完整语句结尾的块，缺的只能是收尾括号。
    """
    body = [l for l in lines if l.strip()]
    if not body:
        return lines
    first = next((re.sub(r"//.*$", "", l) for l in body
                  if l.strip() and not l.strip().startswith("//")), "")
    if not FUNC_SIG_RE.match(first):
        return lines
    depth = brace_depth("\n".join(lines))
    if depth <= 0:
        return lines
    last = re.sub(r"//.*$", "", body[-1]).rstrip()
    # 结尾必须是完整语句或右括号，不能是悬空构造（那说明后面真的还有内容）
    if not last.endswith((";", "}")):
        return lines
    return lines + ["}"] * depth


def insert_missing_func_brace(lines: list[str]) -> list[str]:
    """函数签名后面缺 { 就补上。

    C 里函数体的 { 是强制的，所以这条推断不会猜错语义
    （对 if/while 不做 —— 那里单语句无花括号是合法写法）。
    """
    out = []
    for i, line in enumerate(lines):
        out.append(line)
        if not FUNC_SIG_RE.match(re.sub(r"//.*$", "", line)):
            continue
        # 找下一个非空行
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        if j < len(lines) and lines[j].strip().startswith("{"):
            continue          # 已经有了
        out.append("{")
    return out


def merge_split_code(items: list[dict]) -> list[dict]:
    """把被页边界劈开的代码块接回去。

    讲义里一个函数经常横跨两页，MinerU 按页产出两个 code 条目。分开渲染的话
    前半截少 }、后半截少 {，看起来像 OCR 错误，实际是切割假象。
    判据：前一个 code 净深度 > 0（有未闭合的 {），后一个 code 净深度 < 0，
    且中间没有标题（有标题说明真的换了话题）。
    """
    out = []
    for item in items:
        if item.get("type") != "code" or not out:
            out.append(item)
            continue

        # 往回找最近的 code。可以跨过页眉页脚和普通正文（页边界处常夹着
        # 页脚残余、图注），但遇到标题就停 —— 有标题说明真的换了话题。
        prev_i = None
        for k in range(len(out) - 1, -1, -1):
            it = out[k]
            t = it.get("type")
            if t in ("page_number", "header", "footer"):
                continue
            if t == "text" and not it.get("text_level"):
                continue                      # 普通正文，跨过去继续找
            if t == "code":
                prev_i = k
            break                              # 标题/表格/图片 -> 停

        if prev_i is None:
            out.append(item)
            continue

        prev = out[prev_i]
        pb = prev.get("code_body") or ""
        cb = item.get("code_body") or ""
        cb_first = next((l.strip() for l in code_lines(cb) if l.strip()), "")
        # 判深度前先补掉缺失的函数体 { ，否则 OCR 丢了 { 的块深度算成 0，
        # 看起来"平衡"，跨页切割就检测不出来（p57/p58 的 Qsort 就是这样漏的）
        pd = effective_depth(pb)
        cd = effective_depth(cb)
        # 接回条件（任一成立即可）：
        #   a) 前块有未闭合的 { 且后块有多余的 }  —— 典型跨页切割
        #   b) 前块语法上明显没写完（签名/控制语句悬空）
        #   c) 后块第一行就是个孤立的 } —— 一眼就是上一块的尾巴
        if (pd > 0 and cd < 0) or \
           (looks_incomplete(pb) and not FUNC_SIG_RE.match(cb_first)) or \
           (pd >= 0 and re.fullmatch(r"[}\s;]+", cb_first) is not None):
            merged = dict(prev)
            a = (prev.get("code_body") or "").rstrip()
            b = (item.get("code_body") or "").lstrip()
            # 去掉接缝处的围栏
            a = re.sub(r"\n```\s*$", "", a)
            b = re.sub(r"^```\w*\n", "", b)
            merged["code_body"] = a + "\n" + b
            merged["_merged_pages"] = True
            out[prev_i] = merged
            continue

        out.append(item)
    return out


def render(item: dict) -> str | None:
    t = item.get("type")

    if t in ("page_number", "header", "footer"):
        return None                      # 页眉页脚，水印大本营，整类丢

    if t == "text":
        txt = clean_text(item.get("text") or "")
        if not txt:
            return None
        lvl = item.get("text_level")
        if lvl:
            try:
                n = max(2, min(6, int(lvl)))
            except (TypeError, ValueError):
                n = 2
            return f"{'#' * n} {txt}"
        return txt

    if t == "code":
        body = clean_code(item.get("code_body") or "")
        if not body.strip():
            return None
        cap = clean_text(" ".join(item.get("code_caption") or []))
        block = f"```c\n{body}\n```"
        return f"{cap}\n\n{block}" if cap else block

    if t == "table":
        body = (item.get("table_body") or "").strip()
        if not body:
            return None
        body = clean_text(body)
        cap = clean_text(" ".join(item.get("table_caption") or []))
        return f"{cap}\n\n{body}" if cap else body

    if t == "image":
        p = item.get("img_path")
        if not p:
            return None
        cap = clean_text(" ".join(item.get("image_caption") or []))
        return f"![{cap}]({p})"

    # 其它类型兜底：有 text 就当正文
    txt = clean_text(item.get("text") or "")
    return txt or None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", type=Path, default=Path(".mineru_work"))
    ap.add_argument("--stem", required=True)
    ap.add_argument("--title", default=None)
    ap.add_argument("-o", "--out", type=Path, required=True)
    a = ap.parse_args()

    segs = find_segments(a.work, a.stem)
    if not segs:
        raise SystemExit(f"在 {a.work} 下没找到 {a.stem} 的分段结果")

    # 先把所有段的条目按页码拼成一条流，再做跨页代码合并
    # （合并要跨段边界，所以不能在段内单独做）
    flat = []
    for start_page, jpath in segs:
        for item in json.loads(jpath.read_text(encoding="utf-8")):
            try:
                pidx = int(item.get("page_idx") or 0)
            except (TypeError, ValueError):
                pidx = 0
            it = dict(item)
            it["_page"] = start_page + pidx
            # 反转义要在合并判断之前做，否则 B\_Search 这种匹配不上函数签名
            if it.get("code_body"):
                it["code_body"] = unescape_md(it["code_body"])
            flat.append(it)

    before = sum(1 for x in flat if x.get("type") == "code")
    flat = merge_split_code(flat)
    after = sum(1 for x in flat if x.get("type") == "code")
    print(f"跨页代码合并: {before} -> {after} 块 (接回 {before - after} 处)")

    parts = [f"# {a.title or a.out.stem}", ""]
    cur_page = None
    n_items = 0
    if True:
        items = flat
        for item in items:
            page = item.get("_page", 1)
            chunk = render(item)
            if chunk is None:
                continue
            if page != cur_page:
                parts.append("")
                parts.append(f"<!-- page {page} -->")
                cur_page = page
            parts.append("")
            parts.append(chunk)
            n_items += 1

    text = "\n".join(parts)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text, encoding="utf-8")
    print(f"{a.out}: {len(segs)} 段, {n_items} 条目, {text.count(chr(10))} 行")


if __name__ == "__main__":
    main()
