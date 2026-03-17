"""
FortniteAI Editor — API Routes
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import mimetypes
import os
import subprocess
import shutil
import time
import uuid
from pathlib import Path
from typing import Optional

import re
import tempfile
import urllib.request
import urllib.error
import cv2

from fastapi import APIRouter, File, UploadFile, Form, HTTPException, BackgroundTasks, Header
from fastapi.responses import FileResponse, JSONResponse

from app.core.config import UPLOAD_DIR, OUTPUT_DIR, STYLES_DIR
from app.core.models import Project, ProjectStatus, EditingStyle
from app.services.style_analyzer import StyleAnalyzer
from app.services.video_editor import VideoEditor
from app.utils.video_utils import get_video_info, generate_thumbnail, check_ffmpeg

logger = logging.getLogger(__name__)
router = APIRouter()

# In-memory project store (for demo; swap for DB in production)
projects: dict[str, Project] = {}
sessions: dict[str, str] = {}

AUTH_DATA_PATH = STYLES_DIR.parent / "auth_data.json"
auth_data: dict = {"users": {}, "project_history": {}, "project_snapshots": {}}


def _load_auth_data() -> None:
    global auth_data
    try:
        if AUTH_DATA_PATH.exists():
            with open(AUTH_DATA_PATH, "r", encoding="utf-8") as f:
                parsed = json.load(f)
                if isinstance(parsed, dict):
                    auth_data = {
                        "users": parsed.get("users", {}),
                        "project_history": parsed.get("project_history", {}),
                        "project_snapshots": parsed.get("project_snapshots", {}),
                    }
    except Exception as e:
        logger.warning("Failed to load auth data: %s", e)


def _save_auth_data() -> None:
    try:
        AUTH_DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(AUTH_DATA_PATH, "w", encoding="utf-8") as f:
            json.dump(auth_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning("Failed to save auth data: %s", e)


def _password_hash(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _record_project_history(project: Project) -> None:
    username = project.owner_username
    if not username:
        return

    history = auth_data.setdefault("project_history", {}).setdefault(username, [])
    item = {
        "project_id": project.project_id,
        "name": project.name,
        "status": project.status.value,
        "created_at": project.created_at,
        "progress": project.progress,
        "output_path": project.output_path if project.output_path and os.path.exists(project.output_path) else None,
    }
    history = [h for h in history if h.get("project_id") != project.project_id]
    history.append(item)
    history.sort(key=lambda h: h.get("created_at", 0), reverse=True)
    auth_data["project_history"][username] = history
    auth_data.setdefault("project_snapshots", {})[project.project_id] = {
        "project_id": project.project_id,
        "owner_username": project.owner_username,
        "name": project.name,
        "status": project.status.value,
        "created_at": project.created_at,
        "style_video_paths": project.style_video_paths,
        "raw_footage_paths": project.raw_footage_paths,
        "raw_footage_path": project.raw_footage_path,
        "music_path": project.music_path,
        "custom_instructions": project.custom_instructions,
        "output_path": project.output_path,
        "progress": project.progress,
        "progress_message": project.progress_message,
        "error_message": project.error_message,
    }
    _save_auth_data()


def _style_file_for_project(project_id: str) -> Path:
    return STYLES_DIR / f"{project_id}_style.json"


def _ensure_project_style_loaded(project: Project) -> None:
    if project.learned_style is not None:
        return
    style_path = _style_file_for_project(project.project_id)
    if not style_path.exists():
        return
    try:
        analyzer = StyleAnalyzer(progress_cb=lambda _p, _m: None)
        project.learned_style = analyzer.load_style(str(style_path))
    except Exception as e:
        logger.warning("Failed to load saved style for %s: %s", project.project_id, e)


def _restore_projects_from_snapshots() -> None:
    snapshots = auth_data.get("project_snapshots", {})
    if not isinstance(snapshots, dict):
        return

    for project_id, data in snapshots.items():
        if not isinstance(data, dict):
            continue
        try:
            status_val = data.get("status", ProjectStatus.CREATED.value)
            try:
                status = ProjectStatus(status_val)
            except Exception:
                status = ProjectStatus.CREATED

            project = Project(
                project_id=data.get("project_id", project_id),
                owner_username=data.get("owner_username", ""),
                name=data.get("name", "Untitled Project"),
                status=status,
                created_at=float(data.get("created_at", time.time())),
                style_video_paths=list(data.get("style_video_paths", [])),
                raw_footage_paths=list(data.get("raw_footage_paths", [])),
                raw_footage_path=data.get("raw_footage_path"),
                music_path=data.get("music_path"),
                custom_instructions=data.get("custom_instructions"),
                output_path=data.get("output_path"),
                progress=float(data.get("progress", 0.0)),
                progress_message=data.get("progress_message", ""),
                error_message=data.get("error_message", ""),
            )
            _ensure_project_style_loaded(project)
            projects[project.project_id] = project
        except Exception as e:
            logger.warning("Failed to restore project snapshot %s: %s", project_id, e)


def _get_current_user(authorization: Optional[str]) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Please log in first")
    token = authorization.split(" ", 1)[1].strip()
    username = sessions.get(token)
    if not username:
        raise HTTPException(401, "Session expired. Please log in again")
    return username


def _get_owned_project(project_id: str, username: str) -> Project:
    p = projects.get(project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    if p.owner_username != username:
        raise HTTPException(403, "You do not have access to this project")
    return p


def _project_raw_paths(project: Project) -> list[str]:
    paths = [p for p in project.raw_footage_paths if p]
    if not paths and project.raw_footage_path:
        paths = [project.raw_footage_path]
    return paths


def _probe_readable_frames(path: str, max_probe_frames: int = 180) -> int:
    """Count readable frames from start of video (quick probe)."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return 0
    readable = 0
    try:
        for _ in range(max_probe_frames):
            ret, frame = cap.read()
            if not ret or frame is None:
                break
            readable += 1
    finally:
        cap.release()
    return readable


