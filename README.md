# DocAssetKit

Intelligent document image asset extraction, classification, and deduplication.

Extract embedded images from DOCX/PDF documents, auto-classify with Vision Language Models, and deduplicate with perceptual hashing.

## The Problem

Documents (Word, PDF) contain embedded images -- certificates, photos, charts, diagrams -- that are invisible to text-based search and RAG systems. These images are locked inside documents with no metadata, no tags, no organization.

DocAssetKit extracts these images, tracks which section they came from, classifies them using VLMs, and deduplicates across multiple documents using perceptual hashing.

## Features

- **Image Extraction**: Extract all embedded images from DOCX and PDF with position metadata (section title, surrounding text)
- **Perceptual Deduplication**: Find near-duplicate images across documents using PHash/DHash/AHash algorithms
- **VLM Classification**: Auto-classify images (certificate, photo, chart, etc.) and generate semantic tags using any OpenAI-compatible VLM
- **Quality Tracking**: Track all sources of each image and keep the highest-resolution version
- **REST API**: FastAPI service with endpoints for extraction, hashing, and deduplication
- **Zero Heavy Dependencies**: Core extraction uses only `zipfile + lxml` (for DOCX) and `Pillow` (for hashing)

## Install

```bash
# Core (DOCX extraction + dedup)
pip install docassetkit

# With PDF support
pip install "docassetkit[pdf]"

# With FastAPI service
pip install "docassetkit[service]"

# Everything
pip install "docassetkit[all]"
```

## Quick Start

### Extract Images from DOCX

```python
from docassetkit import DocxImageExtractor

extractor = DocxImageExtractor()
images = extractor.extract("tender-document.docx")

for img in images:
    print(f"[{img.section_title}] {img.filename} ({img.format}, {img.file_size} bytes)")
    print(f"  Context: {img.surrounding_text[:100]}")
    img.save_to("./extracted-images/")
```

### Deduplicate Images

```python
from docassetkit import PerceptualHasher

hasher = PerceptualHasher(algorithm="phash", threshold=5)

# Hash images
hash_a = hasher.hash_bytes(image_data_a)
hash_b = hasher.hash_bytes(image_data_b)

# Check similarity
if hasher.is_duplicate(hash_a, hash_b):
    print("Near-duplicate detected!")
    print(f"Hamming distance: {hasher.distance(hash_a, hash_b)}")
```

### Classify with VLM

```python
from docassetkit.classifiers import VLMClassifier

classifier = VLMClassifier(
    api_base="http://localhost:11434/v1",  # Ollama
    model="qwen2.5-vl:7b",
)

result = classifier.classify_bytes(
    image_data,
    source_document="tender.docx",
    section_title="Qualification Certificates",
)
print(result)
# {"category": "资质证书", "tags": ["ISO9001", "质量管理体系"], "ocr_text": "...", "confidence": 0.95}
```

### Run as Service

```bash
# With uvicorn
pip install "docassetkit[service]"
uvicorn docassetkit.service.app:app --port 8300

# With Docker
docker build -t docassetkit .
docker run -p 8300:8300 docassetkit
```

API endpoints:
- `POST /api/v1/assets/extract` -- Extract images from DOCX/PDF
- `POST /api/v1/assets/extract-and-hash` -- Extract + compute perceptual hashes
- `POST /api/v1/assets/deduplicate` -- Find duplicate groups from hash map
- `GET /health` -- Health check

## Architecture

```
Document (DOCX/PDF)
       |
       v
  Extractor (zipfile+lxml / PyMuPDF)
       |
   +---+---+
   |       |
   v       v
 Images   Position Metadata
 (bytes)  (section, context, index)
   |
   +--------+--------+
   |        |        |
   v        v        v
 PHash    VLM      Save to
 Dedup   Classify   Disk
   |        |
   v        v
 Unique   Tags +
 Assets   Category
```

## Development

```bash
git clone https://github.com/Lx050/DocAssetKit.git
cd DocAssetKit
pip install -e ".[dev]"
pytest
```

## License

MIT
