"""
FortniteAI Editor — FastAPI Application
"""
from __future__ import annotations

import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.api.websocket import ws_router
from app.core.config import OUTPUT_DIR

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

app = FastAPI(
    title="FortniteAI Editor",
    description="AI-powered Fortnite video editing — learn your style from examples",
    version="1.0.0",
)

# CORS — allow React dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files for serving output videos
app.mount("/outputs", StaticFiles(directory=str(OUTPUT_DIR)), name="outputs")

# API routes
app.include_router(router, prefix="/api")
app.include_router(ws_router)


@app.get("/")
async def root():
    return {
        "app": "FortniteAI Editor",
        "version": "1.0.0",
        "docs": "/docs",
    }
