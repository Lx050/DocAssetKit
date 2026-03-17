"""
REST API for document image asset operations.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from docassetkit.dedup.hasher import PerceptualHasher
from docassetkit.extractors.docx_extractor import DocxImageExtractor
from docassetkit.extractors.pdf_extractor import PdfImageExtractor

router = APIRouter()

ALLOWED_DOCX = {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
ALLOWED_PDF = {"application/pdf"}
UPLOAD_DIR = Path(os.environ.get("DOCASSETKIT_UPLOAD_DIR", "/tmp/docassetkit-uploads"))
ASSET_DIR = Path(os.environ.get("DOCASSETKIT_ASSET_DIR", "/tmp/docassetkit-assets"))

_docx_extractor = DocxImageExtractor()
_pdf_extractor = PdfImageExtractor()
_hasher = PerceptualHasher()


async def _save_upload(file: UploadFile) -> Path:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "upload").suffix
    tmp = tempfile.NamedTemporaryFile(
        dir=str(UPLOAD_DIR), suffix=suffix, delete=False
    )
    content = await file.read()
    tmp.write(content)
    tmp.close()
    return Path(tmp.name)


@router.post("/extract")
async def extract_images(
    file: UploadFile = File(...),
    output_dir: str = Form(""),
):
    """Extract all images from a DOCX or PDF file with position metadata."""
    filename = file.filename or ""
    saved = await _save_upload(file)

    try:
        out = Path(output_dir) if output_dir else ASSET_DIR / saved.stem
        out.mkdir(parents=True, exist_ok=True)

        if filename.lower().endswith(".docx"):
            manifest = _docx_extractor.extract_to_dir(saved, out)
        elif filename.lower().endswith(".pdf"):
            manifest = _pdf_extractor.extract_to_dir(saved, out)
        else:
            raise HTTPException(400, f"Unsupported format: {filename}. Use .docx or .pdf")

        return {
            "status": "ok",
            "source_file": filename,
            "total_images": len(manifest),
            "output_dir": str(out),
            "images": manifest,
        }
    finally:
        try:
            os.unlink(saved)
        except OSError:
            pass


@router.post("/extract-and-hash")
async def extract_and_hash(
    file: UploadFile = File(...),
):
    """Extract images and compute perceptual hashes for deduplication."""
    filename = file.filename or ""
    saved = await _save_upload(file)

    try:
        if filename.lower().endswith(".docx"):
            images = _docx_extractor.extract(saved)
        elif filename.lower().endswith(".pdf"):
            images = _pdf_extractor.extract(saved)
        else:
            raise HTTPException(400, f"Unsupported: {filename}")

        results = []
        for img in images:
            try:
                phash = _hasher.hash_bytes(img.image_data)
            except Exception:
                phash = ""

            results.append({
                **img.to_dict(),
                "phash": phash,
            })

        return {
            "status": "ok",
            "source_file": filename,
            "total_images": len(results),
            "images": results,
        }
    finally:
        try:
            os.unlink(saved)
        except OSError:
            pass


@router.post("/deduplicate")
async def deduplicate_images(
    hashes: str = Form(...),
    threshold: int = Form(5),
):
    """
    Find duplicate groups from a list of perceptual hashes.

    hashes: JSON string of {"id": "phash_hex", ...}
    """
    try:
        hash_map = json.loads(hashes)
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid JSON for hashes")

    hasher = PerceptualHasher(threshold=threshold)
    duplicates = hasher.find_duplicates(hash_map)

    return {
        "status": "ok",
        "total_entries": len(hash_map),
        "duplicate_groups": len(set(frozenset([k] + v) for k, v in duplicates.items())),
        "duplicates": duplicates,
    }
