"""
Extract embedded images from DOCX files with position metadata.

Uses zipfile + lxml directly (zero external dependencies beyond lxml).
Tracks which section/heading each image belongs to.
"""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

from lxml import etree

from docassetkit.models.asset import AssetSource

logger = logging.getLogger("docassetkit.extractors.docx")

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"
_RELS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_VML_NS = "urn:schemas-microsoft-com:vml"

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".tif", ".emf", ".wmf"}

_CN_NUM = "零一二三四五六七八九十百千万"
_HEADING_PATTERNS: list[tuple[re.Pattern, int]] = [
    (re.compile(rf"^第[{_CN_NUM}\d]+[章篇部]"), 1),
    (re.compile(rf"^[{_CN_NUM}]+[、.]"), 1),
    (re.compile(r"^\d+[.、．](?!\d)"), 2),
    (re.compile(r"^\d+[.．]\d+"), 2),
    (re.compile(rf"^[（(][{_CN_NUM}]+[)）]"), 2),
    (re.compile(r"^[①②③④⑤⑥⑦⑧⑨⑩]"), 3),
]


def _get_text(p_elem: etree._Element) -> str:
    return "".join(t.text or "" for t in p_elem.iter(f"{{{_W_NS}}}t"))


def _get_style(p_elem: etree._Element) -> str | None:
    ppr = p_elem.find(f"{{{_W_NS}}}pPr")
    if ppr is None:
        return None
    ps = ppr.find(f"{{{_W_NS}}}pStyle")
    return ps.get(f"{{{_W_NS}}}val") if ps is not None else None


def _heading_level(style: str | None, text: str) -> int | None:
    if style:
        m = re.match(r"[Hh]eading\s*(\d)", style)
        if m:
            return min(int(m.group(1)), 6)
        m = re.match(r"标题\s*(\d)", style)
        if m:
            return min(int(m.group(1)), 6)
    stripped = text.strip()
    for pat, lvl in _HEADING_PATTERNS:
        if pat.match(stripped):
            return lvl
    return None


def _build_rel_map(zf: zipfile.ZipFile) -> dict[str, str]:
    """Build relationship ID -> target path mapping from word/_rels/document.xml.rels."""
    rels_path = "word/_rels/document.xml.rels"
    if rels_path not in zf.namelist():
        return {}
    rels_xml = zf.read(rels_path)
    root = etree.fromstring(rels_xml)
    mapping = {}
    for rel in root.iter(f"{{{_RELS_NS}}}Relationship"):
        rid = rel.get("Id", "")
        target = rel.get("Target", "")
        if rid and target:
            if not target.startswith("/"):
                target = f"word/{target}"
            else:
                target = target.lstrip("/")
            mapping[rid] = target
    return mapping


def _extract_rids_from_paragraph(p_elem: etree._Element) -> list[str]:
    """Extract all image relationship IDs from a paragraph's drawing/pict elements."""
    rids = []
    for drawing in p_elem.iter(f"{{{_W_NS}}}drawing"):
        for blip in drawing.iter(f"{{{_A_NS}}}blip"):
            embed = blip.get(f"{{{_R_NS}}}embed")
            if embed:
                rids.append(embed)
    for pict in p_elem.iter(f"{{{_W_NS}}}pict"):
        for imagedata in pict.iter(f"{{{_VML_NS}}}imagedata"):
            rid = imagedata.get(f"{{{_R_NS}}}id")
            if rid:
                rids.append(rid)
    return rids


