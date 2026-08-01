#!/usr/bin/env python3
"""清洗 MinerU pipeline 后端产出的 Markdown。

针对实测到的四类问题：
  1. 水印碎片漏进正文/代码（"王道计"、"考研"、"W W W"、"oyan.com" 等行尾内联残渣）
  2. 代码块被版面模型切碎：开了 ```c 围栏又提前闭合，后半段变成散落正文行
  3. 代码缩进丢失（全顶格）
  4. 标识符粘连（intB_Search / return1）

第 3 条按花括号深度重建缩进；第 4 条只修有把握的固定模式，不做泛化替换。
用法：clean_mineru_md.py in.md -o out.md
"""
import argparse
import re
from pathlib import Path

# --- 1. 水印 ---------------------------------------------------------------

# 水印原文："王道计算机考研" + "www.cskaoyan.com"，斜排叠在页面上。
# OCR 会把它切成任意连续子串，塞在行尾、行首，甚至代码行中间和表格单元格里，
# 而且末字常被读错（考→艺/具/译/！）。所以分两档处理。
#
# 一档：长到不可能是正文的形式，整行任意位置都剥。
_WM_STRONG = [
    "王道计算机考研", "王道计算机考", "王道计算机艺", "王道计算机", "王道计算",
    "王道计具", "王道计算机", "王道计！", "王道计", "王道译", "王道艺",
    "道计算机考研", "道计算机", "道计算", "道计", "计算机考研", "算机考研",
    "www.cskaoyan.com", "www.cska", "www.c", ".cskaoyan.com", "cskaoyan.com", "cskaoyan", "cskaoya", "cska",
    "skaoyan.com", "skaoyan", "skaoy", "kaoyan.com", "kaoyan", "aoyan.com", "aoyan",
    "oyan.com", "yan.com", "an.com", "n.com", ".com", "com",
]
# URL 残段前面常粘一个数字和点（"7.cskaoyan.com"）
_WM_STRONG_RE = re.compile(r"\d?\.?(?:" + "|".join(re.escape(s) for s in _WM_STRONG) + r")")

# 二档："王道" 单独出现。正文里出现一般是"王道书""王道的"这种紧跟后文，
# 所以只在两侧都是空白/边界时剥，降低误伤。
_WM_WEAK_RE = re.compile(r"(?:(?<=\s)|^)王道(?=\s|$)")
# 竖排 www 被读成 "W W W" / "Ww w" / "w w w" 这类
_WM_W_RE = re.compile(r"(?:(?<=\s)|^)[Ww](\s+[Ww]){1,3}(?=\s|$)")
# 表格单元格里的水印：2+ 空格后跟一两个水印字，到单元格结束
_WM_CELL_RE = re.compile(r"\s{2,}[王道计算机考研艺具译]{1,3}(?=</td>|</th>|\s*</)")
# 代码符号（; } ) ]）之后跟一串水印字，到行尾。
# 涵盖各种截断和 OCR 误读："} 机考研"、"; 道计算机考"、") 尊机考"、"; 笔机"、"} 计算机"
# 只在代码符号后面剥，所以正文里的"计算机组成"不会被误伤。
_WM_CHARS = "王道计算机考研尊笔艺具译"
_WM_AFTER_CODE_RE = re.compile(rf"(?<=[;{{}}\)\]])[ \t]+[{_WM_CHARS}]{{1,8}}[ \t]*$")
# 水印夹在代码和行内注释之间：`swap(A[0], A[i]); 机考研 // 将基准值放入他的最终位置`
_WM_BEFORE_CMT_RE = re.compile(rf"(?<=[;{{}}\)\]])[ \t]+[{_WM_CHARS}]{{1,8}}[ \t]+(?=//)")
# 水印残片前偶尔粘一个 OCR 字符：`E道计 while (...)`、`; 1考研`。
# 只在行首/空白边界处处理，避免吃掉标识符中的正常文字。
_WM_OCR_PREFIX_RE = re.compile(
    r"(?:(?<=\s)|^)[A-Za-z0-9]{0,2}(?:道计(?:算机)?|考研)(?=\s|$)"
)

