"""
FortniteAI Editor — Effects Engine

Applies visual effects to video frames: shake, zoom punch, speed ramps,
colour grading, vignette, letterbox, RGB split, motion blur, flash transitions.
"""
from __future__ import annotations

import logging
import random
from typing import Optional

import cv2
import numpy as np

from app.core.models import ColorGrade, EffectType

logger = logging.getLogger(__name__)


class EffectsEngine:
    """Apply frame-level and clip-level effects."""

    # ------------------------------------------------------------------
    #  Frame-level effects
    # ------------------------------------------------------------------

    @staticmethod
    def apply_color_grade(frame: np.ndarray, grade: ColorGrade) -> np.ndarray:
        """Apply colour grading to a single BGR frame."""
        img = frame.astype(np.float32)

        # Brightness
        img += grade.brightness * 50

        # Contrast
        mean = np.mean(img)
        img = (img - mean) * grade.contrast + mean

        # Gamma
        if grade.gamma != 1.0:
            inv_gamma = 1.0 / max(grade.gamma, 0.1)
            img = np.clip(img, 0, 255)
            img = ((img / 255.0) ** inv_gamma) * 255.0

        # Temperature (shift blue/red)
        if grade.temperature != 0.0:
            shift = grade.temperature * 30
            img[..., 2] += shift    # red
            img[..., 0] -= shift    # blue

        # Saturation
        if grade.saturation != 1.0:
            hsv = cv2.cvtColor(np.clip(img, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
            hsv[..., 1] *= grade.saturation
            hsv[..., 1] = np.clip(hsv[..., 1], 0, 255)
            img = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)

        return np.clip(img, 0, 255).astype(np.uint8)

    @staticmethod
    def apply_vignette(frame: np.ndarray, strength: float = 0.5) -> np.ndarray:
        """Dark vignette around edges."""
        h, w = frame.shape[:2]
        Y, X = np.ogrid[:h, :w]
        cx, cy = w / 2, h / 2
        dist = np.sqrt((X - cx)**2 + (Y - cy)**2)
        max_dist = np.sqrt(cx**2 + cy**2)
        vignette = 1.0 - strength * (dist / max_dist) ** 2
        vignette = np.clip(vignette, 0, 1)
        return (frame.astype(np.float32) * vignette[..., np.newaxis]).astype(np.uint8)

    @staticmethod
    def apply_letterbox(frame: np.ndarray, bar_ratio: float = 0.12) -> np.ndarray:
        """Cinematic black bars top and bottom."""
        h, w = frame.shape[:2]
        bar_h = int(h * bar_ratio)
        result = frame.copy()
        result[:bar_h, :] = 0
        result[-bar_h:, :] = 0
        return result

    @staticmethod
    def apply_shake(frame: np.ndarray, intensity: float = 0.5,
                    seed: Optional[int] = None) -> np.ndarray:
        """Random camera shake (translation)."""
        if seed is not None:
            random.seed(seed)
        h, w = frame.shape[:2]
        max_shift = int(intensity * 5)  # Further reduced from 10 to 5 for subtler effect
        dx = random.randint(-max_shift, max_shift)
        dy = random.randint(-max_shift, max_shift)
        M = np.float32([[1, 0, dx], [0, 1, dy]])
        return cv2.warpAffine(frame, M, (w, h), borderMode=cv2.BORDER_REFLECT)

    @staticmethod
    def apply_zoom_punch(frame: np.ndarray, scale: float = 1.3) -> np.ndarray:
        """Zoom-punch: scale from center."""
        h, w = frame.shape[:2]
        ch, cw = h // 2, w // 2
        M = cv2.getRotationMatrix2D((cw, ch), 0, scale)
        return cv2.warpAffine(frame, M, (w, h), borderMode=cv2.BORDER_REFLECT)

    @staticmethod
    def apply_rgb_split(frame: np.ndarray, offset: int = 5) -> np.ndarray:
        """Chromatic aberration / RGB split effect."""
        result = frame.copy()
        h, w = frame.shape[:2]
        # Shift red channel right
        result[:, offset:, 2] = frame[:, :w-offset, 2]
        # Shift blue channel left
        result[:, :w-offset, 0] = frame[:, offset:, 0]
        return result

    @staticmethod
    def apply_motion_blur(frame: np.ndarray, intensity: float = 15) -> np.ndarray:
        """Directional motion blur."""
        size = max(3, int(intensity))
        kernel = np.zeros((size, size))
        kernel[size // 2, :] = np.ones(size)
        kernel /= size
        return cv2.filter2D(frame, -1, kernel)

    @staticmethod
    def apply_flash(frame: np.ndarray, strength: float = 1.0) -> np.ndarray:
        """White flash overlay."""
        white = np.full_like(frame, 255)
        return cv2.addWeighted(frame, 1.0 - strength, white, strength, 0)

    @staticmethod
    def apply_glitch(frame: np.ndarray, intensity: float = 0.5) -> np.ndarray:
        """Glitch effect: random horizontal slices shifted."""
        result = frame.copy()
        h, w = frame.shape[:2]
        num_slices = max(1, int(intensity * 10))
        for _ in range(num_slices):
            y = random.randint(0, h - 10)
            slice_h = random.randint(3, max(4, int(h * 0.05)))
            shift = random.randint(-int(w * 0.1), int(w * 0.1))
            if y + slice_h >= h:
                continue
            slc = frame[y:y+slice_h, :].copy()
            result[y:y+slice_h, :] = np.roll(slc, shift, axis=1)
        return result

    # ------------------------------------------------------------------
    #  Composite: apply a list of effects to a frame
    # ------------------------------------------------------------------

    def apply_effects(self, frame: np.ndarray, effects: list[EffectType],
                      color_grade: Optional[ColorGrade] = None,
                      shake_intensity: float = 0.5,
                      zoom_scale: float = 1.3,
                      frame_seed: Optional[int] = None) -> np.ndarray:
        """Apply a list of effects to a frame."""
        result = frame.copy()

        for eff in effects:
            if eff == EffectType.SHAKE:
                result = self.apply_shake(result, shake_intensity, seed=frame_seed)
            elif eff == EffectType.ZOOM_PUNCH:
                result = self.apply_zoom_punch(result, zoom_scale)
            elif eff == EffectType.RGB_SPLIT:
                result = self.apply_rgb_split(result)
            elif eff == EffectType.BLUR_MOTION:
                result = self.apply_motion_blur(result)
            elif eff == EffectType.LETTERBOX:
                result = self.apply_letterbox(result)
            elif eff == EffectType.VIGNETTE:
                result = self.apply_vignette(result)
            elif eff == EffectType.COLOR_FLASH:
                result = self.apply_flash(result, 0.6)

        # Colour grading always last
        if color_grade:
            result = self.apply_color_grade(result, color_grade)

        return result

    # ------------------------------------------------------------------
    #  Transition frames
    # ------------------------------------------------------------------

    def generate_transition_frames(self, from_frame: np.ndarray,
                                    to_frame: np.ndarray,
                                    transition_type: str,
                                    num_frames: int = 6) -> list[np.ndarray]:
        """Generate intermediate frames for a transition."""
        frames = []

        for i in range(num_frames):
            t = (i + 1) / num_frames  # 0→1

            if transition_type == "flash":
                if t < 0.5:
                    f = self.apply_flash(from_frame, t * 2)
                else:
                    f = self.apply_flash(to_frame, (1.0 - t) * 2)

            elif transition_type == "whip_pan":
                blur_amt = 30 * (1.0 - abs(t - 0.5) * 2)
                if t < 0.5:
                    f = self.apply_motion_blur(from_frame, blur_amt + 3)
                else:
                    f = self.apply_motion_blur(to_frame, blur_amt + 3)

            elif transition_type in ("zoom_in", "zoom_out"):
                scale = 1.0 + t * 0.8 if transition_type == "zoom_in" else 1.8 - t * 0.8
                if t < 0.5:
                    f = self.apply_zoom_punch(from_frame, scale)
                else:
                    f = self.apply_zoom_punch(to_frame, 2.0 - scale + 0.2)

            elif transition_type == "glitch":
                if t < 0.5:
                    f = self.apply_glitch(from_frame, t * 2)
                else:
                    f = self.apply_glitch(to_frame, (1.0 - t) * 2)

            elif transition_type == "fade":
                f = cv2.addWeighted(from_frame, 1.0 - t, to_frame, t, 0)

            elif transition_type == "spin":
                h, w = from_frame.shape[:2]
                angle = t * 180
                M = cv2.getRotationMatrix2D((w//2, h//2), angle, 1.0 + t * 0.3)
                if t < 0.5:
                    f = cv2.warpAffine(from_frame, M, (w, h))
                else:
                    M2 = cv2.getRotationMatrix2D((w//2, h//2), angle - 180, 1.3 - t * 0.3)
                    f = cv2.warpAffine(to_frame, M2, (w, h))
            else:
                # Hard cut
                f = to_frame if t > 0.5 else from_frame

            frames.append(f)

        return frames
