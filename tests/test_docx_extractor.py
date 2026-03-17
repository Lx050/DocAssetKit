"""Tests for DOCX image extraction."""

import struct
import zipfile
from io import BytesIO
from pathlib import Path

import pytest

from docassetkit.extractors.docx_extractor import DocxImageExtractor


def _make_png_bytes(width: int = 10, height: int = 10) -> bytes:
    """Create a valid PNG file with varied pixel data (>100 bytes)."""

    def _chunk(chunk_type: bytes, data: bytes) -> bytes:
        import zlib

        c = chunk_type + data
        crc = struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
        return struct.pack(">I", len(data)) + c + crc

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    import zlib

    raw_data = b""
    for y in range(height):
        raw_data += b"\x00"
        for x in range(width):
            r = (x * 37 + y * 71) % 256
            g = (x * 53 + y * 29) % 256
            b = (x * 97 + y * 13) % 256
            raw_data += bytes([r, g, b])
    idat = zlib.compress(raw_data)
    return sig + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _make_docx_with_images(tmp_path: Path, num_images: int = 2) -> Path:
    """Create a test DOCX with embedded images and headings."""
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
    RELS = "http://schemas.openxmlformats.org/package/2006/relationships"

    # Build relationships
    rels_xml = f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{RELS}">'
    for i in range(num_images):
        rels_xml += f'<Relationship Id="rId{i+10}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image{i+1}.png"/>'
    rels_xml += "</Relationships>"

    # Build document.xml with headings and images
    doc_xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{W}" xmlns:r="{R}" xmlns:wp="{WP}" xmlns:a="{A}" xmlns:pic="{PIC}"><w:body>'

    # Add a heading
    doc_xml += f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Test Section</w:t></w:r></w:p>'

    # Add text paragraph
    doc_xml += f'<w:p><w:r><w:t>This is context text near the images.</w:t></w:r></w:p>'

    # Add paragraphs with images
    for i in range(num_images):
        doc_xml += f'<w:p><w:r><w:drawing><wp:inline><a:graphic><a:graphicData><pic:pic><pic:blipFill><a:blip r:embed="rId{i+10}"/></pic:blipFill></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'

    doc_xml += "</w:body></w:document>"

    docx_path = tmp_path / "test_with_images.docx"
    with zipfile.ZipFile(str(docx_path), "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("word/_rels/document.xml.rels", rels_xml)
        for i in range(num_images):
            zf.writestr(f"word/media/image{i+1}.png", _make_png_bytes())

    return docx_path


class TestDocxImageExtractor:
    def test_extract_images(self, tmp_path: Path):
        docx = _make_docx_with_images(tmp_path, num_images=3)
        extractor = DocxImageExtractor()
        images = extractor.extract(docx)

        assert len(images) == 3
        for img in images:
            assert img.format == "PNG"
            assert img.source_document == "test_with_images.docx"
            assert img.file_size > 0

    def test_section_tracking(self, tmp_path: Path):
        docx = _make_docx_with_images(tmp_path, num_images=1)
        extractor = DocxImageExtractor()
        images = extractor.extract(docx)

        assert len(images) == 1
        assert images[0].section_title == "Test Section"

    def test_surrounding_text(self, tmp_path: Path):
        docx = _make_docx_with_images(tmp_path, num_images=1)
        extractor = DocxImageExtractor()
        images = extractor.extract(docx)

        assert "context text" in images[0].surrounding_text

    def test_extract_to_dir(self, tmp_path: Path):
        docx = _make_docx_with_images(tmp_path, num_images=2)
        out_dir = tmp_path / "output"
        extractor = DocxImageExtractor()
        manifest = extractor.extract_to_dir(docx, out_dir)

        assert len(manifest) == 2
        for entry in manifest:
            assert Path(entry["saved_path"]).exists()

    def test_file_not_found(self):
        extractor = DocxImageExtractor()
        with pytest.raises(FileNotFoundError):
            extractor.extract("/nonexistent/file.docx")

    def test_invalid_docx(self, tmp_path: Path):
        bad = tmp_path / "bad.docx"
        bad.write_text("not a zip")
        extractor = DocxImageExtractor()
        with pytest.raises(ValueError):
            extractor.extract(bad)

    def test_asset_source_creation(self, tmp_path: Path):
        docx = _make_docx_with_images(tmp_path, num_images=1)
        extractor = DocxImageExtractor()
        images = extractor.extract(docx)
        source = images[0].to_asset_source()

        assert source.source_document == "test_with_images.docx"
        assert source.source_section == "Test Section"
