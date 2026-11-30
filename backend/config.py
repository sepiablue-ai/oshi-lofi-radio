from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = BASE_DIR / "backend"
WORKERS_DIR = BACKEND_DIR / "workers"
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"

ASSETS_DIR = BASE_DIR / "assets"
CHARACTER_DIR = ASSETS_DIR / "character"
PRESETS_DIR = ASSETS_DIR / "presets"

DATA_DIR = BASE_DIR / "data"
BUFFER_DIR = DATA_DIR / "buffer"
FAVORITES_DIR = DATA_DIR / "favorites"
USER_STATE_PATH = DATA_DIR / "user_state.json"

DEFAULT_EXECUTION_MODE = os.environ.get("OSHI_EXECUTION_MODE", "mock")
DEFAULT_BUFFER_LIMIT = int(os.environ.get("OSHI_BUFFER_LIMIT", "5"))
DEFAULT_MOCK_AUDIO_DURATION_SEC = float(os.environ.get("OSHI_MOCK_AUDIO_DURATION_SEC", "45.0"))
DEFAULT_VIDEO_LOOP_VARIANTS = int(os.environ.get("OSHI_VIDEO_LOOP_VARIANTS", "2"))
DEFAULT_VIDEO_DURATION_SEC = float(os.environ.get("OSHI_VIDEO_DURATION_SEC", "4.0"))
# ComfyUI install folder (the one containing ComfyUI/main.py). Empty = not configured.
COMFY_DIR = os.environ.get("OSHI_COMFY_DIR", "").strip()
# Local ComfyUI output folder; lets workers copy results directly instead of downloading via /view.
DEFAULT_COMFYUI_OUTPUT_DIR = os.environ.get("OSHI_COMFYUI_OUTPUT_DIR", "").strip() or (
    str(Path(COMFY_DIR) / "ComfyUI" / "output") if COMFY_DIR else ""
)
# Optional external Real-ESRGAN video upscale script (used by "realesr-animevideov3-x2").
REALESRGAN_VIDEO_SCRIPT = os.environ.get("OSHI_REALESRGAN_SCRIPT", "").strip()

DEFAULT_HOST = os.environ.get("OSHI_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("OSHI_PORT", "8000"))


def ensure_directories() -> None:
    """Create required asset and data directories if missing."""
    for directory in (
        ASSETS_DIR,
        CHARACTER_DIR,
        PRESETS_DIR,
        DATA_DIR,
        BUFFER_DIR,
        FAVORITES_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)
