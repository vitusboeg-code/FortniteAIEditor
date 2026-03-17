"""
FortniteAI Editor — Configuration
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "outputs"
STYLES_DIR = BASE_DIR / "styles"
TEMP_DIR = BASE_DIR / "temp"
SFX_DIR = BASE_DIR / "sound_effects"  # Sound effects library

# Create directories
for d in [UPLOAD_DIR, OUTPUT_DIR, STYLES_DIR, TEMP_DIR, SFX_DIR,
          UPLOAD_DIR / "style_videos", UPLOAD_DIR / "raw_footage", UPLOAD_DIR / "music"]:
    d.mkdir(parents=True, exist_ok=True)

# Server
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))

# Video processing
MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "500"))
OUTPUT_RESOLUTION = os.getenv("OUTPUT_RESOLUTION", "1920x1080")
OUTPUT_FPS = int(os.getenv("OUTPUT_FPS", "60"))
OUTPUT_BITRATE = os.getenv("OUTPUT_BITRATE", "12M")

# Style analysis
MIN_STYLE_VIDEOS = 3
MAX_STYLE_VIDEOS = 5
