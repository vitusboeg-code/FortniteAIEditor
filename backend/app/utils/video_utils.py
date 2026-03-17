"""
FortniteAI Editor — Video Utilities

Helper functions for video file operations.
"""
from __future__ import annotations

import subprocess
import logging
from pathlib import Path

import cv2

logger = logging.getLogger(__name__)


def get_video_info(path: str) -> dict:
    """Get basic video information."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return {"error": f"Cannot open {path}"}

    info = {
        "path": path,
        "filename": Path(path).name,
        "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        "fps": cap.get(cv2.CAP_PROP_FPS),
        "frame_count": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
        "duration": 0.0,
        "codec": "",
    }
    fps = info["fps"] or 30
    info["duration"] = info["frame_count"] / fps

    fourcc = int(cap.get(cv2.CAP_PROP_FOURCC))
    info["codec"] = "".join([chr((fourcc >> 8 * i) & 0xFF) for i in range(4)])

    cap.release()
    return info


def generate_thumbnail(video_path: str, output_path: str,
                       timestamp: float = 1.0,
                       size: tuple[int, int] = (320, 180)) -> bool:
    """Generate a thumbnail from a video at a given timestamp."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return False

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(timestamp * fps))

    ret, frame = cap.read()
    cap.release()

    if not ret:
        return False

    thumb = cv2.resize(frame, size)
    cv2.imwrite(output_path, thumb)
    return True


def check_ffmpeg() -> bool:
    """Check if FFmpeg is available."""
    try:
        result = subprocess.run(
            ["ffmpeg", "-version"],
            capture_output=True, timeout=10
        )
        return result.returncode == 0
    except Exception:
        return False
