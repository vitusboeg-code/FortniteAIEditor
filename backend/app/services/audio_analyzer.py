"""
FortniteAI Editor — Audio Analyzer

Beat detection, tempo estimation, energy analysis, and sound effect extraction
for music-synced editing.
"""
from __future__ import annotations

import logging
import subprocess
import tempfile
import os
import uuid
from pathlib import Path
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


class AudioAnalyzer:
    """Extracts audio features: beats, energy, tempo."""

    def extract_audio(self, video_path: str, out_path: Optional[str] = None) -> str:
        """Extract audio track from a video file to WAV using ffmpeg."""
        if out_path is None:
            out_path = tempfile.mktemp(suffix=".wav")
        cmd = [
            "ffmpeg", "-y", "-i", video_path,
            "-vn", "-acodec", "pcm_s16le", "-ar", "22050", "-ac", "1",
            out_path
        ]
        try:
            subprocess.run(cmd, capture_output=True, check=True, timeout=120)
        except Exception as e:
            logger.warning("Audio extraction failed: %s", e)
            raise
        return out_path

    def detect_beats(self, video_or_audio_path: str) -> list[float]:
        """Detect beat times (in seconds) from a video or audio file."""
        try:
            import librosa
        except ImportError:
            logger.warning("librosa not installed — returning empty beats")
            return []

        # If it's a video, extract audio first
        path = video_or_audio_path
        if Path(path).suffix.lower() in ('.mp4', '.mov', '.avi', '.mkv', '.webm'):
            try:
                path = self.extract_audio(path)
            except Exception:
                return []

        try:
            y, sr = librosa.load(path, sr=22050, mono=True)
            tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
            beat_times = librosa.frames_to_time(beat_frames, sr=sr)
            return beat_times.tolist()
        except Exception as e:
            logger.warning("Beat detection failed: %s", e)
            return []

    def get_tempo(self, video_or_audio_path: str) -> float:
        """Estimate BPM of the audio track."""
        try:
            import librosa
        except ImportError:
            return 120.0

        path = video_or_audio_path
        if Path(path).suffix.lower() in ('.mp4', '.mov', '.avi', '.mkv', '.webm'):
            try:
                path = self.extract_audio(path)
            except Exception:
                return 120.0

        try:
            y, sr = librosa.load(path, sr=22050, mono=True)
            tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
            return float(tempo) if np.isscalar(tempo) else float(tempo[0])
        except Exception:
            return 120.0

    def get_energy_envelope(self, video_or_audio_path: str, hop_length: int = 512) -> tuple[np.ndarray, float]:
        """Return RMS energy envelope and the sample rate."""
        try:
            import librosa
        except ImportError:
            return np.array([0.5]), 22050 / hop_length

        path = video_or_audio_path
        if Path(path).suffix.lower() in ('.mp4', '.mov', '.avi', '.mkv', '.webm'):
            try:
                path = self.extract_audio(path)
            except Exception:
                return np.array([0.5]), 22050 / hop_length

        try:
            y, sr = librosa.load(path, sr=22050, mono=True)
            rms = librosa.feature.rms(y=y, hop_length=hop_length)[0]
            time_sr = sr / hop_length
            return rms, time_sr
        except Exception:
            return np.array([0.5]), 22050 / hop_length

    def detect_sound_effects(self, video_path: str, cut_times: list[float], 
                            sfx_dir: str, style_id: str) -> dict[str, list[str]]:
        """
        Detect and extract sound effects from video, categorizing them by timing.
        Returns dict mapping event type to list of extracted SFX file paths.
        """
        try:
            import librosa
            import soundfile as sf
        except ImportError:
            logger.warning("librosa/soundfile not installed — skipping SFX extraction")
            return {}

        # Extract audio from video
        try:
            audio_path = self.extract_audio(video_path)
        except Exception as e:
            logger.warning("Failed to extract audio for SFX detection: %s", e)
            return {}

        try:
            y, sr = librosa.load(audio_path, sr=22050, mono=True)
        except Exception as e:
            logger.warning("Failed to load audio for SFX: %s", e)
            return {}

        # Detect short, high-energy transients (likely SFX)
        onset_frames = librosa.onset.onset_detect(
            y=y, sr=sr, 
            hop_length=512,
            backtrack=False,
            delta=0.15,
            wait=10  # minimum 10 frames (~0.23s) between onsets
        )
        onset_times = librosa.frames_to_time(onset_frames, sr=sr, hop_length=512)

        # Compute RMS energy envelope
        rms = librosa.feature.rms(y=y, hop_length=512)[0]
        
        # Extract SFX segments around onsets with high energy
        sfx_segments = []
        for onset_t in onset_times:
            onset_sample = int(onset_t * sr)
            
            # Check energy at onset
            onset_frame = int(onset_t * sr / 512)
            if onset_frame >= len(rms):
                continue
            
            # Only extract if energy spike is significant
            local_energy = rms[max(0, onset_frame-5):min(len(rms), onset_frame+5)]
            if len(local_energy) == 0:
                continue
            
            peak_energy = np.max(local_energy)
            avg_energy = np.mean(rms)
            
            if peak_energy < avg_energy * 1.5:  # Must be 1.5x louder than average
                continue
            
            # Extract ~0.5s segment (0.1s before onset, 0.4s after)
            start_sample = max(0, onset_sample - int(0.1 * sr))
            end_sample = min(len(y), onset_sample + int(0.4 * sr))
            
            segment = y[start_sample:end_sample]
            if len(segment) < sr * 0.1:  # Skip very short segments
                continue
                
            sfx_segments.append((onset_t, segment))

        if not sfx_segments:
            logger.info("No sound effects detected in video")
            return {}

        # Categorize SFX by proximity to cuts/events
        categorized: dict[str, list[str]] = {
            "transition": [],  # Near cuts
            "impact": [],      # High-energy spikes
            "ambient": [],     # Lower energy, longer
        }

        sfx_dir_path = Path(sfx_dir) / style_id
        sfx_dir_path.mkdir(parents=True, exist_ok=True)

        for onset_t, segment in sfx_segments[:15]:  # Limit to 15 SFX per video
            # Determine category based on timing and characteristics
            near_cut = False
            if cut_times:
                near_cut = any(abs(onset_t - ct) < 0.3 for ct in cut_times)
            
            # Save the segment
            sfx_id = str(uuid.uuid4())[:8]
            sfx_filename = f"sfx_{sfx_id}.wav"
            sfx_path = str(sfx_dir_path / sfx_filename)
            
            try:
                sf.write(sfx_path, segment, sr)
            except Exception as e:
                logger.warning("Failed to save SFX segment: %s", e)
                continue
            
            # Categorize
            segment_energy = np.sqrt(np.mean(segment ** 2))
            if near_cut:
                categorized["transition"].append(sfx_path)
            elif segment_energy > 0.15:
                categorized["impact"].append(sfx_path)
            else:
                categorized["ambient"].append(sfx_path)

        logger.info("Extracted %d sound effects from video", 
                   sum(len(v) for v in categorized.values()))
        return categorized

