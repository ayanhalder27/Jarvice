"""Local speech interaction for the Windows executor."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / ".benchmark-work/voice"
RATE = 16000
FRAME = RATE // 100
