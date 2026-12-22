"""Fetch local model files once. The voice runtime never downloads a model."""

import hashlib
import shutil
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

from . import MODELS

WHISPER = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/"
SHERPA = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
FILES = {
    "eng.traineddata": (
        "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/",
        "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"),
    "Qwen3-1.7B-Q4_K_M.gguf": (
        "https://huggingface.co/unsloth/Qwen3-1.7B-GGUF/resolve/main/",
        "b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897"),
    "ggml-tiny.en.bin": (WHISPER, "921e4cf8686fdd993dcd081a5da5b6c365bfde1162e72b08d75ac75289920b1f"),
    "ggml-base.en.bin": (WHISPER, "a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002"),
    "silero_vad.onnx": (SHERPA + "asr-models/", "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6"),
    "kokoro-int8-en-v0_19.tar.bz2": (
        SHERPA + "tts-models/", "c9f0dd393615805b0bab050c340834d5e684e732aec91c0e860cd30e982c08bd"),
}


def valid(path, expected):
    if not path.is_file():
        return False
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest() == expected


def setup():
    MODELS.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=MODELS) as temp:
        for name, (prefix, expected) in FILES.items():
            path = MODELS / name
            if not valid(path, expected):
                print("Downloading", name, flush=True)
                stage = Path(temp) / name
                with urlopen(prefix + name, timeout=180) as response, stage.open("wb") as out:
                    shutil.copyfileobj(response, out)
                if not valid(stage, expected):
                    raise ValueError(f"Checksum mismatch for {name}")
                stage.replace(path)
            if name.endswith(".tar.bz2"):
                with tarfile.open(path) as archive:
                    archive.extractall(MODELS, filter="data")
            print("Verified", name)


if __name__ == "__main__":
    setup()
