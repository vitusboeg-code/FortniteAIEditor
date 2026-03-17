"""
FortniteAI Editor — Data Models
"""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
import uuid
import time


class ProjectStatus(str, Enum):
    CREATED = "created"
    ANALYZING_STYLE = "analyzing_style"
    STYLE_READY = "style_ready"
    EDITING = "editing"
    PREVIEWING = "previewing"
    EXPORTING = "exporting"
    DONE = "done"
    ERROR = "error"


class TransitionType(str, Enum):
    CUT = "cut"
    WHIP_PAN = "whip_pan"
    ZOOM_IN = "zoom_in"
    ZOOM_OUT = "zoom_out"
    FLASH = "flash"
    FADE = "fade"
    GLITCH = "glitch"
    SPIN = "spin"


class EffectType(str, Enum):
    SPEED_RAMP_SLOW = "speed_ramp_slow"
    SPEED_RAMP_FAST = "speed_ramp_fast"
    SHAKE = "shake"
    ZOOM_PUNCH = "zoom_punch"
    RGB_SPLIT = "rgb_split"
    BLUR_MOTION = "blur_motion"
    LETTERBOX = "letterbox"
    VIGNETTE = "vignette"
    COLOR_FLASH = "color_flash"


class FortniteEvent(str, Enum):
    ELIMINATION = "elimination"
    KNOCKED = "knocked"
    BUILDING = "building"
    EDITING = "editing"
    STORM = "storm"
    VICTORY_ROYALE = "victory_royale"
    DAMAGE_TAKEN = "damage_taken"
    LOOTING = "looting"
    ROTATING = "rotating"
    IDLE = "idle"


@dataclass
class ColorGrade:
    """Represents colour grading parameters."""
    brightness: float = 0.0        # -1.0 to 1.0
    contrast: float = 1.0          # 0.0 to 3.0
    saturation: float = 1.0        # 0.0 to 3.0
    temperature: float = 0.0       # -1.0 (cool) to 1.0 (warm)
    tint: float = 0.0              # -1.0 to 1.0
    shadows_hue: float = 0.0
    highlights_hue: float = 0.0
    gamma: float = 1.0


@dataclass
class EditingStyle:
    """The AI-learned editing style from example videos."""
    style_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])

    # Cut patterns
    avg_clip_duration: float = 3.5          # seconds (increased for longer clips)
    clip_duration_variance: float = 0.5
    cuts_per_minute: float = 30.0
    beat_sync_strength: float = 0.7         # 0=none, 1=every beat

    # Sound Effects
    sound_effects: dict[str, list[str]] = field(default_factory=dict)  # event_type -> list of sfx file paths
    uses_sound_effects: bool = False

    # Speed
    uses_speed_ramps: bool = False          # Disabled for normal speed playback
    slow_mo_factor: float = 0.3             # 0.1 = very slow
    slow_mo_duration: float = 1.5           # seconds
    fast_forward_factor: float = 2.5
    speed_ramp_on_kills: bool = False       # Disabled for normal speed

    # Effects
    shake_intensity: float = 0.10           # 0-1 (much reduced to minimize vibration)
    zoom_punch_scale: float = 1.15          # 1.0 = no zoom (reduced)
    uses_rgb_split: bool = False
    uses_motion_blur: bool = True
    uses_letterbox: bool = False
    uses_vignette: bool = True

    # Transitions
    primary_transition: TransitionType = TransitionType.CUT
    secondary_transition: TransitionType = TransitionType.WHIP_PAN
    transition_weights: dict = field(default_factory=lambda: {
        "cut": 0.5, "whip_pan": 0.2, "zoom_in": 0.15,
        "flash": 0.1, "glitch": 0.05
    })

    # Color
    color_grade: ColorGrade = field(default_factory=ColorGrade)

    # Fortnite-specific
    focus_on_kills: bool = True
    include_building: bool = True
    skip_looting: bool = True
    skip_idle: bool = True
    min_action_gap: float = 3.0             # max seconds between action clips


@dataclass
class TimelineClip:
    """A single clip on the editing timeline."""
    clip_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    source_start: float = 0.0       # start time in source video
    source_end: float = 0.0         # end time in source video
    timeline_start: float = 0.0     # position on output timeline
    speed: float = 1.0
    transition_in: TransitionType = TransitionType.CUT
    effects: list[EffectType] = field(default_factory=list)
    event_type: FortniteEvent = FortniteEvent.IDLE
    importance: float = 0.5          # 0-1, affects inclusion priority


@dataclass
class EditTimeline:
    """The full editing timeline produced by AI."""
    timeline_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    clips: list[TimelineClip] = field(default_factory=list)
    total_duration: float = 0.0
    music_path: Optional[str] = None
    beat_times: list[float] = field(default_factory=list)
    style: Optional[EditingStyle] = None


@dataclass
class Project:
    """A user project."""
    project_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    name: str = "Untitled Project"
    owner_username: str = ""
    status: ProjectStatus = ProjectStatus.CREATED
    created_at: float = field(default_factory=time.time)

    style_video_paths: list[str] = field(default_factory=list)
    raw_footage_paths: list[str] = field(default_factory=list)
    raw_footage_path: Optional[str] = None
    music_path: Optional[str] = None
    custom_instructions: Optional[str] = None  # User's custom editing instructions

    learned_style: Optional[EditingStyle] = None
    timeline: Optional[EditTimeline] = None
    output_path: Optional[str] = None

    progress: float = 0.0          # 0-100
    progress_message: str = ""
    error_message: str = ""
