"""
DocAssetKit - Intelligent document image asset extraction, classification, and deduplication.

Extract embedded images from DOCX/PDF documents, auto-classify with VLM,
and deduplicate with perceptual hashing.
"""

__version__ = "0.1.0"

from docassetkit.extractors.docx_extractor import DocxImageExtractor
from docassetkit.extractors.pdf_extractor import PdfImageExtractor
from docassetkit.dedup.hasher import PerceptualHasher
from docassetkit.models.asset import ImageAsset, AssetSource

__all__ = [
    "DocxImageExtractor",
    "PdfImageExtractor",
    "PerceptualHasher",
    "ImageAsset",
    "AssetSource",
]
