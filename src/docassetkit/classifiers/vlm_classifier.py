"""
Vision Language Model classifier for document images.

Classifies images into categories (certificate, photo, chart, etc.)
and generates semantic tags using an OpenAI-compatible VLM API.
"""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger("docassetkit.classifiers.vlm")

DEFAULT_CATEGORIES = [
    "资质证书",    # ISO, CMA, CNAS, 营业执照
    "人员证书",    # 执业资格, 职称, 培训
    "设备照片",    # 实验室, 检测设备, 仓储
    "技术图表",    # 流程图, 组织架构图, 甘特图
    "业绩证明",    # 合同, 验收报告, 中标通知书
    "签章类",      # 公章, 法人章, 骑缝章
    "表格截图",    # 数据表格截图
    "其他",
]

CLASSIFY_PROMPT_ZH = """你是一个文档图片分类专家。请分析这张图片并返回JSON格式的分类结果。

可选类别: {categories}

图片来源上下文:
- 所属文档: {source_document}
- 所属章节: {section_title}
- 周围文字: {surrounding_text}

请返回如下JSON格式 (不要包含其他文字):
{{
  "category": "类别名称",
  "tags": ["标签1", "标签2", "标签3"],
  "ocr_text": "图片中的关键文字内容",
  "confidence": 0.95,
  "description": "一句话描述"
}}"""

CLASSIFY_PROMPT_EN = """You are a document image classification expert. Analyze this image and return a JSON classification result.

Available categories: {categories}

Image context:
- Source document: {source_document}
- Section: {section_title}
- Surrounding text: {surrounding_text}

Return ONLY the following JSON format:
{{
  "category": "category name",
  "tags": ["tag1", "tag2", "tag3"],
  "ocr_text": "key text content in the image",
  "confidence": 0.95,
  "description": "one-line description"
}}"""


class VLMClassifier:
    """
    Classify document images using a Vision Language Model.

    Compatible with any OpenAI-compatible API (OpenAI, Ollama, LiteLLM, etc.)

    Args:
        api_base: Base URL (e.g., "http://localhost:11434/v1")
        api_key: API key (use "ollama" for local Ollama)
        model: Model name (e.g., "qwen2.5-vl:7b", "gpt-4o")
        categories: List of category names
        language: "zh" for Chinese, "en" for English
        timeout: Request timeout in seconds
    """

    def __init__(
        self,
        api_base: str = "http://localhost:11434/v1",
        api_key: str = "ollama",
        model: str = "qwen2.5-vl:7b",
        categories: list[str] | None = None,
        language: str = "zh",
        timeout: float = 60.0,
    ):
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.categories = categories or DEFAULT_CATEGORIES
        self.language = language
        self.timeout = timeout
        self._prompt_template = (
            CLASSIFY_PROMPT_ZH if language == "zh" else CLASSIFY_PROMPT_EN
        )

    def classify_bytes(
        self,
        image_data: bytes,
        *,
        source_document: str = "",
        section_title: str = "",
        surrounding_text: str = "",
        format: str = "jpeg",
    ) -> dict[str, Any]:
        """Classify a single image from bytes."""
        b64 = base64.b64encode(image_data).decode("utf-8")
        mime = f"image/{format.lower()}"
        if format.upper() in ("JPG", "JPEG"):
            mime = "image/jpeg"
        elif format.upper() == "PNG":
            mime = "image/png"

        prompt = self._prompt_template.format(
            categories=", ".join(self.categories),
            source_document=source_document,
            section_title=section_title,
            surrounding_text=surrounding_text[:300],
        )

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime};base64,{b64}"},
                        },
                    ],
                }
            ],
            "temperature": 0.1,
            "max_tokens": 500,
        }

        try:
            resp = httpx.post(
                f"{self.api_base}/chat/completions",
                json=payload,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            return self._parse_response(content)
        except Exception as exc:
            logger.warning("VLM classification failed: %s", exc)
            return {
                "category": "其他" if self.language == "zh" else "other",
                "tags": [],
                "ocr_text": "",
                "confidence": 0.0,
                "description": f"Classification failed: {exc}",
                "error": str(exc),
            }

    def classify_file(
        self, image_path: str | Path, **kwargs: Any
    ) -> dict[str, Any]:
        """Classify an image file."""
        p = Path(image_path)
        fmt = p.suffix.lstrip(".") or "jpeg"
        return self.classify_bytes(p.read_bytes(), format=fmt, **kwargs)

    def _parse_response(self, content: str) -> dict[str, Any]:
        """Parse VLM JSON response, handling markdown code blocks."""
        text = content.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            lines = [l for l in lines if not l.strip().startswith("```")]
            text = "\n".join(lines).strip()

        try:
            result = json.loads(text)
            for key in ("category", "tags", "ocr_text", "confidence", "description"):
                if key not in result:
                    result[key] = "" if key != "tags" else []
            return result
        except json.JSONDecodeError:
            return {
                "category": "其他",
                "tags": [],
                "ocr_text": "",
                "confidence": 0.0,
                "description": text[:200],
                "raw_response": text,
            }
