#!/usr/bin/env python3
"""Mistral OCR -> Markdown，分块 + 可断点续跑 + 插图落地为本地文件。

相比 mistral_ocr_pdf_chunks.py 的改动：
  1. 水印过滤针对王道讲义（王道计算机考研 / www.cskaoyan.com / 页脚页码）
  2. 插图存成 assets/ 下的真实文件并用相对路径引用，而不是内联 base64
  3. 每块 md 落盘缓存，中断后重跑只补没跑完的块

用法：
    export MISTRAL_API_KEY=...      # 或 source ~/.config/mistral/secret.env
    python mistral_ocr_v2.py in.pdf --out out.md
"""
import argparse
import base64
import json
import os
import re
import time
from pathlib import Path

import fitz

# mistralai 2.x 把包挪到了 mistralai.client，1.x 在顶层。两边都兜住。
try:
    from mistralai.client import Mistral
    from mistralai.client.models.file import File
except ImportError:  # mistralai 1.x
    from mistralai import Mistral
    from mistralai.models.file import File


def chunk_pdf(src: Path, chunk_dir: Path, chunk_pages: int):
    doc = fitz.open(src)
    chunks = []
    for start in range(0, doc.page_count, chunk_pages):
        end = min(start + chunk_pages, doc.page_count)
        out = chunk_dir / f"{src.stem}.pages-{start + 1:04d}-{end:04d}.pdf"
        if not out.exists():
            sub = fitz.open()
            sub.insert_pdf(doc, from_page=start, to_page=end - 1)
            sub.save(out, garbage=4, deflate=True)
            sub.close()
        chunks.append((start, end, out))
    doc.close()
    return chunks


