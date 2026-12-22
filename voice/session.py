"""Dispatch only completed turns. Partial speech can warm up catalog lookups."""

import queue
import time
from concurrent.futures import ThreadPoolExecutor

import pythoncom

from playwright.sync_api import Error as BrowserError

from executor.guard import Stopped
from executor.windows import Windows
from .commands import Dialogue, prepare
from reasoning.router import Router
from .speech import Recognizer, Speaker, windows_speech


class Session:
    def __init__(self, audio, size="tiny", windows_voice=False, shortcuts=None, overlay=None):
        self.audio = audio
        self.overlay = overlay
        if overlay:
            overlay.status = "Loading speech models"
        self.guard = audio.guard
        self.recognizer = Recognizer(size)
        self.speaker = Speaker(windows_voice)
        self.windows = Windows(self.guard, overlay=overlay)
        self.dialogue = Dialogue(self.windows)
        self.router = Router(shortcuts)
        self.preview = None
        self.synthesis = ThreadPoolExecutor(max_workers=1, initializer=pythoncom.CoInitialize)
        self.rendering = None

    def speak(self, task, reply):
        # Long replies can take several seconds on the target CPU. Keep at most
        # one neural render in flight and fall back without queuing another.
        if self.speaker.tts and (self.rendering is None or self.rendering.done()):
            self.rendering = self.synthesis.submit(self.speaker.render, reply)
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
        self.audio.enqueue(task, windows_speech(reply))

    def handle(self, task, final, pcm):
        if not self.audio.active(task):
            return
        self.windows.check_sensitive_focus()
        if not pcm:
            self.dialogue.pending = None
            print("No speech detected.", flush=True)
            return

        def cancelled():
            return not self.audio.active(task) or (not final and not self.audio.events.empty())

        text = self.recognizer.decode(pcm, cancelled)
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
            request = self.router.route(text, lambda: self.guard.check(task), prepared=labels,
                                        draft=self.dialogue.draft, results=self.dialogue.results)
            self.guard.check(task)
            reply = self.dialogue.respond(task, request, self.router.question)
        except (LookupError, TimeoutError, ValueError, OSError, BrowserError, Stopped) as error:
            self.guard.check(task)
            print("Stopped:", error, flush=True)
            reply = "I couldn't verify that. Please check the window."
        if reply:
            self.guard.check(task)
            print("Jarvis:", reply, flush=True)
            self.speak(task, reply)

    def run(self):
        try:
            with self.guard, self.audio.stream() as stream:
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
        self.preview = None
        self.windows.close()
        self.synthesis.shutdown(wait=False, cancel_futures=True)
