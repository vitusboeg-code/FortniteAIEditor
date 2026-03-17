"""
FortniteAI Editor — WebSocket endpoint for real-time progress updates
"""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

logger = logging.getLogger(__name__)
ws_router = APIRouter()

# Track active connections per project
connections: dict[str, list[WebSocket]] = {}


@ws_router.websocket("/ws/{project_id}")
async def project_progress(websocket: WebSocket, project_id: str):
    """WebSocket that streams progress updates for a project."""
    await websocket.accept()

    if project_id not in connections:
        connections[project_id] = []
    connections[project_id].append(websocket)

    try:
        # Import here to avoid circular imports
        from app.api.routes import projects

        while True:
            p = projects.get(project_id)
            if p:
                await websocket.send_json({
                    "project_id": project_id,
                    "status": p.status.value,
                    "progress": p.progress,
                    "message": p.progress_message,
                    "error": p.error_message,
                    "output_ready": p.output_path is not None,
                })
            await asyncio.sleep(0.5)

    except WebSocketDisconnect:
        connections[project_id].remove(websocket)
    except Exception as e:
        logger.warning("WebSocket error: %s", e)
        try:
            connections[project_id].remove(websocket)
        except ValueError:
            pass