def read_json(path: Path):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def write_json(path: Path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def upload_with_retry(client, pdf: Path, cache_path: Path, cache, retries: int):
    key = str(pdf.resolve())
    if key in cache:
        return cache[key]
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            print(f"  上传 {pdf.name} (第 {attempt}/{retries} 次) ...", flush=True)
            with pdf.open("rb") as fh:
                uploaded = client.files.upload(
                    file=File(fileName=pdf.name, content=fh, content_type="application/pdf"),
                    purpose="ocr",
                    timeout_ms=900_000,
                )
            cache[key] = uploaded.id
            write_json(cache_path, cache)
            return uploaded.id
        except Exception as exc:
            last_error = exc
            print(f"  上传失败: {exc}", flush=True)
            time.sleep(5 * attempt)
    raise last_error


# --- 水印 / 页脚清理 -------------------------------------------------------

WATERMARK_TOKENS = (
    "王道计算机考研",
    "王道考研",
    "cskaoyan",
    "CSKAOYAN",
    "更多考研资料",
    "更多免费考研资料",
)
# 页脚形如 "21 / 264"、"21/264"、"- 21 -"
FOOTER_RE = re.compile(r"^\s*[-—]?\s*\d{1,4}\s*(?:/\s*\d{1,4})?\s*[-—]?\s*$")
# 水印被 OCR 成竖排单字散落时的残渣：整行只有 1-3 个来自水印的汉字
WATERMARK_CHARS = set("王道计算机考研")


def is_watermark_line(stripped: str) -> bool:
    if not stripped:
        return False
    if any(tok in stripped for tok in WATERMARK_TOKENS):
        return True
    # 纯水印单字残渣（去掉标点后长度 <= 3 且全部来自水印字符集）
    bare = re.sub(r"[\s\.,·。，、|_\-—*#>]", "", stripped)
    if 0 < len(bare) <= 3 and set(bare) <= WATERMARK_CHARS:
        return True
    return False


def clean_markdown(markdown: str) -> str:
    lines = []
    for line in markdown.splitlines():
        stripped = line.strip()
        if is_watermark_line(stripped):
            continue
        if FOOTER_RE.match(stripped):
            continue
        lines.append(line.rstrip())
    # 压掉连续空行
    out, blank = [], 0
    for line in lines:
        if line.strip():
            blank = 0
            out.append(line)
        else:
            blank += 1
            if blank <= 1:
                out.append("")
    return "\n".join(out).strip()


# --- 插图落地 -------------------------------------------------------------

def save_image(image, assets_dir: Path, page_no: int, seq: int) -> str | None:
    """把 OCR 返回的插图写成本地文件，返回相对 md 的引用路径。"""
    payload = getattr(image, "image_base64", None)
    if not payload:
        return None
    ext = "png"
    if payload.startswith("data:"):
        header, _, payload = payload.partition(",")
        m = re.search(r"image/(\w+)", header)
        if m:
            ext = m.group(1).replace("jpeg", "jpg")
    else:
        raw_id = getattr(image, "id", "") or ""
        if "." in raw_id:
            ext = raw_id.rsplit(".", 1)[1].replace("jpeg", "jpg")
    try:
        blob = base64.b64decode(payload)
    except Exception:
        return None
    assets_dir.mkdir(parents=True, exist_ok=True)
    name = f"p{page_no:04d}-{seq}.{ext}"
    (assets_dir / name).write_bytes(blob)
    return f"{assets_dir.name}/{name}"


def process_chunk(client, file_id: str, offset: int, table_format: str,
                  assets_dir: Path, with_images: bool):
    signed = client.files.get_signed_url(file_id=file_id, expiry=24, timeout_ms=120_000)
    response = client.ocr.process(
        model="mistral-ocr-latest",
        document={"type": "document_url", "document_url": signed.url},
        table_format=table_format,
        extract_header=True,
        extract_footer=True,
        include_image_base64=with_images,
        timeout_ms=1_200_000,
    )
    parts = []
    for page in response.pages:
        index = getattr(page, "index", 0)
        page_no = offset + index + 1
        md = clean_markdown(getattr(page, "markdown", "") or "")

        if with_images:
            # OCR 的 markdown 里插图占位形如 ![img-0.jpeg](img-0.jpeg)，替换成本地路径
            for seq, image in enumerate(getattr(page, "images", None) or []):
                rel = save_image(image, assets_dir, page_no, seq)
                if not rel:
                    continue
                img_id = getattr(image, "id", None)
                if img_id and img_id in md:
                    md = md.replace(f"]({img_id})", f"]({rel})")
                else:
                    md = md.rstrip() + f"\n\n![p{page_no}-{seq}]({rel})"
        else:
            md = re.sub(r"!\[[^\]]*\]\([^)]*\)\s*", "", md)

        parts.append(f"<!-- page {page_no} -->\n\n{md}".rstrip())
    return "\n\n".join(parts).strip()


def main():
    p = argparse.ArgumentParser(description="Mistral OCR a PDF into Markdown, chunked and resumable.")
    p.add_argument("pdf", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--chunk-pages", type=int, default=25)
    p.add_argument("--retries", type=int, default=3)
    p.add_argument("--table-format", choices=["markdown", "html"], default="markdown")
    p.add_argument("--no-images", action="store_true", help="丢掉插图，只要文字")
    p.add_argument("--workdir", type=Path, default=Path(".mistral_chunks"))
    p.add_argument("--meta", type=Path, default=Path(".mistral_ocr_uploads.json"))
    args = p.parse_args()

    api_key = os.environ.get("MISTRAL_API_KEY")
    if not api_key:
        raise SystemExit("MISTRAL_API_KEY 没设置。先 source ~/.config/mistral/secret.env")

    src = args.pdf
    with_images = not args.no_images
    chunk_dir = args.workdir / src.stem
    md_dir = chunk_dir / "md"
    md_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = args.out.parent / f"{args.out.stem}.assets"

    chunks = chunk_pdf(src, chunk_dir, args.chunk_pages)
    print(f"{src.name}: 切成 {len(chunks)} 块", flush=True)

    client = Mistral(api_key=api_key)
    cache = read_json(args.meta)

    parts = [f"# {src.stem}", ""]
    for idx, (start, end, chunk) in enumerate(chunks, 1):
        chunk_md = md_dir / f"{chunk.stem}.md"
        if chunk_md.exists() and chunk_md.stat().st_size > 0:
            print(f"[{idx}/{len(chunks)}] 复用已有结果 {chunk_md.name}", flush=True)
            text = chunk_md.read_text(encoding="utf-8")
        else:
            print(f"[{idx}/{len(chunks)}] OCR 第 {start + 1}-{end} 页", flush=True)
            file_id = upload_with_retry(client, chunk, args.meta, cache, args.retries)
            text = process_chunk(client, file_id, start, args.table_format,
                                 assets_dir, with_images)
            chunk_md.write_text(text + "\n", encoding="utf-8")
        parts.append(text.strip())
        parts.append("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(parts).strip() + "\n", encoding="utf-8")
    size_kb = args.out.stat().st_size / 1024
    print(f"写出 {args.out} ({size_kb:.0f} KB)", flush=True)
    if with_images and assets_dir.exists():
        print(f"插图 {len(list(assets_dir.iterdir()))} 张 -> {assets_dir}", flush=True)


if __name__ == "__main__":
    main()
