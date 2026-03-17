# FortniteAI Editor

**AI-powered video editing for Fortnite content creators.**

Upload 3-5 videos you've already edited. The AI learns your editing style — your cuts, transitions, speed ramps, effects, color grading, and beat sync — then automatically edits new raw Fortnite gameplay in your signature style.

---

## Features

- **Style Learning** — Feed the AI 3–5 of your edited videos and it extracts your unique editing fingerprint
- **Fortnite-Aware** — Detects kills, builds, edits, storms, victory royales, and other key moments
- **Auto Beat Sync** — Matches cuts and effects to the beat of your chosen music
- **Speed Ramps** — Automatic slow-mo on eliminations and fast-forward on downtime
- **Shake & Zoom** — Camera shake and zoom punch on impact moments
- **Color Grading** — Learns and applies your color palette and grading style
- **Transitions** — Whip pans, zoom cuts, flash transitions matched to your style
- **Real-time Preview** — Watch a preview before final export
- **Export in 1080p/4K** — Production-ready output

## Architecture

```
Frontend (React)  ←→  Backend (FastAPI)  ←→  AI Services
     │                      │                     │
     │                      ├── Style Analyzer     │
     │                      ├── Scene Detector     │
     │                      ├── Audio Analyzer     │
     │                      ├── Effects Engine     │
     │                      └── Video Editor       │
     │                                             │
     └──────── WebSocket (progress updates) ───────┘
```

## Quick Start

### Prerequisites
- Python 3.10+
- Node.js 18+
- FFmpeg installed and on PATH

### Backend
```bash
cd backend
pip install -r requirements.txt
python run.py
```

### Frontend
```bash
cd frontend
npm install
npm start
```

Open **http://localhost:3000** in your browser.

## How It Works

1. **Upload Style Videos** — Upload 3-5 videos you've already edited in your style
2. **AI Analysis** — The AI analyzes cut patterns, timing, effects, speed changes, transitions, color grading, and audio sync
3. **Upload Raw Footage** — Upload your raw Fortnite gameplay
4. **Select Music** (optional) — Add a song for beat-synced editing
5. **Generate** — The AI edits your raw footage in your learned style
6. **Preview & Export** — Fine-tune and export the final video

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | React 18, CSS3 |
| Backend | Python, FastAPI, WebSockets |
| Video Processing | OpenCV, MoviePy, FFmpeg |
| Audio Analysis | Librosa, PyDub |
| ML/AI | scikit-learn, NumPy, scene detection |
| Fortnite Detection | Template matching, color analysis |

## License
MIT