def _validate_video_upload(path: str, *, min_readable_frames: int, label: str) -> dict:
    """Validate that uploaded video is actually decodable by OpenCV."""
    info = get_video_info(path)
    readable = _probe_readable_frames(path)
    info["readable_probe_frames"] = readable

    if readable < min_readable_frames:
        raise HTTPException(
            400,
            (
                f"{label} is not decodable enough for AI editing (only {readable} readable frames). "
                "Use a standard H.264 MP4 (AVC) clip and re-upload."
            ),
        )
    return info


def _first_usable_video_path(paths: list[str], min_readable_frames: int = 8) -> Optional[str]:
    """Return first usable video path from a list, or None if all are unusable."""
    for p in paths:
        if p and os.path.exists(p):
            if _probe_readable_frames(p) >= min_readable_frames:
                return p
    return None


def _resolve_raw_input_path(project: Project) -> str:
    paths = _project_raw_paths(project)
    if not paths:
        raise RuntimeError("No raw footage uploaded")

    if len(paths) == 1:
        if _probe_readable_frames(paths[0]) < 8:
            raise RuntimeError(
                "Uploaded raw footage cannot be decoded for editing. "
                "Please upload H.264 MP4 gameplay clips."
            )
        return paths[0]

    if not check_ffmpeg():
        logger.warning(
            "FFmpeg is not available; cannot merge %d raw clips. Falling back to first clip.",
            len(paths),
        )
        usable = _first_usable_video_path(paths)
        if usable:
            return usable
        raise RuntimeError(
            "None of the uploaded raw clips could be decoded for editing. "
            "Please upload H.264 MP4 gameplay clips."
        )

    concat_list_path = UPLOAD_DIR / "raw_footage" / f"{project.project_id}_concat_list.txt"
    merged_path = UPLOAD_DIR / "raw_footage" / f"{project.project_id}_raw_merged.mp4"

    with open(concat_list_path, "w", encoding="utf-8") as f:
        for p in paths:
            safe_path = p.replace("'", "'\\''")
            f.write(f"file '{safe_path}'\n")

    cmd = [
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_list_path),
        "-c:v", "libx264", "-preset", "fast", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k",
        str(merged_path),
    ]
    try:
        subprocess.run(cmd, capture_output=True, check=True, timeout=1800)
        if _probe_readable_frames(str(merged_path)) < 8:
            raise RuntimeError("Merged raw file is not decodable")
        return str(merged_path)
    except Exception as e:
        logger.warning(
            "Raw clip merge failed (%s). Falling back to first raw clip for editing.",
            e,
        )
        usable = _first_usable_video_path(paths)
        if usable:
            return usable
        raise RuntimeError(
            "None of the uploaded raw clips could be decoded for editing. "
            "Please upload H.264 MP4 gameplay clips."
        )


_load_auth_data()
_restore_projects_from_snapshots()


# ------------------------------------------------------------------
#  Health & System
# ------------------------------------------------------------------

