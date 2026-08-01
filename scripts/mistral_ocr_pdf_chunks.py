#!/usr/bin/env python3
import argparse
import json
import os
import time
from pathlib import Path

import fitz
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


def read_upload_cache(path: Path):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def write_upload_cache(path: Path, cache):
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def upload_with_retry(client, pdf: Path, cache_path: Path, cache, retries: int):
    key = str(pdf.resolve())
    if key in cache:
        return cache[key]
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            print(f"Uploading chunk {pdf.name} (attempt {attempt}/{retries}) ...", flush=True)
            with pdf.open("rb") as fh:
                uploaded = client.files.upload(
                    file=File(fileName=pdf.name, content=fh, content_type="application/pdf"),
                    purpose="ocr",
                    timeout_ms=900_000,
                )
            cache[key] = uploaded.id
            write_upload_cache(cache_path, cache)
            return uploaded.id
        except Exception as exc:
            last_error = exc
            print(f"Upload failed: {exc}", flush=True)
            time.sleep(5 * attempt)
    raise last_error


def clean_markdown(markdown: str):
    drop_prefixes = (
        "更多考研资料",
        "更多免费考研资料",
        "公众号：",
        "公众号:",
    )
    lines = []
    for line in markdown.splitlines():
        stripped = line.strip()
        if any(stripped.startswith(prefix) for prefix in drop_prefixes):
            continue
        if stripped.startswith("![img-"):
            continue
        lines.append(line.rstrip())
    return "\n".join(lines).strip()


def process_chunk(client, file_id: str, offset: int, table_format: str):
    signed = client.files.get_signed_url(file_id=file_id, expiry=24, timeout_ms=120_000)
    response = client.ocr.process(
        model="mistral-ocr-latest",
        document={"type": "document_url", "document_url": signed.url},
        table_format=table_format,
        extract_header=True,
        extract_footer=True,
        include_image_base64=False,
        timeout_ms=1_200_000,
    )
    parts = []
    for page in response.pages:
        index = getattr(page, "index", 0)
        markdown = clean_markdown(getattr(page, "markdown", "") or "")
        parts.append(f"\n<!-- page: {offset + index + 1} -->\n\n{markdown}".rstrip())
    return "\n\n".join(parts).strip()


def main():
    parser = argparse.ArgumentParser(description="Run Mistral OCR on a PDF in smaller page chunks.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--chunk-pages", type=int, default=25)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--table-format", choices=["markdown", "html"], default="markdown")
    parser.add_argument("--workdir", type=Path, default=Path(".mistral_chunks"))
    parser.add_argument("--meta", type=Path, default=Path(".mistral_ocr_uploads.json"))
    args = parser.parse_args()

    api_key = os.environ.get("MISTRAL_API_KEY")
    if not api_key:
        raise SystemExit("MISTRAL_API_KEY is not set")

    src = args.pdf
    chunk_dir = args.workdir / src.stem
    chunk_dir.mkdir(parents=True, exist_ok=True)
    md_dir = chunk_dir / "md"
    md_dir.mkdir(exist_ok=True)

    chunks = chunk_pdf(src, chunk_dir, args.chunk_pages)
    print(f"{src.name}: {len(chunks)} chunks", flush=True)

    client = Mistral(api_key=api_key)
    cache = read_upload_cache(args.meta)

    final_parts = [f"# {src.stem}", ""]
    for idx, (start, end, chunk) in enumerate(chunks, 1):
        chunk_md = md_dir / f"{chunk.stem}.md"
        if chunk_md.exists() and chunk_md.stat().st_size > 0:
            print(f"[{idx}/{len(chunks)}] Reusing OCR {chunk_md.name}", flush=True)
            text = chunk_md.read_text(encoding="utf-8")
        else:
            print(f"[{idx}/{len(chunks)}] OCR original pages {start + 1}-{end}", flush=True)
            file_id = upload_with_retry(client, chunk, args.meta, cache, args.retries)
            text = process_chunk(client, file_id, start, args.table_format)
            chunk_md.write_text(text + "\n", encoding="utf-8")
        final_parts.append(text.strip())
        final_parts.append("")

    args.out.write_text("\n".join(final_parts).strip() + "\n", encoding="utf-8")
    print(f"Wrote {args.out}", flush=True)


if __name__ == "__main__":
    main()
