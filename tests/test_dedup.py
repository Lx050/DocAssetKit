"""Tests for perceptual hashing and deduplication."""

import random
from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from docassetkit.dedup.hasher import PerceptualHasher


def _make_patterned_image(pattern: str = "stripes_h", size: int = 64) -> bytes:
    """Create images with distinct visual patterns for hash testing."""
    img = Image.new("RGB", (size, size), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    if pattern == "stripes_h":
        for y in range(0, size, 8):
            draw.rectangle([0, y, size, y + 4], fill=(200, 50, 50))
    elif pattern == "stripes_v":
        for x in range(0, size, 8):
            draw.rectangle([x, 0, x + 4, size], fill=(50, 50, 200))
    elif pattern == "checker":
        for y in range(0, size, 16):
            for x in range(0, size, 16):
                if (x // 16 + y // 16) % 2 == 0:
                    draw.rectangle([x, y, x + 16, y + 16], fill=(0, 0, 0))
    elif pattern == "diagonal":
        for i in range(0, size * 2, 8):
            draw.line([(i, 0), (i - size, size)], fill=(0, 150, 0), width=3)
    elif pattern == "circle":
        draw.ellipse([8, 8, size - 8, size - 8], fill=(100, 0, 200))
    elif pattern == "gradient":
        for x in range(size):
            r = int(255 * x / size)
            draw.line([(x, 0), (x, size)], fill=(r, 0, 255 - r))

    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _add_noise(base_data: bytes, noise: int = 10) -> bytes:
    """Add slight noise to an image (simulates re-save degradation)."""
    random.seed(42)
    img = Image.open(BytesIO(base_data))
    pixels = img.load()
    w, h = img.size
    for y in range(h):
        for x in range(w):
            r, g, b = pixels[x, y]
            r = max(0, min(255, r + random.randint(-noise, noise)))
            g = max(0, min(255, g + random.randint(-noise, noise)))
            b = max(0, min(255, b + random.randint(-noise, noise)))
            pixels[x, y] = (r, g, b)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestPerceptualHasher:
    def test_same_image_same_hash(self):
        hasher = PerceptualHasher()
        data = _make_patterned_image("stripes_h")
        h1 = hasher.hash_bytes(data)
        h2 = hasher.hash_bytes(data)
        assert h1 == h2

    def test_different_patterns_different_hash(self):
        hasher = PerceptualHasher()
        h_stripes = hasher.hash_bytes(_make_patterned_image("stripes_h"))
        h_checker = hasher.hash_bytes(_make_patterned_image("checker"))
        h_circle = hasher.hash_bytes(_make_patterned_image("circle"))
        assert not hasher.is_duplicate(h_stripes, h_checker)
        assert not hasher.is_duplicate(h_stripes, h_circle)

    def test_similar_images_detected(self):
        # chash 192-bit: noise=5 ~ distance 28, threshold 45 covers it
        hasher = PerceptualHasher(threshold=45)
        base = _make_patterned_image("stripes_h")
        h_orig = hasher.hash_bytes(base)
        h_noisy = hasher.hash_bytes(_add_noise(base, noise=5))
        assert hasher.is_duplicate(h_orig, h_noisy)

    def test_not_duplicate(self):
        # Different patterns: distance ~88-96, well above threshold 45
        hasher = PerceptualHasher(threshold=45)
        h1 = hasher.hash_bytes(_make_patterned_image("stripes_h"))
        h2 = hasher.hash_bytes(_make_patterned_image("checker"))
        assert not hasher.is_duplicate(h1, h2)

    def test_find_duplicates(self):
        hasher = PerceptualHasher(threshold=45)
        base = _make_patterned_image("stripes_h")
        hash_map = {
            "a": hasher.hash_bytes(base),
            "b": hasher.hash_bytes(_add_noise(base, noise=3)),
            "c": hasher.hash_bytes(_make_patterned_image("checker")),
        }
        dups = hasher.find_duplicates(hash_map)
        assert "a" in dups and "b" in dups["a"]
        assert "c" not in dups.get("a", [])

    def test_all_algorithms(self):
        for algo in ("phash", "dhash", "ahash", "chash"):
            hasher = PerceptualHasher(algorithm=algo)
            h = hasher.hash_bytes(_make_patterned_image("gradient"))
            assert isinstance(h, str)
            assert len(h) > 0

    def test_invalid_algorithm(self):
        with pytest.raises(ValueError):
            PerceptualHasher(algorithm="invalid")

    def test_jpeg_compression_resilience(self):
        """JPEG compression of same image should still match (distance ~29-40)."""
        hasher = PerceptualHasher(threshold=45)
        img = Image.open(BytesIO(_make_patterned_image("gradient")))

        buf_png = BytesIO()
        img.save(buf_png, format="PNG")

        buf_jpg = BytesIO()
        img.save(buf_jpg, format="JPEG", quality=50)

        h_png = hasher.hash_bytes(buf_png.getvalue())
        h_jpg = hasher.hash_bytes(buf_jpg.getvalue())
        assert hasher.is_duplicate(h_png, h_jpg)