# 注释符被水印压掉一半："/边的权值"、"7/ 区间非空"、"| / 选首元素"
# 单个 / 后面跟中文或空格+中文，几乎不可能是除法
_BROKEN_COMMENT_RE = re.compile(r"(?<![/:*])[0-9|｜]?/(?!/)(?=\s*[一-鿿])")

_WM_ONLY_RE = re.compile(
    r"^[\s*#>·.,，。|_\-—！]*(?:"
    + "|".join(re.escape(s) for s in _WM_STRONG)
    + r"|王道|考研|com|ka|w+)[\s*#>·.,，。|_\-—！]*$",
    re.IGNORECASE,
)


def strip_watermark(line: str) -> str | None:
    """剥掉水印（行首/行中/行尾/表格单元格）。返回 None 表示整行该删。"""
    if _WM_ONLY_RE.match(line):
        return None
    out = _WM_CELL_RE.sub("", line)
    out = _WM_AFTER_CODE_RE.sub("", out)
    out = _WM_BEFORE_CMT_RE.sub(" ", out)
    out = _WM_OCR_PREFIX_RE.sub("", out)
    out = _WM_STRONG_RE.sub("", out)
    out = _WM_WEAK_RE.sub("", out)
    out = _WM_W_RE.sub("", out)
    # 剥完可能留下多余空格
    out = re.sub(r"[ \t]{3,}", "  ", out)
    return out.rstrip()


# 水印盖掉 // 的情况：代码行尾有中文说明但没有注释符，补回来。
# 语句结束符（; } ) {）后面只隔一个空格也算 —— 实测 "if (L >= R) return; 区间≤1，返回"
# 就是单空格，早期版本要求 2 空格以上，漏掉了一大批。
_LOST_COMMENT_RE = re.compile(
    r"^(?P<code>\s*\S.*?[;{}\)])(?P<gap>\s+)(?P<zh>[一-鿿][^/]*)$"
)


def restore_lost_comment(line: str) -> str:
    """`if (x > k) 当前值更大` -> `if (x > k) // 当前值更大`

    水印斜压在代码行上时会盖掉 `//`，剥掉水印后剩下语法不合法的 C。
    先修被啃成 `/` 或 `7/` 的半个注释符，再补完全丢失的。
    """
    line = _BROKEN_COMMENT_RE.sub("//", line)
    if "//" in line:
        return line
    m = _LOST_COMMENT_RE.match(line)
    if not m:
        return line
    return f"{m.group('code')}{m.group('gap')}// {m.group('zh')}"


# --- 2/3. 代码块合并 + 重建缩进 -------------------------------------------

_C_KEYWORDS = (
    "int ", "void ", "char ", "float ", "double ", "long ", "short ", "unsigned ",
    "struct ", "typedef ", "return", "if ", "if(", "else", "for ", "for(",
    "while ", "while(", "switch", "case ", "break", "continue", "printf",
    "scanf", "malloc", "free(", "NULL", "sizeof",
)


