"""
FortniteAI Editor — Video Editor (Orchestrator)

Takes raw Fortnite gameplay + learned EditingStyle + optional music
and produces a fully edited video.

Pipeline:
  1. Detect Fortnite moments in raw footage
  2. Score and select clips based on style preferences
  3. Build an edit timeline (clip order, speed, transitions, effects)
  4. Sync to music beats if provided
  5. Render the final video with effects
"""
from __future__ import annotations

import logging
import os
import random
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from app.core.config import OUTPUT_DIR, TEMP_DIR, OUTPUT_FPS, OUTPUT_BITRATE, OUTPUT_RESOLUTION
from app.core.models import (
    EditingStyle, EditTimeline, TimelineClip, TransitionType, EffectType,
    FortniteEvent, ProjectStatus
)
from app.services.fortnite_detector import FortniteDetector, DetectedMoment
from app.services.audio_analyzer import AudioAnalyzer
from app.services.effects_engine import EffectsEngine

logger = logging.getLogger(__name__)


class VideoEditor:
    """Orchestrates the full AI editing pipeline."""

    def __init__(self, progress_cb: Optional[Callable[[float, str], None]] = None):
        self.progress_cb = progress_cb or (lambda p, m: None)
        self.detector = FortniteDetector()
        self.audio = AudioAnalyzer()
        self.effects = EffectsEngine()

    # ==================================================================
    #  Main entry point
    # ==================================================================

    def edit(self, raw_footage_path: str, style: EditingStyle,
             music_path: Optional[str] = None,
             target_duration: Optional[float] = None) -> str:
        """
        Full editing pipeline. Returns path to the rendered video file.
        """
        # --- Phase 1: Detect moments (0–25%) ---
        self.progress_cb(0, "Scanning raw footage for Fortnite moments...")
        moments = self.detector.detect(raw_footage_path)
        self.progress_cb(25, f"Found {len(moments)} moments")

        # --- Phase 2: Build timeline (25–40%) ---
        self.progress_cb(28, "Selecting best clips...")
        beat_times = []
        if music_path:
            self.progress_cb(30, "Analysing music beats...")
            beat_times = self.audio.detect_beats(music_path)

        timeline = self._build_timeline(
            moments, style, beat_times, raw_footage_path,
            target_duration=target_duration
        )
        if not timeline.clips:
            self.progress_cb(35, "No strong moments found, building fallback timeline...")
            timeline = self._build_fallback_timeline(raw_footage_path, style, target_duration)
        timeline.music_path = music_path
        timeline.beat_times = beat_times
        timeline.style = style
        self.progress_cb(40, f"Timeline: {len(timeline.clips)} clips, "
                              f"{timeline.total_duration:.1f}s")

        # --- Phase 3: Render (40–95%) ---
        self.progress_cb(42, "Rendering video...")
        output_path = self._render(raw_footage_path, timeline, style)

        # --- Phase 4: Mux audio (95–100%) ---
        if music_path or style.uses_sound_effects:
            self.progress_cb(95, "Mixing audio track...")
            output_path = self._mux_audio(output_path, music_path, timeline)

        if not output_path or not os.path.exists(output_path) or os.path.getsize(output_path) <= 0:
            raise RuntimeError("Rendered output file was not created")

        self.progress_cb(100, "Done!")
        return output_path

    # ==================================================================
    #  Timeline construction
    # ==================================================================

    def _build_timeline(self, moments: list[DetectedMoment],
                        style: EditingStyle,
                        beat_times: list[float],
                        source_path: str,
                        target_duration: Optional[float] = None
                        ) -> EditTimeline:
        """Select clips and arrange them into a timeline."""
        # Filter by style preferences
        filtered = self._filter_moments(moments, style)

        # Sort by CHRONOLOGICAL order (preserve sequence of eliminations from footage)
        filtered.sort(key=lambda m: m.start_time)

        # Determine target duration
        if target_duration is None:
            # Auto: sum of all moments to ensure we include everything
            total_action = sum(m.end_time - m.start_time for m in filtered)
            target_duration = min(max(total_action * 1.2, 45), 300)  # 45-300s, 20% padding

        # Build clips
        clips: list[TimelineClip] = []
        timeline_cursor = 0.0

        for moment in filtered:
            if timeline_cursor >= target_duration:
                break

            # Determine clip duration (based on style)
            raw_dur = moment.end_time - moment.start_time
            
            # EXTEND kill clips significantly - 1.8x longer to show full context
            if moment.event in (FortniteEvent.ELIMINATION, FortniteEvent.KNOCKED):
                clip_dur = min(raw_dur, style.avg_clip_duration * 1.8 + 
                              random.gauss(0, style.clip_duration_variance * 0.5))
            else:
                clip_dur = min(raw_dur, style.avg_clip_duration * 1.3 + 
                              random.gauss(0, style.clip_duration_variance * 0.5))
            clip_dur = max(0.5, clip_dur)

            # Start time: center on the moment
            mid = (moment.start_time + moment.end_time) / 2
            src_start = max(0, mid - clip_dur / 2)
            src_end = src_start + clip_dur

            # Speed - ALWAYS normal speed (1.0) for consistent playback
            # User must explicitly enable slow-motion in custom instructions
            speed = 1.0

            # Effective duration on timeline
            effective_dur = clip_dur / speed

            # Pick transition
            transition = self._pick_transition(style)

            # Pick effects for this clip
            clip_effects = self._pick_effects(style, moment.event)

            clip = TimelineClip(
                source_start=src_start,
                source_end=src_end,
                timeline_start=timeline_cursor,
                speed=speed,
                transition_in=transition,
                effects=clip_effects,
                event_type=moment.event,
                importance=moment.importance,
            )
            clips.append(clip)
            timeline_cursor += effective_dur

        # Beat-sync snap: adjust clip boundaries to nearest beats
        if beat_times and style.beat_sync_strength > 0.2:
            clips = self._snap_to_beats(clips, beat_times, style.beat_sync_strength)
            if clips:
                timeline_cursor = clips[-1].timeline_start + (
                    (clips[-1].source_end - clips[-1].source_start) / clips[-1].speed
                )

        timeline = EditTimeline(
            clips=clips,
            total_duration=timeline_cursor,
        )
        return timeline

    def _build_fallback_timeline(self, source_path: str, style: EditingStyle,
                                 target_duration: Optional[float] = None) -> EditTimeline:
        """Fallback timeline using the beginning of the source video when detection is sparse."""
        cap = cv2.VideoCapture(source_path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        total_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        duration = (total_frames / fps) if fps > 0 and total_frames > 0 else 10.0
        cap.release()

        clip_duration = min(max(target_duration or 8.0, 3.0), max(duration, 3.0), 15.0)
        clip = TimelineClip(
            source_start=0.0,
            source_end=clip_duration,
            timeline_start=0.0,
            speed=1.0,
            transition_in=TransitionType.CUT,
            effects=[],
            event_type=FortniteEvent.ELIMINATION if style.focus_on_kills else FortniteEvent.ROTATING,
            importance=1.0,
        )
        return EditTimeline(
            clips=[clip],
            total_duration=clip_duration,
        )

    def _filter_moments(self, moments: list[DetectedMoment],
                        style: EditingStyle) -> list[DetectedMoment]:
        """Filter moments based on style preferences."""
        result = []
        for m in moments:
            if style.skip_idle and m.event == FortniteEvent.IDLE:
                continue
            if style.skip_looting and m.event == FortniteEvent.LOOTING:
                continue
            if not style.include_building and m.event == FortniteEvent.BUILDING:
                continue
            # ALWAYS keep eliminations, knocks, and victory royales - these are the focus!
            if m.event in (FortniteEvent.ELIMINATION, FortniteEvent.KNOCKED, FortniteEvent.VICTORY_ROYALE):
                result.append(m)
                continue
            # Much stricter threshold for non-kill moments
            if m.importance > 0.35:
                result.append(m)
        return result

    def _pick_transition(self, style: EditingStyle) -> TransitionType:
        """Weighted random transition pick based on style."""
        types = list(style.transition_weights.keys())
        weights = [max(0.0, float(w)) for w in style.transition_weights.values()]
        if not types:
            return TransitionType.CUT
        if sum(weights) <= 0:
            return TransitionType.CUT
        chosen = random.choices(types, weights=weights, k=1)[0]
        try:
            return TransitionType(chosen)
        except ValueError:
            return TransitionType.CUT

    def _pick_effects(self, style: EditingStyle,
                      event: FortniteEvent) -> list[EffectType]:
        """Select effects for a clip based on style + event type."""
        effects: list[EffectType] = []

        is_action = event in (
            FortniteEvent.ELIMINATION, FortniteEvent.KNOCKED,
            FortniteEvent.BUILDING, FortniteEvent.EDITING
        )

        if is_action and style.shake_intensity > 0.3:
            effects.append(EffectType.SHAKE)

        if event == FortniteEvent.ELIMINATION and style.zoom_punch_scale > 1.05:
            effects.append(EffectType.ZOOM_PUNCH)

        if style.uses_rgb_split and is_action and random.random() < 0.3:
            effects.append(EffectType.RGB_SPLIT)

        if style.uses_motion_blur and event in (FortniteEvent.BUILDING, FortniteEvent.ROTATING):
            effects.append(EffectType.BLUR_MOTION)

        if style.uses_letterbox:
            effects.append(EffectType.LETTERBOX)

        if style.uses_vignette:
            effects.append(EffectType.VIGNETTE)

        # Speed ramp effects
        if style.uses_speed_ramps and event == FortniteEvent.ELIMINATION:
            effects.append(EffectType.SPEED_RAMP_SLOW)

        return effects

    def _snap_to_beats(self, clips: list[TimelineClip],
                       beat_times: list[float],
                       strength: float) -> list[TimelineClip]:
        """Snap clip starts to nearest beat times."""
        if not beat_times:
            return clips

        beat_arr = np.array(beat_times)
        cursor = 0.0

        for clip in clips:
            # Find nearest beat
            dists = np.abs(beat_arr - cursor)
            nearest_idx = np.argmin(dists)
            nearest_beat = beat_times[nearest_idx]

            # Snap if close enough (weighted by strength)
            max_snap = 0.3  # max snap distance in seconds
            if dists[nearest_idx] < max_snap:
                clip.timeline_start = cursor + (nearest_beat - cursor) * strength
            else:
                clip.timeline_start = cursor

            effective_dur = (clip.source_end - clip.source_start) / clip.speed
            cursor = clip.timeline_start + effective_dur

        return clips

    # ==================================================================
    #  Rendering
    # ==================================================================

    def _render(self, source_path: str, timeline: EditTimeline,
                style: EditingStyle) -> str:
        """Render the timeline to a video file."""
        cap = cv2.VideoCapture(source_path)
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open source video: {source_path}")

        src_fps = cap.get(cv2.CAP_PROP_FPS) or 30
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        # Parse output resolution (e.g., "1920x1080")
        res_parts = OUTPUT_RESOLUTION.split('x')
        out_w = int(res_parts[0]) if len(res_parts) > 0 else src_w
        out_h = int(res_parts[1]) if len(res_parts) > 1 else src_h
        # Ensure aspect ratio is maintained
        src_ratio = src_w / src_h
        out_ratio = out_w / out_h
        if abs(src_ratio - out_ratio) > 0.01:
            # Scale height to match source aspect
            out_h = int(out_w / src_ratio)

        out_fps = max(60, OUTPUT_FPS)  # Ensure at least 60 FPS
        min_output_seconds = 3.0
        min_output_frames = int(out_fps * min_output_seconds)
        output_path = str(OUTPUT_DIR / f"edit_{timeline.timeline_id}.mp4")
        temp_path = str(TEMP_DIR / f"temp_{timeline.timeline_id}.avi")

        fourcc = cv2.VideoWriter_fourcc(*'XVID')
        writer = cv2.VideoWriter(temp_path, fourcc, out_fps, (out_w, out_h))
        if not writer.isOpened():
            cap.release()
            raise RuntimeError("Video writer could not be opened for rendering")

        total_clips = len(timeline.clips)
        prev_last_frame = None
        last_written_frame = None
        frames_written = 0

        for ci, clip in enumerate(timeline.clips):
            clip_pct = 40 + (ci / max(total_clips, 1)) * 53  # 40–93%
            self.progress_cb(clip_pct,
                             f"Rendering clip {ci+1}/{total_clips} "
                             f"({clip.event_type.value})")

            # Read source frames for this clip
            src_start_frame = int(clip.source_start * src_fps)
            src_end_frame = int(clip.source_end * src_fps)

            cap.set(cv2.CAP_PROP_POS_FRAMES, src_start_frame)

            # Calculate output frame count
            clip_duration = (clip.source_end - clip.source_start) / clip.speed
            out_frame_count = max(1, int(clip_duration * out_fps))

            # Read all source frames for this clip
            src_frames = []
            for _ in range(src_end_frame - src_start_frame + 1):
                ret, frame = cap.read()
                if not ret:
                    break
                # Scale to output resolution immediately
                frame = cv2.resize(frame, (out_w, out_h), interpolation=cv2.INTER_LANCZOS4)
                src_frames.append(frame)

            if not src_frames:
                continue

            # Transition frames
            if prev_last_frame is not None and clip.transition_in != TransitionType.CUT:
                trans_frames = self.effects.generate_transition_frames(
                    prev_last_frame, src_frames[0],
                    clip.transition_in.value,
                    num_frames=max(2, int(out_fps * 0.15))
                )
                for tf in trans_frames:
                    writer.write(tf)
                    frames_written += 1
                    last_written_frame = tf

            # Map output frames to source frames (speed ramp)
            for out_i in range(out_frame_count):
                # Source frame index (interpolated for speed)
                src_idx = int((out_i / max(out_frame_count, 1)) * (len(src_frames) - 1))
                src_idx = min(src_idx, len(src_frames) - 1)
                frame = src_frames[src_idx].copy()

                # Apply effects
                clip_effects_no_speed = [e for e in clip.effects
                                         if e not in (EffectType.SPEED_RAMP_SLOW,
                                                      EffectType.SPEED_RAMP_FAST)]

                frame = self.effects.apply_effects(
                    frame,
                    clip_effects_no_speed,
                    color_grade=style.color_grade,
                    shake_intensity=style.shake_intensity,
                    zoom_scale=style.zoom_punch_scale,
                    frame_seed=out_i,
                )

                writer.write(frame)
                frames_written += 1
                last_written_frame = frame

            if src_frames:
                prev_last_frame = src_frames[-1]

        if frames_written > 0 and frames_written < min_output_frames and last_written_frame is not None:
            pad_count = min_output_frames - frames_written
            self.progress_cb(75, f"Extending short render to minimum duration ({min_output_seconds:.0f}s)...")
            for _ in range(pad_count):
                writer.write(last_written_frame)
                frames_written += 1

        if frames_written == 0:
            self.progress_cb(60, "Source video had no usable clip frames, building fallback still video...")
            fallback_frames = self._build_emergency_fallback_frames(source_path, out_w, out_h, out_fps)
            if not fallback_frames:
                writer.release()
                cap.release()
                raise RuntimeError("Could not render any frames from the source video")
            for frame in fallback_frames:
                writer.write(frame)
                frames_written += 1

        writer.release()
        cap.release()

        if frames_written <= 0 or not self._has_video_frames(temp_path):
            raise RuntimeError("Rendered file contains no video frames")

        # Re-encode with ffmpeg for better compression and quality
        try:
            cmd = [
                "ffmpeg", "-y",
                "-i", temp_path,
                "-c:v", "libx264", "-b:v", "25M",  # Increased from 12M for better quality
                "-preset", "medium",  # Better quality than 'fast'
                "-crf", "18",  # Lower CRF (0-51) = better quality, 18 is high quality
                "-pix_fmt", "yuv420p",
                output_path
            ]
            subprocess.run(cmd, capture_output=True, check=True, timeout=600)
            os.remove(temp_path)
        except Exception as e:
            logger.warning("FFmpeg re-encode failed, using raw output: %s", e)
            # Fall back to the raw AVI
            os.rename(temp_path, output_path.replace('.mp4', '.avi'))
            output_path = output_path.replace('.mp4', '.avi')

        if not self._has_video_frames(output_path):
            raise RuntimeError("Final rendered output contains no readable video frames")

        return output_path

    def _build_emergency_fallback_frames(self, source_path: str, out_w: int, out_h: int,
                                         out_fps: int) -> list[np.ndarray]:
        """Create a short valid video by repeating the first readable frame."""
        cap = cv2.VideoCapture(source_path)
        first_frame = None
        try:
            for _ in range(30):
                ret, frame = cap.read()
                if ret and frame is not None:
                    first_frame = frame
                    break
        finally:
            cap.release()

        if first_frame is None:
            return []

        first_frame = cv2.resize(first_frame, (out_w, out_h), interpolation=cv2.INTER_LANCZOS4)
        duration_seconds = 3
        return [first_frame.copy() for _ in range(max(1, out_fps * duration_seconds))]

    def _has_video_frames(self, path: str) -> bool:
        """Check whether a rendered file contains at least one readable frame."""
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

    # ==================================================================
    #  Audio muxing with SFX
    # ==================================================================

    def _mux_audio(self, video_path: str, music_path: Optional[str],
                   timeline: EditTimeline) -> str:
        """Mix music track and sound effects onto the rendered video."""
        output = video_path.replace('.mp4', '_final.mp4').replace('.avi', '_final.mp4')
        duration = timeline.total_duration
        style = timeline.style
        
        # If no music and no SFX, just return
        if not music_path and not (style and style.uses_sound_effects):
            return video_path
        
        # Simple case: only music, no SFX
        if music_path and not (style and style.uses_sound_effects):
            return self._mux_music_only(video_path, music_path, duration)
        
        # Complex case: mix music + SFX
        if style and style.uses_sound_effects:
            return self._mux_with_sfx(video_path, music_path, timeline)
        
        return video_path

    def _mux_music_only(self, video_path: str, music_path: str, duration: float) -> str:
        """Simple music mux without SFX."""
        output = video_path.replace('.mp4', '_final.mp4').replace('.avi', '_final.mp4')
        try:
            cmd = [
                "ffmpeg", "-y",
                "-i", video_path,
                "-i", music_path,
                "-t", str(duration),
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k",
                "-map", "0:v:0", "-map", "1:a:0",
                "-shortest",
                output
            ]
            subprocess.run(cmd, capture_output=True, check=True, timeout=300)

            if os.path.exists(video_path) and video_path != output:
                os.remove(video_path)
            return output
        except Exception as e:
            logger.warning("Audio mux failed: %s", e)
            return video_path

    def _mux_with_sfx(self, video_path: str, music_path: Optional[str],
                     timeline: EditTimeline) -> str:
        """Mix music and sound effects based on timeline events."""
        output = video_path.replace('.mp4', '_final.mp4').replace('.avi', '_final.mp4')
        style = timeline.style
        
        if not style or not style.sound_effects:
            return self._mux_music_only(video_path, music_path, timeline.total_duration) if music_path else video_path
        
        # Build list of SFX to apply based on timeline clips
        sfx_timeline = self._build_sfx_timeline(timeline)
        
        if not sfx_timeline and music_path:
            return self._mux_music_only(video_path, music_path, timeline.total_duration)
        
        # Create a mixed audio track using ffmpeg complex filters
        try:
            temp_audio = str(TEMP_DIR / f"audio_mix_{timeline.timeline_id}.wav")
            
            # Build ffmpeg command with complex filter
            inputs = []
            if music_path:
                inputs.extend(["-i", music_path])
            
            # Add all SFX inputs
            sfx_inputs = []
            for sfx_path, _ in sfx_timeline:
                if os.path.exists(sfx_path):
                    inputs.extend(["-i", sfx_path])
                    sfx_inputs.append(sfx_path)
            
            if not sfx_inputs and not music_path:
                return video_path
            
            # Build filter_complex for mixing
            filter_parts = []
            input_idx = 0
            
            # Start with music if present
            if music_path:
                base_audio = f"[{input_idx}:a]"
                input_idx += 1
            else:
                # Create silence as base
                base_audio = "anullsrc=channel_layout=stereo:sample_rate=44100"
                filter_parts.append(f"{base_audio}[base];")
                base_audio = "[base]"
            
            # Mix in each SFX at its timestamp
            current_mix = base_audio
            for i, (sfx_path, timestamp) in enumerate(sfx_timeline):
                if sfx_path not in sfx_inputs:
                    continue
                sfx_idx = sfx_inputs.index(sfx_path) + (1 if music_path else 0)
                next_mix = f"[mix{i}]"
                # Delay and overlay the SFX
                filter_parts.append(
                    f"[{sfx_idx}:a]adelay={int(timestamp*1000)}|{int(timestamp*1000)}[sfx{i}];"
                )
                filter_parts.append(
                    f"{current_mix}[sfx{i}]amix=inputs=2:duration=longest:dropout_transition=0[mix{i}];"
                )
                current_mix = next_mix
            
            # Remove trailing semicolon
            filter_complex = "".join(filter_parts).rstrip(";")
            
            # Generate mixed audio
            cmd = ["ffmpeg", "-y"] + inputs + [
                "-filter_complex", filter_complex,
                "-t", str(timeline.total_duration),
                "-ac", "2", "-ar", "44100",
                temp_audio
            ]
            
            result = subprocess.run(cmd, capture_output=True, timeout=300)
            if result.returncode != 0:
                logger.warning("SFX mixing failed, falling back to music only")
                if music_path:
                    return self._mux_music_only(video_path, music_path, timeline.total_duration)
                return video_path
            
            # Mux the mixed audio with video
            cmd_final = [
                "ffmpeg", "-y",
                "-i", video_path,
                "-i", temp_audio,
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k",
                "-map", "0:v:0", "-map", "1:a:0",
                "-shortest",
                output
            ]
            subprocess.run(cmd_final, capture_output=True, check=True, timeout=300)
            
            # Cleanup
            if os.path.exists(temp_audio):
                os.remove(temp_audio)
            if os.path.exists(video_path) and video_path != output:
                os.remove(video_path)
            
            return output
            
        except Exception as e:
            logger.warning("SFX mixing failed: %s", e)
            if music_path:
                return self._mux_music_only(video_path, music_path, timeline.total_duration)
            return video_path

    def _build_sfx_timeline(self, timeline: EditTimeline) -> list[tuple[str, float]]:
        """Build a list of (sfx_path, timestamp) pairs based on timeline events."""
        style = timeline.style
        if not style or not style.sound_effects:
            return []
        
        sfx_timeline: list[tuple[str, float]] = []
        
        for clip in timeline.clips:
            # Pick an SFX based on the clip's event type
            sfx_path = None
            
            if clip.event_type in (FortniteEvent.ELIMINATION, FortniteEvent.KNOCKED):
                # Use impact SFX for kills
                if "impact" in style.sound_effects and style.sound_effects["impact"]:
                    sfx_path = random.choice(style.sound_effects["impact"])
            
            # Add transition SFX if appropriate
            if clip.transition_in != TransitionType.CUT:
                if "transition" in style.sound_effects and style.sound_effects["transition"]:
                    trans_sfx = random.choice(style.sound_effects["transition"])
                    # Add slightly before clip start
                    sfx_timeline.append((trans_sfx, max(0, clip.timeline_start - 0.05)))
            
            # Add the main event SFX
            if sfx_path:
                # Add at clip start or slightly into it
                sfx_timeline.append((sfx_path, clip.timeline_start + 0.1))
        
        return sfx_timeline

