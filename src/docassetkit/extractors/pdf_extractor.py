"""
Extract embedded images from PDF files with position metadata.

Uses PyMuPDF (fitz) for extraction. Falls back gracefully if not installed.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

from docassetkit.extractors.docx_extractor import ExtractedImage

logger = logging.getLogger("docassetkit.extractors.pdf")


class PdfImageExtractor:
    """Extract all embedded images from a PDF file with page/position metadata."""

    def extract(self, pdf_path: str | Path) -> list[ExtractedImage]:
        pdf_path = Path(pdf_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

        try:
            import fitz  # PyMuPDF
        except ImportError:
            raise ImportError(
                "PyMuPDF (fitz) is required for PDF extraction. "
                "Install with: pip install 'docassetkit[pdf]'"
            )

        doc = fitz.open(str(pdf_path))
        results: list[ExtractedImage] = []
        image_index = 0

        try:
            for page_num in range(len(doc)):
                page = doc[page_num]
                page_text = page.get_text("text")[:500]
                images = page.get_images(full=True)

                for img_info in images:
                    xref = img_info[0]
                    try:
                        base_image = doc.extract_image(xref)
                    except Exception:
                        continue

                    image_data = base_image.get("image", b"")
                    if len(image_data) < 100:
                        continue

                    ext = base_image.get("ext", "png")
                    filename = f"{image_index:04d}_page{page_num + 1}.{ext}"
                    md5 = hashlib.md5(image_data).hexdigest()

                    results.append(
                        ExtractedImage(
                            image_data=image_data,
                            filename=filename,
                            format=ext.upper(),
                            section_title=f"Page {page_num + 1}",
                            surrounding_text=page_text,
                            source_document=pdf_path.name,
                            position_index=image_index,
                        )
                    )
                    image_index += 1
        finally:
            doc.close()

        logger.info("Extracted %d images from %s", len(results), pdf_path.name)
        return results

    def extract_to_dir(
        self, pdf_path: str | Path, output_dir: str | Path
    ) -> list[dict[str, Any]]:
        images = self.extract(pdf_path)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        manifest = []
        for img in images:
            saved_path = img.save_to(output_dir)
            entry = img.to_dict()
            entry["saved_path"] = str(saved_path)
            manifest.append(entry)

        return manifest