@router.get("/health")
async def health():
    return {
        "status": "ok",
        "ffmpeg": check_ffmpeg(),
    }


# ------------------------------------------------------------------
#  Projects
# ------------------------------------------------------------------

@router.post("/accounts/signup")
async def signup(username: str = Form(...), password: str = Form(...)):
    """Create a new account and return a session token."""
    username = username.strip().lower()
    if len(username) < 3:
        raise HTTPException(400, "Username must be at least 3 characters")
    if len(password) < 4:
        raise HTTPException(400, "Password must be at least 4 characters")

    users = auth_data.setdefault("users", {})
    if username in users:
        raise HTTPException(409, "Account already exists")

    users[username] = {
        "password_hash": _password_hash(password),
        "created_at": time.time(),
    }
    auth_data.setdefault("project_history", {}).setdefault(username, [])
    _save_auth_data()

    token = uuid.uuid4().hex
    sessions[token] = username
    return {"token": token, "username": username}


@router.post("/accounts/login")
async def login(username: str = Form(...), password: str = Form(...)):
    """Log in to an existing account."""
    username = username.strip().lower()
    users = auth_data.setdefault("users", {})
    user = users.get(username)
    if not user:
        raise HTTPException(404, "Account does not exist. Create an account to ai edit videos.")

    if user.get("password_hash") != _password_hash(password):
        raise HTTPException(401, "Invalid username or password")

    token = uuid.uuid4().hex
    sessions[token] = username
    return {"token": token, "username": username}


@router.get("/accounts/me/projects")
async def my_projects(authorization: Optional[str] = Header(default=None)):
    """Get account project history."""
    username = _get_current_user(authorization)
    history = auth_data.get("project_history", {}).get(username, [])
    return {"username": username, "projects": history}

@router.post("/projects")
async def create_project(name: str = Form("Untitled Project"),
                         authorization: Optional[str] = Header(default=None)):
    """Create a new editing project."""
    username = _get_current_user(authorization)
    project = Project(name=name, owner_username=username)
    projects[project.project_id] = project
    _record_project_history(project)
    return {"project_id": project.project_id, "name": project.name,
            "status": project.status.value}


@router.get("/projects")
async def list_projects(authorization: Optional[str] = Header(default=None)):
    """List all projects."""
    username = _get_current_user(authorization)
    return [
        {
            "project_id": p.project_id,
            "name": p.name,
            "status": p.status.value,
            "progress": p.progress,
            "progress_message": p.progress_message,
            "created_at": p.created_at,
        }
        for p in sorted(
            [p for p in projects.values() if p.owner_username == username],
            key=lambda x: -x.created_at,
        )
    ]


@router.get("/projects/{project_id}")
async def get_project(project_id: str,
                      authorization: Optional[str] = Header(default=None)):
    """Get project details."""
    username = _get_current_user(authorization)
    p = _get_owned_project(project_id, username)
    _ensure_project_style_loaded(p)

    result = {
        "project_id": p.project_id,
        "name": p.name,
        "status": p.status.value,
        "progress": p.progress,
        "progress_message": p.progress_message,
        "error_message": p.error_message,
        "style_videos": len(p.style_video_paths),
        "has_raw_footage": len(_project_raw_paths(p)) > 0,
        "raw_footage_count": len(_project_raw_paths(p)),
        "has_music": p.music_path is not None,
        "custom_instructions": p.custom_instructions,
        "output_path": p.output_path if p.output_path and os.path.exists(p.output_path) else None,
    }

    if p.learned_style:
        result["style"] = StyleAnalyzer.style_to_dict(p.learned_style)

    return result


@router.delete("/projects/{project_id}")
async def delete_project(project_id: str,
                         authorization: Optional[str] = Header(default=None)):
    """Delete a project."""
    username = _get_current_user(authorization)
    _get_owned_project(project_id, username)
    if project_id in projects:
        del projects[project_id]
    snapshots = auth_data.setdefault("project_snapshots", {})
    if project_id in snapshots:
        del snapshots[project_id]
    history = auth_data.setdefault("project_history", {}).setdefault(username, [])
    auth_data["project_history"][username] = [h for h in history if h.get("project_id") != project_id]
    _save_auth_data()
    return {"deleted": True}


# ------------------------------------------------------------------
#  Upload style videos
# ------------------------------------------------------------------

