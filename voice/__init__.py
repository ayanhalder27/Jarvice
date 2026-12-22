"""Local speech interaction for the Windows executor."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / ".benchmark-work/voice"
STATE = Path(os.environ.get("JARVIS_STATE", ROOT / ".benchmark-work"))
RATE = 16000
FRAME = RATE // 100
