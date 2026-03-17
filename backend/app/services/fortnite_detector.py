"""
FortniteAI Editor — Fortnite Scene Detector

Detects Fortnite-specific events in raw gameplay footage:
eliminations, knocks, building, editing, storm, victory royale, etc.

Uses a combination of:
  - Colour histogram analysis (kill-feed red, storm purple, etc.)
  - Template matching for HUD elements
  - Motion energy for action detection
  - Text region analysis for the kill-feed area
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional, Callable

import cv2
import numpy as np

from app.core.models import FortniteEvent

logger = logging.getLogger(__name__)


@dataclass
class DetectedMoment:
    """A single detected gameplay moment."""
    start_time: float
    end_time: float
    event: FortniteEvent
    confidence: float = 0.5
    importance: float = 0.5        # editing priority 0-1


class FortniteDetector:
    """Detect key Fortnite gameplay moments from raw footage."""

    # Approximate HUD regions (normalised 0-1 for any resolution)
    # Kill feed: top-left area
    KILL_FEED_REGION = (0.0, 0.0, 0.55, 0.30)    # x1, y1, x2, y2
    # Elimination banner: center top
    ELIM_BANNER_REGION = (0.25, 0.10, 0.75, 0.30)
    # Health/shield bar: bottom center
    HEALTH_REGION = (0.30, 0.90, 0.70, 1.0)
    # Mini-map: top-right
    MINIMAP_REGION = (0.78, 0.0, 1.0, 0.25)
    # Victory royale: center
    VICTORY_REGION = (0.20, 0.20, 0.80, 0.60)

    # Colour ranges (HSV) for detection
    # Kill-feed skull / elimination text tends to be white/yellow
    ELIM_COLORS_LOW = np.array([0, 0, 200])
    ELIM_COLORS_HIGH = np.array([30, 80, 255])

    # Storm is purple-ish
    STORM_LOW = np.array([120, 40, 40])
    STORM_HIGH = np.array([160, 255, 200])

    # Victory Royale golden text
    VICTORY_LOW = np.array([15, 100, 150])
    VICTORY_HIGH = np.array([35, 255, 255])

    def __init__(self, progress_cb: Optional[Callable[[float, str], None]] = None):
        self.progress_cb = progress_cb or (lambda p, m: None)

    def detect(self, video_path: str) -> list[DetectedMoment]:
        """Scan a raw Fortnite gameplay video and return detected moments."""
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            logger.error("Cannot open video: %s", video_path)
            return []

        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration = total_frames / fps

        # Sample every ~0.25 seconds for speed
        sample_interval = max(1, int(fps * 0.25))
        logger.info("Scanning %s: %.1fs, %d frames, sampling every %d",
                     video_path, duration, total_frames, sample_interval)

        frame_events: list[tuple[float, FortniteEvent, float]] = []
        prev_gray = None
        frame_idx = 0

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if frame_idx % sample_interval == 0:
                t = frame_idx / fps
                pct = (frame_idx / max(total_frames, 1)) * 100
                if frame_idx % (sample_interval * 20) == 0:
                    self.progress_cb(pct, f"Scanning footage... {t:.0f}s / {duration:.0f}s")

                h, w = frame.shape[:2]
                small = cv2.resize(frame, (640, 360))
                sh, sw = small.shape[:2]
                hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

                event, conf = self._classify_frame(hsv, gray, small, prev_gray, sh, sw)
                frame_events.append((t, event, conf))
                prev_gray = gray

            frame_idx += 1

        cap.release()

        # Merge consecutive same-event frames into moments
        moments = self._merge_events(frame_events)
        self._assign_importance(moments)

        logger.info("Detected %d moments in %s", len(moments), video_path)
        return moments

    def _classify_frame(self, hsv, gray, bgr, prev_gray, h: int, w: int
                        ) -> tuple[FortniteEvent, float]:
        """Classify a single frame into a FortniteEvent."""
        scores: dict[FortniteEvent, float] = {}

        # --- Elimination detection (BOOSTED for max sensitivity) ---
        kf = self._crop_region(hsv, h, w, self.KILL_FEED_REGION)
        elim_mask = cv2.inRange(kf, self.ELIM_COLORS_LOW, self.ELIM_COLORS_HIGH)
        elim_ratio = np.mean(elim_mask) / 255.0

        eb = self._crop_region(hsv, h, w, self.ELIM_BANNER_REGION)
        banner_mask = cv2.inRange(eb, self.ELIM_COLORS_LOW, self.ELIM_COLORS_HIGH)
        banner_ratio = np.mean(banner_mask) / 255.0

        # Increased sensitivity: higher weight on both regions, boosted multiplier
        elim_score = elim_ratio * 0.7 + banner_ratio * 0.5
        scores[FortniteEvent.ELIMINATION] = min(elim_score * 12, 1.0)  # Increased from 8 to 12

        # --- Victory Royale ---
        vr = self._crop_region(hsv, h, w, self.VICTORY_REGION)
        vr_mask = cv2.inRange(vr, self.VICTORY_LOW, self.VICTORY_HIGH)
        vr_ratio = np.mean(vr_mask) / 255.0
        scores[FortniteEvent.VICTORY_ROYALE] = min(vr_ratio * 5, 1.0)

        # --- Storm ---
        storm_mask = cv2.inRange(hsv, self.STORM_LOW, self.STORM_HIGH)
        storm_ratio = np.mean(storm_mask) / 255.0
        scores[FortniteEvent.STORM] = min(storm_ratio * 3, 1.0)

        # --- Motion-based: building / editing / combat ---
        if prev_gray is not None:
            flow = cv2.calcOpticalFlowFarneback(
                prev_gray, gray, None, 0.5, 1, 15, 3, 5, 1.2, 0
            )
            motion = np.mean(np.sqrt(flow[..., 0]**2 + flow[..., 1]**2))

            # High vertical motion + structures = building
            vert_motion = np.mean(np.abs(flow[..., 1]))
            if vert_motion > 4.0 and motion > 5.0:
                scores[FortniteEvent.BUILDING] = min(vert_motion / 8.0, 1.0)
                scores[FortniteEvent.EDITING] = min(vert_motion / 12.0, 0.8)
            elif motion > 5.0:  # Lowered from 6.0 to catch more combat
                # Fast motion = probably combat/action - boost elimination signal!
                scores[FortniteEvent.ELIMINATION] = max(
                    scores.get(FortniteEvent.ELIMINATION, 0),
                    min(motion / 12.0, 0.75)  # Increased sensitivity from /15.0
                )
            elif motion < 1.0:
                scores[FortniteEvent.IDLE] = 0.8
            else:
                scores[FortniteEvent.ROTATING] = min(motion / 5.0, 0.5)

        # --- Low motion / inventory = looting ---
        brightness = np.mean(gray)
        if brightness < 50:
            scores[FortniteEvent.STORM] = max(
                scores.get(FortniteEvent.STORM, 0), 0.4
            )

        # Pick highest scoring event
        if not scores:
            return FortniteEvent.IDLE, 0.3

        best_event = max(scores, key=lambda e: scores[e])
        best_conf = scores[best_event]

        # Minimum confidence threshold
        if best_conf < 0.15:
            return FortniteEvent.IDLE, 0.3

        return best_event, best_conf

    def _crop_region(self, img, h: int, w: int, region: tuple) -> np.ndarray:
        """Crop a normalised region from an image."""
        x1, y1, x2, y2 = region
        return img[int(y1*h):int(y2*h), int(x1*w):int(x2*w)]

    def _merge_events(self, frame_events: list[tuple[float, FortniteEvent, float]]
                      ) -> list[DetectedMoment]:
        """Merge consecutive same-type frame detections into moments."""
        if not frame_events:
            return []

        moments: list[DetectedMoment] = []
        current_event = frame_events[0][1]
        start_time = frame_events[0][0]
        confidences = [frame_events[0][2]]

        for t, event, conf in frame_events[1:]:
            if event == current_event:
                confidences.append(conf)
            else:
                moments.append(DetectedMoment(
                    start_time=start_time,
                    end_time=t,
                    event=current_event,
                    confidence=float(np.mean(confidences)),
                ))
                current_event = event
                start_time = t
                confidences = [conf]

        # Final segment
        if frame_events:
            moments.append(DetectedMoment(
                start_time=start_time,
                end_time=frame_events[-1][0] + 0.25,
                event=current_event,
                confidence=float(np.mean(confidences)),
            ))

        return moments

    def _assign_importance(self, moments: list[DetectedMoment]):
        """Assign editing importance scores to moments."""
        importance_map = {
            FortniteEvent.ELIMINATION: 2.5,      # MASSIVELY boosted for kill focus
            FortniteEvent.VICTORY_ROYALE: 2.0,   # Victory is also critical
            FortniteEvent.KNOCKED: 1.8,          # Knock is high priority too
            FortniteEvent.BUILDING: 0.4,         # Lowered to prioritize kills
            FortniteEvent.EDITING: 0.45,
            FortniteEvent.DAMAGE_TAKEN: 0.3,     # Lowered
            FortniteEvent.STORM: 0.2,
            FortniteEvent.ROTATING: 0.1,
            FortniteEvent.LOOTING: 0.05,
            FortniteEvent.IDLE: 0.02,
        }
        for m in moments:
            base = importance_map.get(m.event, 0.3)
            m.importance = base * m.confidence