@router.post("/projects/{project_id}/style-videos")
async def upload_style_video(project_id: str,
                             file: UploadFile = File(...),
                             authorization: Optional[str] = Header(default=None)):
    """Upload an example edited video for style learning."""
    username = _get_current_user(authorization)
    p = _get_owned_project(project_id, username)

    if len(p.style_video_paths) >= 5:
        raise HTTPException(400, "Maximum 5 style videos allowed")

    # Save file
    ext = Path(file.filename or "video.mp4").suffix
    filename = f"{project_id}_style_{len(p.style_video_paths)}{ext}"
    save_path = UPLOAD_DIR / "style_videos" / filename

    with open(save_path, "wb") as f:
        content = await file.read()
        f.write(content)

    try:
        info = _validate_video_upload(str(save_path), min_readable_frames=30, label="Style video")
    except Exception:
        if save_path.exists():
            save_path.unlink(missing_ok=True)
        raise

    p.style_video_paths.append(str(save_path))

    # Generate thumbnail
    thumb_path = str(save_path) + ".thumb.jpg"
    generate_thumbnail(str(save_path), thumb_path)

    return {
        "message": f"Style video {len(p.style_video_paths)} uploaded",
        "total": len(p.style_video_paths),
        "video_info": info,
    }


# ------------------------------------------------------------------
#  Import style video from URL
# ------------------------------------------------------------------

