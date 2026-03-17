"""
FortniteAI Editor — Style Analyzer

Analyses 3-5 user-provided edited videos and extracts a comprehensive
EditingStyle fingerprint: cut patterns, speed ramps, effects, transitions,
colour grading, and beat-sync behaviour.
"""
from __future__ import annotations

import logging
import json
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np
from scenedetect import detect, ContentDetector, AdaptiveDetector
from scipy import stats

from app.core.models import (
    EditingStyle, ColorGrade, TransitionType, EffectType
)
from app.core.config import SFX_DIR
from app.services.audio_analyzer import AudioAnalyzer

logger = logging.getLogger(__name__)


class StyleAnalyzer:
    """Analyses reference videos and produces an EditingStyle."""

    def __init__(self, progress_cb: Optional[Callable[[float, str], None]] = None):
        self.progress_cb = progress_cb or (lambda p, m: None)
        self.audio = AudioAnalyzer()

    # ------------------------------------------------------------------
    #  Public
    # ------------------------------------------------------------------

    def analyze(self, video_paths: list[str]) -> EditingStyle:
        """Analyse multiple reference videos and merge into one style."""
        all_cuts: list[float] = []
        all_clip_durations: list[float] = []
        all_speeds: list[float] = []
        all_color_grades: list[ColorGrade] = []
        all_transition_counts: dict[str, int] = {}
        all_beat_sync_scores: list[float] = []
        all_sound_effects: dict[str, list[str]] = {}  # Collect SFX from all videos
        effect_flags: dict[str, list[bool]] = {
            "shake": [], "zoom_punch": [], "rgb_split": [],
            "motion_blur": [], "letterbox": [], "vignette": [],
            "speed_ramp": [],
        }

        # Generate a unique style_id for this analysis session
        import uuid
        style_id = str(uuid.uuid4())[:8]

        total = len(video_paths)
        for i, path in enumerate(video_paths):
            pct_base = (i / total) * 100
            self.progress_cb(pct_base, f"Analysing video {i + 1}/{total}...")
            logger.info("Analysing style video %d/%d: %s", i + 1, total, path)

            vdata = self._analyze_single(path, style_id, lambda p, m: self.progress_cb(
                pct_base + p / total, m
            ))

            all_cuts.extend(vdata["cut_times"])
            all_clip_durations.extend(vdata["clip_durations"])
            all_speeds.extend(vdata["detected_speeds"])
            all_color_grades.append(vdata["color_grade"])
            all_beat_sync_scores.append(vdata["beat_sync_score"])

            # Merge sound effects
            for category, sfx_list in vdata.get("sound_effects", {}).items():
                if category not in all_sound_effects:
                    all_sound_effects[category] = []
                all_sound_effects[category].extend(sfx_list)

            for t, c in vdata["transition_counts"].items():
                all_transition_counts[t] = all_transition_counts.get(t, 0) + c

            for key in effect_flags:
                effect_flags[key].append(vdata["effects"].get(key, False))

        self.progress_cb(95, "Building style profile...")
        style = self._merge_into_style(
            all_clip_durations, all_speeds, all_color_grades,
            all_transition_counts, all_beat_sync_scores, effect_flags,
            all_sound_effects
        )
        style.style_id = style_id  # Set the style_id
        self.progress_cb(100, "Style analysis complete!")
        return style

    # ------------------------------------------------------------------
    #  Single-video analysis
    # ------------------------------------------------------------------

    def _analyze_single(self, path: str, style_id: str, progress_cb: Callable) -> dict:
        """Extract style features from a single video."""
        progress_cb(0, "Detecting scenes...")
        cut_times, clip_durations = self._detect_cuts(path)

        progress_cb(25, "Analysing speed changes...")
        speeds = self._detect_speed_changes(path)

        progress_cb(40, "Classifying transitions...")
        transition_counts = self._classify_transitions(path, cut_times)

        progress_cb(55, "Detecting effects...")
        effects = self._detect_effects(path)

        progress_cb(70, "Analysing colour grading...")
        color_grade = self._analyze_color_grade(path)

        progress_cb(82, "Analysing beat sync...")
        beat_sync_score = self._analyze_beat_sync(path, cut_times)

        progress_cb(90, "Extracting sound effects...")
        sound_effects = self.audio.detect_sound_effects(
            path, cut_times, str(SFX_DIR), style_id
        )

        return {
            "cut_times": cut_times,
            "clip_durations": clip_durations,
            "detected_speeds": speeds,
            "transition_counts": transition_counts,
            "effects": effects,
            "color_grade": color_grade,
            "beat_sync_score": beat_sync_score,
            "sound_effects": sound_effects,
        }

    # ------------------------------------------------------------------
    #  Cut / Scene detection
    # ------------------------------------------------------------------

    def _detect_cuts(self, path: str) -> tuple[list[float], list[float]]:
        """Use PySceneDetect to find cut boundaries."""
        try:
            scene_list = detect(path, ContentDetector(threshold=27.0))
        except Exception:
            try:
                scene_list = detect(path, AdaptiveDetector())
            except Exception as e:
                logger.warning("Scene detection failed for %s: %s", path, e)
                return [], []

        cut_times = []
        clip_durations = []
        for start, end in scene_list:
            cut_times.append(start.get_seconds())
            clip_durations.append(end.get_seconds() - start.get_seconds())

        return cut_times, clip_durations

    # ------------------------------------------------------------------
    #  Speed change detection
    # ------------------------------------------------------------------

    def _detect_speed_changes(self, path: str) -> list[float]:
        """Estimate playback speed changes by analysing optical flow magnitude."""
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return [1.0]

        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        sample_interval = max(1, int(fps / 4))  # ~4 samples per second

        prev_gray = None
        flow_magnitudes: list[float] = []

        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if frame_idx % sample_interval == 0:
                small = cv2.resize(frame, (320, 180))
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                if prev_gray is not None:
                    flow = cv2.calcOpticalFlowFarneback(
                        prev_gray, gray, None,
                        pyr_scale=0.5, levels=3, winsize=15,
                        iterations=3, poly_n=5, poly_sigma=1.2, flags=0
                    )
                    mag = np.mean(np.sqrt(flow[..., 0]**2 + flow[..., 1]**2))
                    flow_magnitudes.append(float(mag))
                prev_gray = gray
            frame_idx += 1

        cap.release()

        if not flow_magnitudes:
            return [1.0]

        # Normalise: high flow = fast motion (or fast playback)
        arr = np.array(flow_magnitudes)
        median = np.median(arr) or 1.0
        speeds = (arr / median).tolist()
        return speeds

    # ------------------------------------------------------------------
    #  Transition classification
    # ------------------------------------------------------------------

    def _classify_transitions(self, path: str, cut_times: list[float]) -> dict[str, int]:
        """Heuristic classification of transitions at cut points."""
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return {"cut": len(cut_times)}

        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        counts: dict[str, int] = {}

        for ct in cut_times:
            frame_before = max(0, int((ct - 0.08) * fps))
            frame_after = int((ct + 0.08) * fps)

            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_before)
            ret1, f1 = cap.read()
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_after)
            ret2, f2 = cap.read()

            if not ret1 or not ret2:
                counts["cut"] = counts.get("cut", 0) + 1
                continue

            f1s = cv2.resize(f1, (160, 90))
            f2s = cv2.resize(f2, (160, 90))

            # Brightness analysis
            b1 = np.mean(f1s)
            b2 = np.mean(f2s)

            # Diff analysis
            diff = cv2.absdiff(f1s, f2s)
            mean_diff = np.mean(diff)

            if b1 > 220 or b2 > 220:
                t = "flash"
            elif mean_diff > 100:
                t = "whip_pan"
            elif mean_diff > 60:
                t = "zoom_in"
            elif mean_diff > 35:
                t = "glitch"
            else:
                t = "cut"

            counts[t] = counts.get(t, 0) + 1

        cap.release()
        return counts if counts else {"cut": 1}

    # ------------------------------------------------------------------
    #  Effect detection
    # ------------------------------------------------------------------

    def _detect_effects(self, path: str) -> dict[str, bool]:
        """Detect common Fortnite montage effects."""
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return {}

        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        sample_count = min(60, total)
        sample_indices = np.linspace(0, total - 1, sample_count, dtype=int)

        shake_scores: list[float] = []
        letterbox_flags: list[bool] = []
        vignette_scores: list[float] = []
        prev_gray = None

        for idx in sample_indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ret, frame = cap.read()
            if not ret:
                continue

            small = cv2.resize(frame, (320, 180))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

            # Shake: rapid displacement between close frames
            if prev_gray is not None:
                flow = cv2.calcOpticalFlowFarneback(
                    prev_gray, gray, None, 0.5, 1, 15, 3, 5, 1.2, 0
                )
                dx = np.mean(np.abs(flow[..., 0]))
                dy = np.mean(np.abs(flow[..., 1]))
                shake_scores.append(float(dx + dy))

            # Letterbox: black bars top/bottom
            top_row = np.mean(gray[:10, :])
            bot_row = np.mean(gray[-10:, :])
            letterbox_flags.append(top_row < 15 and bot_row < 15)

            # Vignette: darker edges vs center
            h, w = gray.shape
            center = np.mean(gray[h//3:2*h//3, w//3:2*w//3])
            edges = np.mean(np.concatenate([
                gray[:h//6, :].flatten(),
                gray[-h//6:, :].flatten(),
                gray[:, :w//6].flatten(),
                gray[:, -w//6:].flatten(),
            ]))
            if center > 0:
                vignette_scores.append(float(1.0 - edges / center))

            prev_gray = gray

        cap.release()

        return {
            "shake": bool(shake_scores and np.percentile(shake_scores, 90) > 6.0),
            "zoom_punch": bool(shake_scores and np.percentile(shake_scores, 95) > 8.0),
            "rgb_split": False,  # hard to detect heuristically
            "motion_blur": bool(shake_scores and np.mean(shake_scores) > 2.0),
            "letterbox": bool(letterbox_flags and sum(letterbox_flags) > len(letterbox_flags) * 0.3),
            "vignette": bool(vignette_scores and np.mean(vignette_scores) > 0.15),
            "speed_ramp": True,  # assume true if speed variance detected elsewhere
        }

    # ------------------------------------------------------------------
    #  Colour grading analysis
    # ------------------------------------------------------------------

    def _analyze_color_grade(self, path: str) -> ColorGrade:
        """Sample frames and estimate colour grading parameters."""
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return ColorGrade()

        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        sample_indices = np.linspace(0, total - 1, min(30, total), dtype=int)

        brightnesses, contrasts, saturations, temperatures = [], [], [], []

        for idx in sample_indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ret, frame = cap.read()
            if not ret:
                continue

            small = cv2.resize(frame, (160, 90)).astype(np.float32)

            # Brightness (mean luminance)
            hsv = cv2.cvtColor(small.astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
            brightnesses.append(float(np.mean(hsv[..., 2]) / 127.5 - 1.0))

            # Contrast (std of luminance)
            contrasts.append(float(np.std(hsv[..., 2]) / 64.0))

            # Saturation
            saturations.append(float(np.mean(hsv[..., 1]) / 127.5))

            # Temperature: compare blue vs red channels
            b_mean = np.mean(small[..., 0])
            r_mean = np.mean(small[..., 2])
            if (b_mean + r_mean) > 0:
                temp = (r_mean - b_mean) / (r_mean + b_mean)
            else:
                temp = 0.0
            temperatures.append(float(temp))

        cap.release()

        return ColorGrade(
            brightness=float(np.mean(brightnesses)) if brightnesses else 0.0,
            contrast=float(np.mean(contrasts)) if contrasts else 1.0,
            saturation=float(np.mean(saturations)) if saturations else 1.0,
            temperature=float(np.mean(temperatures)) if temperatures else 0.0,
            gamma=1.0,
        )

    # ------------------------------------------------------------------
    #  Beat sync analysis
    # ------------------------------------------------------------------

    def _analyze_beat_sync(self, path: str, cut_times: list[float]) -> float:
        """Measure how well cuts align to detected audio beats."""
        try:
            beat_times = self.audio.detect_beats(path)
        except Exception:
            return 0.0

        if not beat_times or not cut_times:
            return 0.0

        beat_arr = np.array(beat_times)
        aligned = 0
        threshold = 0.12  # 120 ms tolerance

        for ct in cut_times:
            min_dist = np.min(np.abs(beat_arr - ct))
            if min_dist < threshold:
                aligned += 1

        return aligned / len(cut_times) if cut_times else 0.0

    # ------------------------------------------------------------------
    #  Merge multiple analyses into one style
    # ------------------------------------------------------------------

    def _merge_into_style(
        self,
        all_clip_durations: list[float],
        all_speeds: list[float],
        all_color_grades: list[ColorGrade],
        all_transition_counts: dict[str, int],
        all_beat_sync_scores: list[float],
        effect_flags: dict[str, list[bool]],
        all_sound_effects: dict[str, list[str]],
    ) -> EditingStyle:
        """Combine features from multiple videos into a single EditingStyle."""
        style = EditingStyle()

        # Clip durations
        if all_clip_durations:
            durations = np.array(all_clip_durations)
            style.avg_clip_duration = float(np.median(durations))
            style.clip_duration_variance = float(np.std(durations))
            style.cuts_per_minute = 60.0 / max(style.avg_clip_duration, 0.2)

        # Speed ramps - DISABLED by default for normal speed playback
        # Only enable if user explicitly requests in custom instructions
        style.uses_speed_ramps = False
        style.slow_mo_factor = 1.0  # Normal speed
        style.fast_forward_factor = 1.0  # Normal speed
        
        # Legacy code (disabled):
        # if all_speeds:
        #     sp = np.array(all_speeds)
        #     style.uses_speed_ramps = bool(np.std(sp) > 0.4)
        #     slow = sp[sp < 0.6]
        #     fast = sp[sp > 1.5]
        #     style.slow_mo_factor = float(np.mean(slow)) if len(slow) else 0.4
        #     style.fast_forward_factor = float(np.mean(fast)) if len(fast) else 2.0

        # Beat sync
        if all_beat_sync_scores:
            style.beat_sync_strength = float(np.mean(all_beat_sync_scores))

        # Transitions
        total_trans = sum(all_transition_counts.values()) or 1
        weights = {k: v / total_trans for k, v in all_transition_counts.items()}
        style.transition_weights = weights
        sorted_trans = sorted(weights.items(), key=lambda x: -x[1])
        if sorted_trans:
            style.primary_transition = TransitionType(sorted_trans[0][0])
        if len(sorted_trans) > 1:
            style.secondary_transition = TransitionType(sorted_trans[1][0])

        # Effects (majority vote)
        for key, flags in effect_flags.items():
            if not flags:
                continue
            majority = sum(flags) > len(flags) / 2
            if key == "shake":
                style.shake_intensity = 0.35 if majority else 0.15
            elif key == "zoom_punch":
                style.zoom_punch_scale = 1.2 if majority else 1.05
            elif key == "rgb_split":
                style.uses_rgb_split = majority
            elif key == "motion_blur":
                style.uses_motion_blur = majority
            elif key == "letterbox":
                style.uses_letterbox = majority
            elif key == "vignette":
                style.uses_vignette = majority
            elif key == "speed_ramp":
                # Speed ramps disabled - keep normal playback speed
                style.uses_speed_ramps = False

        # Colour grading (average)
        if all_color_grades:
            style.color_grade = ColorGrade(
                brightness=float(np.mean([c.brightness for c in all_color_grades])),
                contrast=float(np.mean([c.contrast for c in all_color_grades])),
                saturation=float(np.mean([c.saturation for c in all_color_grades])),
                temperature=float(np.mean([c.temperature for c in all_color_grades])),
                gamma=1.0,
            )

        # Sound effects
        style.sound_effects = all_sound_effects
        style.uses_sound_effects = bool(any(all_sound_effects.values()))

        return style

    # ------------------------------------------------------------------
    #  Serialization helpers
    # ------------------------------------------------------------------

    @staticmethod
    def style_to_dict(style: EditingStyle) -> dict:
        """Serialize an EditingStyle to a JSON-friendly dict."""
        return {
            "style_id": style.style_id,
            "avg_clip_duration": round(style.avg_clip_duration, 3),
            "clip_duration_variance": round(style.clip_duration_variance, 3),
            "cuts_per_minute": round(style.cuts_per_minute, 1),
            "beat_sync_strength": round(style.beat_sync_strength, 2),
            "uses_speed_ramps": style.uses_speed_ramps,
            "slow_mo_factor": round(style.slow_mo_factor, 2),
            "fast_forward_factor": round(style.fast_forward_factor, 2),
            "shake_intensity": round(style.shake_intensity, 2),
            "zoom_punch_scale": round(style.zoom_punch_scale, 2),
            "uses_rgb_split": style.uses_rgb_split,
            "uses_motion_blur": style.uses_motion_blur,
            "uses_letterbox": style.uses_letterbox,
            "uses_vignette": style.uses_vignette,
            "primary_transition": style.primary_transition.value,
            "secondary_transition": style.secondary_transition.value,
            "transition_weights": style.transition_weights,
            "color_grade": {
                "brightness": round(style.color_grade.brightness, 3),
                "contrast": round(style.color_grade.contrast, 3),
                "saturation": round(style.color_grade.saturation, 3),
                "temperature": round(style.color_grade.temperature, 3),
                "gamma": round(style.color_grade.gamma, 3),
            },
            "focus_on_kills": style.focus_on_kills,
            "include_building": style.include_building,
            "skip_looting": style.skip_looting,
            "skip_idle": style.skip_idle,
            "uses_sound_effects": style.uses_sound_effects,
            "sound_effects": style.sound_effects,
        }

    def save_style(self, style: EditingStyle, path: str):
        """Persist a style to JSON."""
        with open(path, "w") as f:
            json.dump(self.style_to_dict(style), f, indent=2)

    def load_style(self, path: str) -> EditingStyle:
        """Load a style from JSON (simplified — maps back to EditingStyle)."""
        with open(path) as f:
            data = json.load(f)
        style = EditingStyle()
        for k, v in data.items():
            if k == "color_grade":
                style.color_grade = ColorGrade(**v)
            elif k == "primary_transition":
                style.primary_transition = TransitionType(v)
            elif k == "secondary_transition":
                style.secondary_transition = TransitionType(v)
            elif hasattr(style, k):
                setattr(style, k, v)
        return style
