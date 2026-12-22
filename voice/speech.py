"""In-memory English recognition, voice detection and speech synthesis."""

import wave

import numpy as np
import sherpa_onnx as sherpa
from pywhispercpp.model import Model

from executor.actions import RECORDS
from . import MODELS, RATE
from .commands import parse

VOCABULARY = "Notepad, Explorer, " + ", ".join(RECORDS) + "."


def floats(pcm):
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768


def read_prompt(path):
    with wave.open(str(path), "rb") as source:
        if (source.getframerate(), source.getnchannels(), source.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("Expected 16 kHz mono PCM16")
        return source.readframes(source.getnframes())


def detector():
    config = sherpa.VadModelConfig()
    config.silero_vad.model = str(MODELS / "silero_vad.onnx")
    config.silero_vad.min_speech_duration = 0.032
    config.silero_vad.threshold = 0.35
    config.silero_vad.min_silence_duration = 0.55
    config.sample_rate = RATE
    if not config.validate():
        raise ValueError("Run python -m voice.setup to install Silero VAD")
    return sherpa.VoiceActivityDetector(config, buffer_size_in_seconds=25)


class Recognizer:
    def __init__(self, size):
        model = MODELS / f"ggml-{size}.en.bin"
        if not model.is_file():
            raise FileNotFoundError("Install the speech models with python -m voice.setup")
        self.model = Model(str(model), n_threads=3, language="en", no_context=True,
                           print_progress=False, print_realtime=False,
                           initial_prompt=VOCABULARY,
                           redirect_whispercpp_logs_to=None)

    def decode(self, pcm, cancelled=lambda: False, *, interrupted=False):
        if cancelled():
            return ""
        samples = floats(pcm)

        def transcribe(prompt):
            segments = self.model.transcribe(samples, abort_callback=cancelled, initial_prompt=prompt)
            return " ".join(s.text.strip() for s in segments).strip()

        text = transcribe(VOCABULARY)
        # Barge-in has already silenced playback. Echo can mask a short stop.
        # A second decode may cancel, but must never authorize an action.
        if (interrupted and len(samples) <= 2 * RATE and not cancelled()
                and parse(text).action == "unknown"):
            retry = transcribe("Stop. Cancel.")
            if parse(retry).action == "stop":
                text = retry
        return "" if cancelled() else text


def windows_speech(text):
    import win32com.client
    voice = win32com.client.Dispatch("SAPI.SpVoice")
    stream = win32com.client.Dispatch("SAPI.SpMemoryStream")
    stream.Format.Type = 18
    voice.AudioOutputStream = stream
    voice.Speak(text, 16)  # SVSFIsNotXML
    return bytes(stream.GetData())


class Speaker:
    def __init__(self, windows=False):
        self.tts = None
        if windows:
            return
        directory = MODELS / "kokoro-int8-en-v0_19"
        try:
            config = sherpa.OfflineTtsConfig()
            config.model.num_threads = 2
            config.model.kokoro.model = str(directory / "model.int8.onnx")
            config.model.kokoro.voices = str(directory / "voices.bin")
            config.model.kokoro.tokens = str(directory / "tokens.txt")
            config.model.kokoro.data_dir = str(directory / "espeak-ng-data")
            if config.validate():
                self.tts = sherpa.OfflineTts(config)
        except (RuntimeError, OSError, ValueError) as error:
            print("Using Windows speech:", error)

    def render(self, text):
        if self.tts is not None:
            try:
                audio = self.tts.generate(text, sid=0, speed=1.05)
                if audio.sample_rate and len(audio.samples):
                    samples = np.asarray(audio.samples)
                    indices = np.arange(0, len(samples), audio.sample_rate / RATE)
                    signal = np.interp(indices, np.arange(len(samples)), samples)
                    return (np.clip(signal, -1, 1) * 30000).astype("<i2").tobytes()
            except (RuntimeError, ValueError) as error:
                print("Using Windows speech:", error)
            self.tts = None
        return windows_speech(text)