class ExtractedImage:
    """An image extracted from a document with full context metadata."""

    def __init__(
        self,
        image_data: bytes,
        filename: str,
        format: str,
        section_title: str,
        surrounding_text: str,
        source_document: str,
        position_index: int,
    ):
        self.image_data = image_data
        self.filename = filename
        self.format = format
        self.section_title = section_title
        self.surrounding_text = surrounding_text
        self.source_document = source_document
        self.position_index = position_index
        self.md5 = hashlib.md5(image_data).hexdigest()
        self.file_size = len(image_data)

    def save_to(self, output_dir: Path) -> Path:
        output_dir.mkdir(parents=True, exist_ok=True)
        out_path = output_dir / self.filename
        if out_path.exists():
            stem = out_path.stem
            suffix = out_path.suffix
            out_path = output_dir / f"{stem}_{self.md5[:8]}{suffix}"
        out_path.write_bytes(self.image_data)
        return out_path

    def to_asset_source(self) -> AssetSource:
        return AssetSource(
            source_document=self.source_document,
            source_section=self.section_title,
            source_context=self.surrounding_text[:500],
            file_size_bytes=self.file_size,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "filename": self.filename,
            "format": self.format,
            "section_title": self.section_title,
            "surrounding_text": self.surrounding_text[:200],
            "source_document": self.source_document,
            "position_index": self.position_index,
            "md5": self.md5,
            "file_size": self.file_size,
        }


class DocxImageExtractor:
    """Extract all embedded images from a DOCX file with section/position metadata."""

    def extract(self, docx_path: str | Path) -> list[ExtractedImage]:
        docx_path = Path(docx_path)
        if not docx_path.exists():
            raise FileNotFoundError(f"DOCX not found: {docx_path}")

        try:
            zf = zipfile.ZipFile(str(docx_path), "r")
        except zipfile.BadZipFile:
            raise ValueError(f"Invalid DOCX (not a valid ZIP): {docx_path}")

        try:
            return self._extract_from_zip(zf, docx_path.name)
        finally:
            zf.close()

    def _extract_from_zip(
        self, zf: zipfile.ZipFile, doc_name: str
    ) -> list[ExtractedImage]:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("Invalid DOCX: no word/document.xml")

        rel_map = _build_rel_map(zf)
        doc_xml = zf.read("word/document.xml")
        root = etree.fromstring(doc_xml)
        body = root.find(f"{{{_W_NS}}}body")
        if body is None:
            return []

        results: list[ExtractedImage] = []
        current_heading = ""
        recent_texts: list[str] = []
        image_index = 0

        for element in body:
            tag = element.tag.split("}")[-1] if "}" in element.tag else element.tag

            if tag == "p":
                text = _get_text(element).strip()
                style = _get_style(element)
                level = _heading_level(style, text)

                if level is not None and text:
                    current_heading = text
                    recent_texts = []
                elif text:
                    recent_texts.append(text)
                    if len(recent_texts) > 3:
                        recent_texts = recent_texts[-3:]

                rids = _extract_rids_from_paragraph(element)
                for rid in rids:
                    zip_path = rel_map.get(rid, "")
                    if not zip_path or zip_path not in zf.namelist():
                        continue
                    ext = Path(zip_path).suffix.lower()
                    if ext not in _IMAGE_EXTS:
                        continue

                    image_data = zf.read(zip_path)
                    if len(image_data) < 100:
                        continue

                    orig_name = Path(zip_path).name
                    safe_name = f"{image_index:04d}_{orig_name}"
                    context = " | ".join(recent_texts[-2:]) if recent_texts else ""

                    results.append(
                        ExtractedImage(
                            image_data=image_data,
                            filename=safe_name,
                            format=ext.lstrip(".").upper(),
                            section_title=current_heading,
                            surrounding_text=context,
                            source_document=doc_name,
                            position_index=image_index,
                        )
                    )
                    image_index += 1

        logger.info(
            "Extracted %d images from %s", len(results), doc_name
        )
        return results

    def extract_to_dir(
        self, docx_path: str | Path, output_dir: str | Path
    ) -> list[dict[str, Any]]:
        """Extract all images and save to output directory. Returns metadata list."""
        images = self.extract(docx_path)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        manifest = []
        for img in images:
            saved_path = img.save_to(output_dir)
            entry = img.to_dict()
            entry["saved_path"] = str(saved_path)
            manifest.append(entry)

        return manifest
