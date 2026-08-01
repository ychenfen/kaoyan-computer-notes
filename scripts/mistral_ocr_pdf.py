#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path

from mistralai import Mistral
from mistralai.models.file import File


def page_markdown(page):
    index = getattr(page, "index", None)
    markdown = getattr(page, "markdown", "") or ""
    images = getattr(page, "images", None) or []
    if images:
        image_blocks = []
        for image in images:
            image_id = getattr(image, "id", None) or "image"
            image_base64 = getattr(image, "image_base64", None)
            if image_base64:
                image_blocks.append(f"![{image_id}]({image_base64})")
        if image_blocks:
            markdown = markdown.rstrip() + "\n\n" + "\n\n".join(image_blocks)
    if index is None:
        return markdown.strip()
    return f"\n<!-- page: {index + 1} -->\n\n{markdown.strip()}"


def main():
    parser = argparse.ArgumentParser(description="Run Mistral OCR on a local PDF and write Markdown.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pages", default=None, help="Comma-separated zero-based page indexes, e.g. 0,1,9")
    parser.add_argument("--table-format", choices=["markdown", "html"], default="markdown")
    parser.add_argument("--include-images", action="store_true", help="Include OCR-extracted images as base64 Markdown images.")
    parser.add_argument("--meta", type=Path, default=Path(".mistral_ocr_uploads.json"))
    args = parser.parse_args()

    api_key = os.environ.get("MISTRAL_API_KEY")
    if not api_key:
        raise SystemExit("MISTRAL_API_KEY is not set")

    pdf = args.pdf
    client = Mistral(api_key=api_key)

    uploads = {}
    if args.meta.exists():
        uploads = json.loads(args.meta.read_text(encoding="utf-8"))

    key = str(pdf.resolve())
    file_id = uploads.get(key)
    if not file_id:
        print(f"Uploading {pdf.name} ...", flush=True)
        with pdf.open("rb") as fh:
            uploaded = client.files.upload(
                file=File(fileName=pdf.name, content=fh, content_type="application/pdf"),
                purpose="ocr",
                timeout_ms=600_000,
            )
        file_id = uploaded.id
        uploads[key] = file_id
        args.meta.write_text(json.dumps(uploads, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Uploaded file id: {file_id}", flush=True)
    else:
        print(f"Reusing uploaded file id: {file_id}", flush=True)

    signed = client.files.get_signed_url(file_id=file_id, expiry=24, timeout_ms=120_000)
    pages = None
    if args.pages:
        pages = [int(x.strip()) for x in args.pages.split(",") if x.strip()]
        print(f"OCR pages: {pages}", flush=True)
    else:
        print("OCR all pages ...", flush=True)

    response = client.ocr.process(
        model="mistral-ocr-latest",
        document={"type": "document_url", "document_url": signed.url},
        pages=pages,
        table_format=args.table_format,
        extract_header=True,
        extract_footer=True,
        include_image_base64=args.include_images,
        timeout_ms=1_200_000,
    )

    chunks = [f"# {pdf.stem}", ""]
    for page in response.pages:
        chunks.append(page_markdown(page))
        chunks.append("")
    args.out.write_text("\n".join(chunks).strip() + "\n", encoding="utf-8")

    usage = getattr(response, "usage_info", None)
    if usage:
        print("Usage:", usage, flush=True)
    print(f"Wrote {args.out}", flush=True)


if __name__ == "__main__":
    main()