def _download_url(url: str, dest: Path, timeout: int = 120) -> None:
    """Download a URL to a local file.  Supports direct links and basic redirects."""
    req = urllib.request.Request(url, headers={"User-Agent": "FortniteAIEditor/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        with open(dest, "wb") as fp:
            shutil.copyfileobj(resp, fp)


@router.post("/projects/{project_id}/style-videos/url")
async def import_style_video_url(project_id: str,
                                 url: str = Form(...),
                                 authorization: Optional[str] = Header(default=None)):
    """Import an example edited video from a URL."""
    username = _get_current_user(authorization)
    p = _get_owned_project(project_id, username)
    if len(p.style_video_paths) >= 5:
        raise HTTPException(400, "Maximum 5 style videos allowed")

    # Determine extension from URL (default to .mp4)
    url_path = url.split("?")[0]
    ext_match = re.search(r'\.(mp4|mov|avi|mkv|webm)$', url_path, re.IGNORECASE)
    ext = ext_match.group(0) if ext_match else ".mp4"

    filename = f"{project_id}_style_{len(p.style_video_paths)}{ext}"
    save_path = UPLOAD_DIR / "style_videos" / filename

    try:
        _download_url(url, save_path)
    except Exception as exc:
        raise HTTPException(400, f"Failed to download video: {exc}")

    try:
        info = _validate_video_upload(str(save_path), min_readable_frames=30, label="Imported style video")
    except Exception:
        if save_path.exists():
            save_path.unlink(missing_ok=True)
        raise

    p.style_video_paths.append(str(save_path))

    thumb_path = str(save_path) + ".thumb.jpg"
    generate_thumbnail(str(save_path), thumb_path)

    return {
        "message": f"Style video {len(p.style_video_paths)} imported from URL",
        "total": len(p.style_video_paths),
        "video_info": info,
    }


# ------------------------------------------------------------------
#  Upload raw footage
# ------------------------------------------------------------------

@router.post("/projects/{project_id}/raw-footage")
async def upload_raw_footage(project_id: str,
                             file: UploadFile = File(...),
                             authorization: Optional[str] = Header(default=None)):
    """Upload raw Fortnite gameplay to be edited."""
    username = _get_current_user(authorization)
    p = _get_owned_project(project_id, username)

    ext = Path(file.filename or "raw.mp4").suffix
    raw_index = len(_project_raw_paths(p))
    filename = f"{project_id}_raw_{raw_index}{ext}"
    save_path = UPLOAD_DIR / "raw_footage" / filename

    with open(save_path, "wb") as f:
        content = await file.read()
        f.write(content)

    try:
        info = _validate_video_upload(str(save_path), min_readable_frames=30, label="Raw footage")
    except Exception:
        if save_path.exists():
            save_path.unlink(missing_ok=True)
        raise

    p.raw_footage_paths.append(str(save_path))
    p.raw_footage_path = p.raw_footage_paths[0]
    _record_project_history(p)

    return {
        "message": "Raw footage uploaded",
        "video_info": info,
        "total": len(_project_raw_paths(p)),
    }


# ------------------------------------------------------------------
#  Import raw footage from URL
# ------------------------------------------------------------------

@router.post("/projects/{project_id}/raw-footage/url")
async def import_raw_footage_url(project_id: str,
                                 url: str = Form(...),
                                 authorization: Optional[str] = Header(default=None)):
    """Import raw Fortnite gameplay from a URL."""
    username = _get_current_user(authorization)
    p = _get_owned_project(project_id, username)

    url_path = url.split("?")[0]
    ext_match = re.search(r'\.(mp4|mov|avi|mkv|webm)$', url_path, re.IGNORECASE)
    ext = ext_match.group(0) if ext_match else ".mp4"

    raw_index = len(_project_raw_paths(p))
    filename = f"{project_id}_raw_{raw_index}{ext}"
    save_path = UPLOAD_DIR / "raw_footage" / filename

    try:
        _download_url(url, save_path)
    except Exception as exc:
        raise HTTPException(400, f"Failed to download video: {exc}")

    try:
        info = _validate_video_upload(str(save_path), min_readable_frames=30, label="Imported raw footage")
    except Exception:
        if save_path.exists():
            save_path.unlink(missing_ok=True)
        raise

    p.raw_footage_paths.append(str(save_path))
    p.raw_footage_path = p.raw_footage_paths[0]
    _record_project_history(p)

    return {
        "message": "Raw footage imported from URL",
        "video_info": info,
        "total": len(_project_raw_paths(p)),
    }


# ------------------------------------------------------------------
#  Upload music (optional)
# ------------------------------------------------------------------

@router.post("/projects/{project_id}/music")
async def upload_music(project_id: str,
                       file: UploadFile = File(...),
                       authorization: Optional[str] = Header(default=None)):
    """Upload a music track for beat-synced editing."""
    username = _get_current_user(authorization)
    p = _get_owned_project(project_id, username)

    ext = Path(file.filename or "music.mp3").suffix
    filename = f"{project_id}_music{ext}"
    save_path = UPLOAD_DIR / "music" / filename

    with open(save_path, "wb") as f:
        content = await file.read()
        f.write(content)

    p.music_path = str(save_path)
    return {"message": "Music uploaded"}


# ------------------------------------------------------------------
#  Analyse style
# ------------------------------------------------------------------

def _run_style_analysis(project_id: str):
    """Background task: analyse style videos."""
    p = projects.get(project_id)
    if not p:
        return

    def update(pct, msg):
        p.progress = pct
        p.progress_message = msg

    try:
        p.status = ProjectStatus.ANALYZING_STYLE
        _record_project_history(p)
        analyzer = StyleAnalyzer(progress_cb=update)
        style = analyzer.analyze(p.style_video_paths)
        p.learned_style = style

        # Persist style
        style_path = STYLES_DIR / f"{project_id}_style.json"
        analyzer.save_style(style, str(style_path))

        p.status = ProjectStatus.STYLE_READY
        p.progress = 100
        p.progress_message = "Style analysis complete!"
        _record_project_history(p)
    except Exception as e:
        logger.exception("Style analysis failed")
        p.status = ProjectStatus.ERROR
        p.error_message = str(e)
        _record_project_history(p)


@router.post("/projects/{project_id}/analyze-style")
async def analyze_style(project_id: str,
                        background_tasks: BackgroundTasks,
                        authorization: Optional[str] = Header(default=None)):
    """Start style analysis on uploaded example videos."""
    username = _get_current_user(authorization)
    p = _get_owned_project(project_id, username)

    if len(p.style_video_paths) < 3:
        raise HTTPException(400, "Upload at least 3 style videos first")

    unusable = [vp for vp in p.style_video_paths if _probe_readable_frames(vp) < 30]
    if unusable:
        raise HTTPException(
            400,
            "One or more style videos are not decodable enough for analysis. "
            "Please re-upload style videos as H.264 MP4 clips.",
        )

    background_tasks.add_task(_run_style_analysis, project_id)
    return {"message": "Style analysis started", "status": "analyzing_style"}


# ------------------------------------------------------------------
#  Generate edit
# ------------------------------------------------------------------

def _run_edit(project_id: str, target_duration: Optional[float]):
    """Background task: run the full edit pipeline."""
    p = projects.get(project_id)
    if not p:
        return

    def _output_has_readable_frame(path: str) -> bool:
        if not path or not os.path.exists(path) or os.path.getsize(path) <= 0:
            return False
        cap = cv2.VideoCapture(path)
        try:
            if not cap.isOpened():
                return False
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if frame_count > 0:
                return True
            ret, frame = cap.read()
            return bool(ret and frame is not None)
        finally:
            cap.release()

    def update(pct, msg):
        p.progress = pct
        p.progress_message = msg

    try:
        p.status = ProjectStatus.EDITING
        _record_project_history(p)
        editor = VideoEditor(progress_cb=update)
        
        # Check custom instructions for slow-motion keywords
        enable_slow_motion = False
        if p.custom_instructions:
            instructions_lower = p.custom_instructions.lower()
            slow_motion_keywords = ['slow motion', 'slow-motion', 'slo-mo', 'slomo', 'slowmo', 'slow mo']
            enable_slow_motion = any(keyword in instructions_lower for keyword in slow_motion_keywords)
            if enable_slow_motion:
                logger.info(f"Enabling slow-motion based on custom instructions")
        
        # Force normal speed unless user requested slow-motion
        if not enable_slow_motion:
            p.learned_style.uses_speed_ramps = False
            p.learned_style.slow_mo_factor = 1.0
            p.learned_style.fast_forward_factor = 1.0

        raw_input_path = _resolve_raw_input_path(p)

        output = editor.edit(
            raw_footage_path=raw_input_path,
            style=p.learned_style,
            music_path=p.music_path,
            target_duration=target_duration,
        )

        if not _output_has_readable_frame(output):
            raise RuntimeError(
                "Edit finished without a readable video stream. "
                "Please re-upload gameplay clips as standard H.264 MP4 files."
            )

        p.output_path = output
        p.status = ProjectStatus.DONE
        p.progress = 100
        p.progress_message = "Edit complete!"
        _record_project_history(p)
    except Exception as e:
        logger.exception("Editing failed")
        p.status = ProjectStatus.ERROR
        p.error_message = str(e)
        _record_project_history(p)


@router.post("/projects/{project_id}/generate")
async def generate_edit(project_id: str,
                        background_tasks: BackgroundTasks,
                        target_duration: Optional[float] = None,
                        custom_instructions: Optional[str] = None,
                        authorization: Optional[str] = Header(default=None)):
    """Start the AI editing pipeline."""
    username = _get_current_user(authorization)
    p = _get_owned_project(project_id, username)

    if not p.learned_style:
        raise HTTPException(400, "Run style analysis first")
    if not _project_raw_paths(p):
        raise HTTPException(400, "Upload raw footage first")

    # Store custom instructions if provided
    if custom_instructions:
        p.custom_instructions = custom_instructions
        logger.info(f"Custom instructions for project {project_id}: {custom_instructions}")

    _record_project_history(p)

    background_tasks.add_task(_run_edit, project_id, target_duration)
    return {"message": "Editing started", "status": "editing"}


# ------------------------------------------------------------------
#  Download
# ------------------------------------------------------------------

@router.get("/projects/{project_id}/download")
async def download_output(project_id: str,
                          authorization: Optional[str] = Header(default=None)):
    """Download the finished edited video."""
    username = _get_current_user(authorization)
    p = _get_owned_project(project_id, username)
    if not p.output_path or not os.path.exists(p.output_path):
        raise HTTPException(404, "No output video available yet")

    suffix = Path(p.output_path).suffix or ".mp4"
    media_type = mimetypes.guess_type(p.output_path)[0] or "application/octet-stream"

    return FileResponse(
        p.output_path,
        media_type=media_type,
        filename=f"{p.name}_edited{suffix}"
    )


# ------------------------------------------------------------------
#  Thumbnail
# ------------------------------------------------------------------

@router.get("/projects/{project_id}/thumbnail/{video_type}/{index}")
async def get_thumbnail(project_id: str,
                        video_type: str,
                        index: int = 0,
                        authorization: Optional[str] = Header(default=None)):
    """Get a thumbnail for uploaded videos."""
    username = _get_current_user(authorization)
    p = _get_owned_project(project_id, username)

    if video_type == "style" and index < len(p.style_video_paths):
        thumb = p.style_video_paths[index] + ".thumb.jpg"
    elif video_type == "raw" and _project_raw_paths(p):
        raw_paths = _project_raw_paths(p)
        if index < 0 or index >= len(raw_paths):
            raise HTTPException(404, "Video not found")
        raw_path = raw_paths[index]
        thumb = raw_path + ".thumb.jpg"
        if not os.path.exists(thumb):
            generate_thumbnail(raw_path, thumb)
    else:
        raise HTTPException(404, "Video not found")

    if os.path.exists(thumb):
        return FileResponse(thumb, media_type="image/jpeg")
    raise HTTPException(404, "Thumbnail not available")
