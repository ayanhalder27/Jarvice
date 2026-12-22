"""Dispatch only completed turns. Partial speech can warm up catalog lookups."""

import queue
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext

import pythoncom

from playwright.sync_api import Error as BrowserError

from executor.guard import Stopped
from executor.windows import Windows
from .commands import Dialogue, prepare
from reasoning.router import Router
from .speech import Recognizer, Speaker, windows_speech


class Session:
    def __init__(self, audio, size="tiny", windows_voice=False, shortcuts=None, overlay=None, threads=2):
        self.audio = audio
        self.timings = audio.timings
        self.overlay = overlay
        if overlay:
            overlay.status = "Loading speech models"
            overlay.timings = self.timings
        self.guard = audio.guard
        self.recognizer = Recognizer(size)
        self.speaker = Speaker(windows_voice)
        self.windows = Windows(self.guard, overlay=overlay)
        self.dialogue = Dialogue(self.windows)
        self.router = Router(shortcuts, threads)
        self.preview = None
        self.synthesis = ThreadPoolExecutor(max_workers=1, initializer=pythoncom.CoInitialize)
        self.rendering = None

    def render(self, task, reply, queued):
        self.timings.since(task, "render_queue", queued)
        start = time.perf_counter()
        pcm = self.speaker.render(reply)
        self.timings.since(task, "render", start)
        return pcm

    def speak(self, task, reply):
        # Long replies can take several seconds on the target CPU. Keep at most
        # one neural render in flight and fall back without queuing another.
        if self.speaker.tts and (self.rendering is None or self.rendering.done()):
            self.rendering = self.synthesis.submit(self.render, task, reply, time.perf_counter())
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                self.guard.check(task)
                try:
                    pcm = self.rendering.result(timeout=0.02)
                except TimeoutError:
                    continue
                self.audio.enqueue(task, pcm)
                return
        self.guard.check(task)
        start = time.perf_counter()
        pcm = windows_speech(reply)
        self.timings.since(task, "windows_render", start)
        self.audio.enqueue(task, pcm)

    def handle(self, task, final, pcm, queued=None):
        if not self.audio.active(task):
            return
        if queued is not None:
            self.timings.since(task, "turn_queue", queued)
        self.windows.check_sensitive_focus()
        if not pcm:
            self.dialogue.pending = None
            print("No speech detected.", flush=True)
            return

        def cancelled():
            return not self.audio.active(task) or (not final and not self.audio.events.empty())

        start = time.perf_counter()
        text = self.recognizer.decode(pcm, cancelled, interrupted=final and self.audio.interruption == task)
        self.timings.since(task, "recognition" if final else "partial", start)
        self.guard.check(task)
        if self.overlay and text:
            self.overlay.transcript = text
            self.overlay.status = "Working" if final else "Listening"
        if not final:
            if text:
                self.preview = task, prepare(text)
                print("Partial:", text, flush=True)
            return
        print("Heard:", text, flush=True)
        labels = self.preview[1] if self.preview and self.preview[0] == task else ()
        self.preview = None
        try:
            start = time.perf_counter()
            request = self.router.route(text, lambda: self.guard.check(task), prepared=labels,
                                        draft=self.dialogue.draft, results=self.dialogue.results, task=task)
            worker = self.router.worker
            self.timings.add(task, "routing", time.perf_counter() - start - worker.elapsed)
            if worker.elapsed:
                self.timings.add(task, "inference", worker.compute)
                self.timings.add(task, "worker_overhead", worker.elapsed - worker.compute)
            self.guard.check(task)
            start = time.perf_counter()
            reply = self.dialogue.respond(task, request, self.router.question)
            self.timings.since(task, "dispatch_verify", start)
        except (LookupError, TimeoutError, ValueError, OSError, BrowserError, Stopped) as error:
            self.guard.check(task)
            print("Stopped:", error, flush=True)
            reply = "I couldn't verify that. Please check the window."
        if reply:
            self.guard.check(task)
            print("Jarvis:", reply, flush=True)
            self.speak(task, reply)

    def run(self, trial=None, endurance=False):
        try:
            monitor = nullcontext()
            if endurance:
                from benchmark.monitor import monitor_session
                monitor = monitor_session(self)
            with self.guard, self.audio.stream() as stream, monitor:
                if trial:
                    from .trials import prepare_trial
                    prepare_trial(self, trial)
                mode = "Hands-free" if self.audio.hands_free else "Hold F8 while speaking"
                print(f"Ready. {mode}. F12 stops. Ctrl+C exits.", flush=True)
                previous = None
                while stream.active and self.guard.thread.is_alive():
                    if self.overlay:
                        if self.overlay.exiting.is_set():
                            return
                        self.overlay.status = ("Listening" if self.audio.capture is not None
                                               else "Speaking" if self.audio.reply else mode)
                    if self.guard.reason and self.guard.reason != previous:
                        print(self.guard.reason, "Press F8 to resume.", flush=True)
                    previous = self.guard.reason
                    try:
                        event = self.audio.events.get(timeout=0.1)
                    except queue.Empty:
                        continue
                    try:
                        self.handle(*event)
                    except Stopped:
                        continue
                raise RuntimeError("Audio stream or stop listener ended")
        finally:
            self.close()

    def close(self):
        self.router.worker.close()
        self.dialogue.pending = self.dialogue.draft = None
        self.dialogue.results = self.router.choices = ()
        self.router.recent.clear()
        self.preview = None
        self.windows.close()
        self.synthesis.shutdown(wait=False, cancel_futures=True)
        if self.overlay:
            self.overlay.timings = None
        self.timings.save()
