"""Tests for data models."""

from docassetkit.models.asset import AssetSource, ImageAsset


class TestImageAsset:
    def test_create(self):
        asset = ImageAsset(phash="abc123", category="certificate")
        assert asset.phash == "abc123"
        assert asset.category == "certificate"
        assert asset.id  # auto-generated

    def test_best_source(self):
        asset = ImageAsset()
        asset.add_source(AssetSource(
            source_document="a.docx", dpi=96, file_size_bytes=1000
        ))
        asset.add_source(AssetSource(
            source_document="b.docx", dpi=300, file_size_bytes=5000
        ))
        best = asset.best_source
        assert best.source_document == "b.docx"
        assert best.dpi == 300

    def test_to_dict(self):
        asset = ImageAsset(category="photo", tags=["lab", "equipment"])
        d = asset.to_dict()
        assert d["category"] == "photo"
        assert "lab" in d["tags"]
        assert "id" in d
