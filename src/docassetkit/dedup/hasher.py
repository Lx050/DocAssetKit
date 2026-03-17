"""
Perceptual hashing for image deduplication.

Supports multiple hash algorithms and configurable similarity thresholds.
Uses Pillow for image processing (no heavy ML dependencies).
"""

from __future__ import annotations

import logging
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

logger = logging.getLogger("docassetkit.dedup")


def _color_hash(img: Image.Image, hash_size: int = 8) -> int:
    """Color-aware hash: hash each RGB channel separately, concatenate 3x hash_size^2 bits."""
    bits = 0
    for channel in range(3):
        ch = img.split()[channel].resize((hash_size, hash_size), Image.LANCZOS)
        pixels = list(ch.getdata())
        avg = sum(pixels) / len(pixels)
        for px in pixels:
            bits = (bits << 1) | (1 if px >= avg else 0)
    return bits


def _avg_hash(img: Image.Image, hash_size: int = 8) -> int:
    """Average hash: resize, grayscale, compare each pixel to mean."""
    img = img.convert("L").resize((hash_size, hash_size), Image.LANCZOS)
    pixels = list(img.getdata())
    avg = sum(pixels) / len(pixels)
    bits = 0
    for px in pixels:
        bits = (bits << 1) | (1 if px >= avg else 0)
    return bits


def _dhash(img: Image.Image, hash_size: int = 8) -> int:
    """Difference hash: compare adjacent pixels horizontally."""
    img = img.convert("L").resize((hash_size + 1, hash_size), Image.LANCZOS)
    pixels = list(img.getdata())
    w = hash_size + 1
    bits = 0
    for y in range(hash_size):
        for x in range(hash_size):
            left = pixels[y * w + x]
            right = pixels[y * w + x + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def _phash(img: Image.Image, hash_size: int = 8) -> int:
    """Perceptual hash using DCT-like approach via downscaling."""
    highfreq_factor = 4
    img_size = hash_size * highfreq_factor
    img = img.convert("L").resize((img_size, img_size), Image.LANCZOS)
    pixels = list(img.getdata())

    # Simple DCT approximation: use average of blocks
    block_w = highfreq_factor
    blocks = []
    for by in range(hash_size):
        for bx in range(hash_size):
            total = 0
            for dy in range(block_w):
                for dx in range(block_w):
                    idx = (by * block_w + dy) * img_size + (bx * block_w + dx)
                    total += pixels[idx]
            blocks.append(total / (block_w * block_w))

    median = sorted(blocks)[len(blocks) // 2]
    bits = 0
    for val in blocks:
        bits = (bits << 1) | (1 if val > median else 0)
    return bits


def _hamming_distance(hash1: int, hash2: int) -> int:
    """Count differing bits between two hashes."""
    return bin(hash1 ^ hash2).count("1")


_HASH_FUNCTIONS = {
    "ahash": _avg_hash,
    "dhash": _dhash,
    "phash": _phash,
    "chash": _color_hash,
}


class PerceptualHasher:
    """
    Perceptual image hashing for near-duplicate detection.

    Args:
        algorithm: Hash algorithm - "chash" (color-aware, default), "phash", "dhash", or "ahash"
        hash_size: Hash grid size (default 8; chash produces 3*hash_size^2 = 192 bits)
        threshold: Maximum Hamming distance to consider as duplicate (default 45 for chash 192-bit)
    """

    def __init__(
        self,
        algorithm: str = "chash",
        hash_size: int = 8,
        threshold: int = 45,
    ):
        if algorithm not in _HASH_FUNCTIONS:
            raise ValueError(f"Unknown algorithm: {algorithm}. Use: {list(_HASH_FUNCTIONS)}")
        self.algorithm = algorithm
        self.hash_size = hash_size
        self.threshold = threshold
        self._hash_fn = _HASH_FUNCTIONS[algorithm]

    def hash_bytes(self, image_data: bytes) -> str:
        """Compute perceptual hash from raw image bytes. Returns hex string."""
        img = Image.open(BytesIO(image_data)).convert("RGB")
        h = self._hash_fn(img, self.hash_size)
        if self.algorithm == "chash":
            # 3 channels * hash_size^2 bits
            hex_len = (3 * self.hash_size * self.hash_size + 3) // 4
        else:
            hex_len = (self.hash_size * self.hash_size + 3) // 4
        return format(h, f"0{hex_len}x")

    def hash_file(self, image_path: str | Path) -> str:
        """Compute perceptual hash from image file. Returns hex string."""
        return self.hash_bytes(Path(image_path).read_bytes())

    def distance(self, hash1: str, hash2: str) -> int:
        """Hamming distance between two hex hash strings."""
        return _hamming_distance(int(hash1, 16), int(hash2, 16))

    def is_duplicate(self, hash1: str, hash2: str) -> bool:
        """Check if two hashes represent near-duplicate images."""
        return self.distance(hash1, hash2) <= self.threshold

    def find_duplicates(
        self, hash_map: dict[str, str]
    ) -> dict[str, list[str]]:
        """
        Find all duplicate groups from a mapping of {id: hash_hex}.

        Returns: {id: [list of duplicate ids]}
        """
        items = list(hash_map.items())
        duplicates: dict[str, list[str]] = {}

        for i, (id_a, hash_a) in enumerate(items):
            for id_b, hash_b in items[i + 1 :]:
                if self.is_duplicate(hash_a, hash_b):
                    duplicates.setdefault(id_a, []).append(id_b)
                    duplicates.setdefault(id_b, []).append(id_a)

        return duplicates

    def deduplicate(
        self, images: list[dict[str, Any]], key_field: str = "md5"
    ) -> list[list[dict[str, Any]]]:
        """
        Group images into duplicate clusters.

        Args:
            images: List of dicts, each must have 'image_data' (bytes) or 'file_path'
            key_field: Field to use as unique identifier

        Returns: List of clusters (each cluster = list of duplicate images)
        """
        hash_map: dict[int, tuple[str, dict]] = {}

        for idx, img in enumerate(images):
            if "image_data" in img:
                h = self.hash_bytes(img["image_data"])
            elif "file_path" in img:
                h = self.hash_file(img["file_path"])
            else:
                continue
            hash_map[idx] = (h, img)

        # Build clusters via union-find
        parent = list(range(len(images)))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        indices = list(hash_map.keys())
        for i, idx_a in enumerate(indices):
            hash_a = hash_map[idx_a][0]
            for idx_b in indices[i + 1 :]:
                hash_b = hash_map[idx_b][0]
                if self.is_duplicate(hash_a, hash_b):
                    union(idx_a, idx_b)

        clusters_map: dict[int, list[dict]] = {}
        for idx in indices:
            root = find(idx)
            clusters_map.setdefault(root, []).append(hash_map[idx][1])

        return [cluster for cluster in clusters_map.values() if len(cluster) > 1]