def looks_like_code(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if s in ("{", "}", "};", "}", "{"):
        return True
    if s.startswith("//") or s.startswith("/*"):
        return True
    if any(s.startswith(k) for k in _C_KEYWORDS):
        return True
    # 含分号结尾、或含 C 运算符组合
    if s.endswith(";") or s.endswith("{") or s.endswith("}"):
        return True
    if re.search(r"(==|!=|<=|>=|\+\+|--|->|\[\s*\w+\s*\])", s):
        return True
    # 行内任意位置有分号（MinerU 常把代码和右侧注释挤成一行）
    if ";" in s:
        return True
    # 行内注释
    if "//" in s:
        return True
    # 形如 R = mid - 1 的赋值
    if re.match(r"^\*?\w+(\[[^\]]*\])?(\.|->)?\w*\s*(=|\+=|-=)\s*\S", s):
        return True
    return False


def is_prose(line: str) -> bool:
    """明显是中文说明文字（用来判断代码段到哪结束）。"""
    s = line.strip()
    if not s:
        return False
    if s.startswith(("#", "|", "<table", "•", "●", "- ", "1.", "2.", "3.", "!")):
        return True
    if looks_like_code(s):
        return False
    # 中文字符占比高且不含代码符号
    han = len(re.findall(r"[一-鿿]", s))
    return han >= 4 and not re.search(r"[;{}]", s)


_FIX_GLUED = [
    (re.compile(r"\b(int|void|char|float|double|long)([A-Z]\w*)"), r"\1 \2"),
    (re.compile(r"\breturn(\d)"), r"return \1"),
    (re.compile(r"\breturn(-\d)"), r"return \1"),
    (re.compile(r"\breturn([A-Za-z_]\w*;)"), r"return \1"),
    # `count [A[i]]` -> `count[A[i]]`：OCR 在标识符和下标间插空格
    (re.compile(r"\b(\w+) +(\[[A-Za-z_])"), r"\1\2"),
    # `count[A[i]]++标记...` -> `count[A[i]]++; // 标记...`
    (re.compile(r"(\+\+|--)([一-鿿])"), r"\1; // \2"),
    # `if (A[i] > B[j])j++;` -> `if (A[i] > B[j]) j++;`
    (re.compile(r"\)([A-Za-z_]\w*(?:\+\+|--|\s*=))"), r") \1"),
    # `B_Search(A 0, n-1, x)` -> `B_Search(A, 0, n-1, x)`：OCR 吞掉实参逗号。
    # 只在「左括号 + 标识符 + 空格 + 数字」这种不可能合法的形状上补。
    (re.compile(r"\(([A-Za-z_]\w*) (\d)"), r"(\1, \2"),
]

# 注释行尾残留的单个水印字（"//快速排序函数 王"）。
# 只在注释行里剥，且只剥 1-2 个字，避免吃掉真正的中文注释末字。
_WM_COMMENT_TAIL_RE = re.compile(r"(//[^/]*?)\s+[王道计算机考研艺具译]{1,4}\s*$")

# 代码语句后面紧跟中文说明但缺 `; //`（水印压掉了）。
# 只处理「语句像完整表达式」的情况，避免把中文注释切错。
_ZH_AFTER_STMT_RE = re.compile(
    r"^(?P<ind>\s*)(?P<code>[A-Za-z_][\w\[\]\.\->\(\)\*\+\-]*(?:\s*[-+*/=<>!]=?\s*[^;]*?)?)"
    r"(?P<semi>;)?\s+(?P<zh>[一-鿿][^/]*)$"
)


def fix_zh_without_comment(line: str) -> str:
    """`输出 A[i]; 说明 A[i] 之前出现过` -> `输出 A[i];  // 说明 ...`"""
    if "//" in line:
        return _WM_COMMENT_TAIL_RE.sub(r"\1", line)
    m = _ZH_AFTER_STMT_RE.match(line)
    if not m:
        return line
    code = m.group("code").rstrip()
    if not code or code.startswith(("输出", "若", "例如", "解析")):
        return line   # 整行本来就是中文说明，别动
    semi = m.group("semi") or ""
    return f"{m.group('ind')}{code}{semi}  // {m.group('zh')}"


# 两条语句挤一行：`mid = (L+R)/2; if (A[mid]==x)` -> 拆两行
_MERGED_RE = re.compile(
    r"^(?P<ind>\s*)(?P<first>[^;]+;)\s+(?P<second>(?:if|while|for|else|return|int|void|char)\b.*)$"
)


def split_merged(line: str) -> list[str]:
    if "//" in line:
        return [line]
    m = _MERGED_RE.match(line)
    if not m:
        return [line]
    return [f"{m.group('ind')}{m.group('first')}", f"{m.group('ind')}{m.group('second')}"]


def fix_glued(s: str) -> str:
    for rx, rep in _FIX_GLUED:
        s = rx.sub(rep, s)
    return s


# --- 代码修复（只修能确定的） ---------------------------------------------

_MD_ESCAPES = [
    (re.compile(r"\\_"), "_"),      # B\_Search -> B_Search
    (re.compile(r"\\~"), "~"),      # A[0\~j]   -> A[0~j]
    (re.compile(r"\\\*"), "*"),
    (re.compile(r"\\\["), "["),
    (re.compile(r"\\\]"), "]"),
]

# 函数签名：返回类型 + 名字 + 参数表，行尾没有分号也没有花括号
_SIG_RE = re.compile(
    r"^\s*(?:(?:int|void|char|float|double|long|short|unsigned|bool)\b[\s*]*"
    r"|struct\s+\w+[\s*]*|\w+\s*\*\s*)\w+\s*\([^;{]*\)\s*$"
)
# 调用里标识符和数字之间漏了逗号：B_Search(A 0, n-1, x)
_MISSING_COMMA_RE = re.compile(r"(\(|,\s*)(\w+)\s+(\d)")


def unescape_md(s: str) -> str:
    for rx, rep in _MD_ESCAPES:
        s = rx.sub(rep, s)
    return s


# OCR 把运算符和标点读成了全角/数学符号，在 C 里非法。
# 只在代码部分替换 —— 注释里的中文标点是正常的，别动。
_PUNCT_MAP = str.maketrans({
    "−": "-", "–": "-", "—": "-", "－": "-",     # 各种破折号/减号 -> ASCII 减
    "，": ",", "；": ";", "：": ":",
    "（": "(", "）": ")", "［": "[", "］": "]",
    "＝": "=", "＜": "<", "＞": ">",
    "×": "*", "∼": "~", "～": "~",
})
_PUNCT_MULTI = [("≤", "<="), ("≥", ">="), ("≠", "!=")]


def normalize_code_punct(line: str) -> str:
    """把代码部分的全角/数学符号换成 ASCII，注释部分原样保留。

    实测代码里混进了 U+2212 减号(17处)、全角分号(31处)、全角逗号
    （`void ans(int A，int n)` 这种函数签名里），这些都编译不过。
    """
    idx = line.find("//")
    code, comment = (line, "") if idx < 0 else (line[:idx], line[idx:])
    code = code.translate(_PUNCT_MAP)
    for src, dst in _PUNCT_MULTI:
        code = code.replace(src, dst)
    return code + comment


def fix_missing_comma(s: str) -> str:
    """`f(A 0, n)` -> `f(A, 0, n)`。括号内「标识符 空格 数字」在 C 里永远非法。"""
    return _MISSING_COMMA_RE.sub(r"\1\2, \3", s)


def _next_code_idx(lines: list[str], i: int) -> int | None:
    """下一个既非空行也非纯注释行的下标。"""
    for j in range(i + 1, len(lines)):
        s = lines[j].strip()
        if not s or s.startswith("//") or s.startswith("/*"):
            continue
        return j
    return None


def repair_braces(lines: list[str]) -> list[str]:
    """补 OCR 漏掉的花括号。

    两种情形，都是实测统计出来的主要缺陷：
      1. 函数签名后面直接跟语句，漏了 `{`（占花括号不平衡的大头）
      2. 块尾的 `}` 被截断
    只在能确定的位置动手：不猜缺失的运算符、不猜下标。
    """
    out = list(lines)

    # 情形 1：逐个函数签名检查
    i = 0
    while i < len(out):
        if _SIG_RE.match(out[i]):
            j = _next_code_idx(out, i)
            if j is not None and not out[j].strip().startswith("{"):
                out.insert(i + 1, "{")
                i = j + 1
                continue
        i += 1

    # 情形 2：控制语句漏了 {，但对应的 } 还在（delta 为负）
    #
    # 只在候选唯一时动手。插错位置会静默改变程序语义（循环体范围变了），
    # 这比留一个看得见的语法错误危险，所以多个候选时宁可不修、交给体检器标出来。
    out = _repair_ctrl_brace(out)

    # 情形 3：补齐块尾缺的 }
    text = "\n".join(out)
    delta = text.count("{") - text.count("}")
    if 0 < delta <= 3:
        out.extend(["}"] * delta)
    return out


def _stmt_count(lines: list[str]) -> int:
    return sum(1 for l in lines if ";" in l)


def _repair_ctrl_brace(lines: list[str]) -> list[str]:
    """delta<0 时，给唯一那个「缺 { 的控制语句」补上。"""
    text = "\n".join(lines)
    delta = text.count("{") - text.count("}")
    if delta >= 0:
        return lines

    ctrl = re.compile(r"^\s*(?:while|for|if|else\s+if)\s*\(.*\)\s*$")
    cands = []
    for i, l in enumerate(lines):
        if not ctrl.match(l):
            continue
        j = _next_code_idx(lines, i)
        if j is None or lines[j].strip().startswith("{"):
            continue
        # body 区间 = 到下一个以 } 开头的行为止
        end = next((k for k in range(j, len(lines)) if lines[k].strip().startswith("}")), None)
        if end is None:
            continue
        # 单语句体不需要花括号，不算候选
        if _stmt_count(lines[j:end]) >= 2:
            cands.append(i)

    if len(cands) != 1:
        return lines            # 0 个或多个候选：不猜
    out = list(lines)
    out.insert(cands[0] + 1, "{")
    return out


def reindent_c(lines: list[str]) -> list[str]:
    """按花括号深度重建缩进。MinerU 出来的代码全顶格，这步让它可读。"""
    out, depth = [], 0
    for raw in lines:
        s = raw.strip()
        if not s:
            out.append("")
            continue
        # 先减：本行以 } 开头
        closing = len(re.findall(r"^[}\s]*\}", s))
        if s.startswith("}"):
            depth = max(0, depth - 1)
        out.append("    " * depth + s)
        # 再加：本行净增的 {
        opens = s.count("{") - s.count("}")
        if opens > 0:
            depth += opens
        elif opens < 0 and not s.startswith("}"):
            depth = max(0, depth + opens)
    return out


def process(text: str) -> str:
    lines = text.splitlines()

    # 第一遍：剥水印
    stage1 = []
    for line in lines:
        cleaned = strip_watermark(line)
        if cleaned is None:
            continue
        stage1.append(cleaned)

    # 第二遍：把「围栏闭合后紧跟的代码行」吸回围栏
    out, i, n = [], 0, len(stage1)
    while i < n:
        line = stage1[i]
        if re.match(r"^```", line.strip()):
            # 收集这个围栏内的内容
            body, i = [], i + 1
            while i < n and not stage1[i].strip().startswith("```"):
                body.append(stage1[i]); i += 1
            i += 1  # 跳过闭合围栏
            # 往后看：紧随的散落代码行也吸进来
            while i < n:
                nxt = stage1[i]
                if not nxt.strip():
                    # 空行：只有后面还是代码才继续吸
                    j = i + 1
                    while j < n and not stage1[j].strip():
                        j += 1
                    if j < n and not is_prose(stage1[j]) and looks_like_code(stage1[j]):
                        body.append(""); i = j; continue
                    break
                if nxt.strip().startswith("```"):
                    # 相邻的下一个围栏，直接合并
                    i += 1
                    while i < n and not stage1[i].strip().startswith("```"):
                        body.append(stage1[i]); i += 1
                    i += 1
                    continue
                if is_prose(nxt) or not looks_like_code(nxt):
                    break
                body.append(nxt); i += 1
            fixed = []
            for b in body:
                b = fix_glued(b)
                b = restore_lost_comment(b)
                b = fix_zh_without_comment(b)
                fixed.extend(split_merged(b))
            body = fixed
            while body and not body[0].strip():
                body.pop(0)
            while body and not body[-1].strip():
                body.pop()
            out.append("```c")
            out.extend(reindent_c(body))
            out.append("```")
            continue
        out.append(line); i += 1

    # 压连续空行
    final, blank = [], 0
    for line in out:
        if line.strip():
            blank = 0; final.append(line)
        else:
            blank += 1
            if blank <= 1:
                final.append("")
    return "\n".join(final).strip() + "\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("src", type=Path)
    p.add_argument("-o", "--out", type=Path, required=True)
    a = p.parse_args()
    a.out.write_text(process(a.src.read_text(encoding="utf-8")), encoding="utf-8")
    print(f"{a.src.name} -> {a.out} ({a.out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
