"""
DocAssetKit FastAPI service.

Provides REST API for image extraction, classification, and deduplication.
"""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from docassetkit.service.routers import assets

app = FastAPI(
    title="DocAssetKit",
    description="Intelligent document image asset extraction, classification, and deduplication.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(assets.router, prefix="/api/v1/assets", tags=["assets"])


@app.get("/health")
async def health():
    return {"status": "ok", "service": "docassetkit", "version": "0.1.0"}
