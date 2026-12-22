"""Ten-millisecond duplex blocks. Speech recognition never runs in the audio callback."""

import time
from collections import deque
from queue import Empty, Full, Queue

import sounddevice as sd
from aec_audio_processing import AudioProcessor

from executor.guard import Guard
from . import FRAME, RATE
from .speech import detector, floats
from .timing import Timings

BLOCK = FRAME * 2
SILENCE = bytes(BLOCK)


def devices():
    api = next(api for api in sd.query_hostapis() if api["name"] == "Windows WASAPI")
    return api["default_input_device"], api["default_output_device"]


class Audio:
    def __init__(self, hands_free=False):
        self.guard = Guard(talk_key=self.press)
        self.hands_free = hands_free
        self.events = Queue(maxsize=1)
        self.final_count = 0
        self.timings = Timings()
        self.queued_reply = None
        self.playing_since = None
        self.held = False
        self.capture = None
        self.interruption = None
        self.reply = None
        self.vad = detector()
        self.echo = AudioProcessor(enable_aec=True, enable_ns=False, enable_agc=False)
        self.echo.set_stream_format(RATE, 1)
        self.echo.set_reverse_stream_format(RATE, 1)
        self.echo.set_stream_delay(50)
        if not self.echo.aec_enabled():
            raise RuntimeError("Acoustic echo cancellation failed to initialize")
        self.pre_roll = deque(maxlen=35)
        self.buffer = bytearray()
        self.partial_sent = False
        self.voiced = False
        self.dropped = 0

    def press(self, down):
        with self.guard.lock:
            if self.held == down:
                return
            if down:
                self.begin_turn()
            self.held = down

    def begin_turn(self):
        # Called under the guard lock before the next output block is silenced.
        talking = self.reply is not None and self.active(self.reply[0])
        task = self.guard.new_utterance()
        self.interruption = task if talking else None
        return task

    def active(self, task):
        return self.guard.generation == task and not self.guard.reason

    def enqueue(self, task, pcm):
        with self.guard.lock:
            self.guard.check(task)
            self.reply = (task, memoryview(pcm))
            self.queued_reply = time.perf_counter()
            self.playing_since = None

    def output(self):
        with self.guard.lock:
            if self.reply is None:
                return SILENCE
            task, pcm = self.reply
            if not self.active(task):
                self.reply = None
                return SILENCE
            if self.playing_since is None:
                self.playing_since = time.perf_counter()
                self.timings.add(task, "playback_queue", self.playing_since - self.queued_reply)
            self.reply = (task, pcm[BLOCK:]) if len(pcm) > BLOCK else None
            if not self.reply:
                self.timings.since(task, "playback", self.playing_since)
            return bytes(pcm[:BLOCK]).ljust(BLOCK, b"\0")

    def reset(self):
        self.capture = None
        self.buffer.clear()
        self.pre_roll.clear()
        self.partial_sent = self.voiced = False
        self.vad.reset()

    def publish(self, final):
        # The audio callback is the sole producer. Replace an unconsumed
        # partial or obsolete turn without waiting for the recognizer.
        if not self.active(self.capture):
            return
        if final:
            self.final_count += 1
        event = self.capture, final, bytes(self.buffer) if self.voiced else b"", time.perf_counter()
        try:
            self.events.put_nowait(event)
        except Full:
            try:
                self.events.get_nowait()
            except Empty:
                pass  # The consumer won the race.
            self.events.put_nowait(event)

    def finish(self):
        self.publish(True)
        self.reset()

    def feed(self, mic, reference):
        self.echo.process_reverse_stream(reference)
        clean = self.echo.process_stream(mic)
        if self.guard.reason:
            if self.capture is not None or self.pre_roll:
                self.reset()
            return
        if self.capture is not None and not self.active(self.capture):
            self.reset()
        if self.held and self.capture is None:
            self.reset()
            self.capture = self.guard.generation
        if not self.held and not self.hands_free:
            if self.capture is not None:
                self.finish()
            return

        self.vad.accept_waveform(floats(clean))
        detected = self.vad.is_speech_detected()
        if self.capture is None:
            if not detected:
                self.pre_roll.append(clean)
                return
            with self.guard.lock:
                if self.guard.reason or self.held:
                    return
                self.capture = self.begin_turn()
            self.buffer.extend(b"".join(self.pre_roll))
            self.pre_roll.clear()
        self.buffer.extend(clean)
        self.voiced |= detected
        if len(self.buffer) >= 20 * RATE * 2:
            self.guard.stop("Speech exceeded 20 seconds")
            self.reset()
            return
        if self.voiced and not self.partial_sent and len(self.buffer) >= 2 * RATE * 2:
            self.publish(False)
            self.partial_sent = True
        if self.hands_free and not self.held and self.voiced and not self.vad.empty():
            self.finish()

    def callback(self, indata, outdata, frames, timing, status):
        if status.input_overflow or status.output_underflow:
            self.dropped += 1
            if self.capture is not None:
                self.guard.stop("Audio dropout during command")
        if frames != FRAME:
            self.guard.stop("Unexpected device block size")
            raise sd.CallbackAbort
        outdata[:] = self.output()
        self.feed(bytes(indata), bytes(outdata))

    def stream(self):
        return sd.RawStream(device=devices(), samplerate=RATE, channels=1, dtype="int16",
                            blocksize=FRAME, latency="low", callback=self.callback,
                            extra_settings=sd.WasapiSettings(auto_convert=True))
