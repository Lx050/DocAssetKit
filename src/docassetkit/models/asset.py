"""Core data models for document image assets."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass
class AssetSource:
    """Tracks where an image was extracted from."""

    source_document: str
    source_section: str = ""
    source_context: str = ""
    resolution: tuple[int, int] = (0, 0)
    dpi: int = 0
    file_size_bytes: int = 0
    extracted_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_document": self.source_document,
            "source_section": self.source_section,
            "source_context": self.source_context,
            "resolution": list(self.resolution),
            "dpi": self.dpi,
            "file_size_bytes": self.file_size_bytes,
            "extracted_at": self.extracted_at.isoformat(),
        }


@dataclass
class ImageAsset:
    """A unique image asset with metadata, tags, and source tracking."""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    phash: str = ""
    file_path: str = ""
    format: str = ""
    resolution: tuple[int, int] = (0, 0)
    dpi: int = 0
    file_size_bytes: int = 0
    category: str = ""
    tags: list[str] = field(default_factory=list)
    ocr_text: str = ""
    confidence: float = 0.0
    sources: list[AssetSource] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    @property
    def best_source(self) -> AssetSource | None:
        """Return the highest-quality source (by DPI, then file size)."""
        if not self.sources:
            return None
        return max(self.sources, key=lambda s: (s.dpi, s.file_size_bytes))

    def add_source(self, source: AssetSource) -> None:
        self.sources.append(source)
        best = self.best_source
        if best and (best.dpi > self.dpi or best.file_size_bytes > self.file_size_bytes):
            self.dpi = best.dpi
            self.resolution = best.resolution
            self.file_size_bytes = best.file_size_bytes
        self.updated_at = datetime.now()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "phash": self.phash,
            "file_path": self.file_path,
            "format": self.format,
            "resolution": list(self.resolution),
            "dpi": self.dpi,
            "file_size_bytes": self.file_size_bytes,
            "category": self.category,
            "tags": self.tags,
            "ocr_text": self.ocr_text,
            "confidence": self.confidence,
            "sources": [s.to_dict() for s in self.sources],
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
