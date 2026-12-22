"""Headless mixed workload. No foreground windows, input hooks or audio devices."""

import argparse
import json
import threading
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from executor.context import Screen
from executor.guard import Stopped
from executor.windows import PAGES
from voice import ROOT
from voice.audio import Audio, SILENCE
from voice.session import Session
from voice.speech import read_prompt
from .report import p95
from .windows import memory


class AudioClock:
    """Exercise AEC and output on a 10 ms software clock, measuring late ticks."""

    def __init__(self, audio):
        self.audio = audio
        self.ticks = self.missed = 0
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.run)

    def run(self):
        deadline = time.perf_counter()
        while not self.done.is_set():
            now = time.perf_counter()
            late = max(0, int((now - deadline) / 0.010))
            self.missed += late
            deadline += (1 + late) * 0.010
            self.audio.feed(SILENCE, self.audio.output())
            self.ticks += 1
            time.sleep(max(0, deadline - time.perf_counter()))

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.done.set()
        self.thread.join()


class CatalogOnly:
    """Restrict the simulation to one headless page. No native adapters."""

    def __init__(self, guard, page):
        self.guard = guard
        self.page = page
        self.pages = {"catalog": page}
        self.windows = {"catalog": (0, 0)}
        self.screen = Screen(self)

    def check_sensitive_focus(self):
        if self.page.evaluate("document.activeElement?.type === 'password'"):
            raise Stopped("Password focus")

    def check(self, task, app):
        self.guard.check(task)
        if app != "catalog" or self.page.url != self.url:
            raise Stopped("Unexpected page")
        return 0

    focus = check

    def highlight_browser(self, task, app, node, name):
        self.check(task, app)

    def close(self):
        self.screen.close()


def exercise(session, prompts, number):
    windows = session.windows
    page = windows.page
    layout = ("", "&layout=moved", "&labels=visual", "&layout=moved&delay=yes")[number % 4]
    windows.url = PAGES["catalog"] + layout
    page.goto(windows.url)
    page.locator("#query").wait_for(timeout=5000)
    task = session.guard.new_utterance()
    pcm, expected = prompts[number % len(prompts)]
    session.audio.events.put_nowait((task, True, pcm, time.perf_counter()))
    start = time.perf_counter()
    session.handle(*session.audio.events.get_nowait())
    elapsed = round((time.perf_counter() - start) * 1000, 1)
    if page.locator("#selection").get_attribute("data-record-id") != expected or not session.audio.reply:
        raise AssertionError("Failed catalog selection or speech synthesis")
    if number % 2:
        stop_start = time.perf_counter()
        session.guard.stop("Simulated interruption")
        if session.audio.output() != SILENCE:
            raise AssertionError("Stale audio")
        try:
            session.dialogue.executor.run([["type", "catalog", "Lantern"]], task)
        except Stopped:
            pass
        else:
            raise AssertionError("Dispatched stale task")
        return elapsed, (time.perf_counter() - stop_start) * 1000
    return elapsed, None


def run(seconds, output):
    audio = Audio()
    audio.timings.enabled = True
    audio.guard.thread = threading.current_thread()
    prompts = [(read_prompt(ROOT / "benchmark/prompts" / (name + ".wav")), expected)
               for name, expected in [("find-1", "CAT-104"), ("redirect-1", "CAT-302"),
                                      ("redirect-2", "CAT-309")]]
    output.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as driver, closing(driver.chromium.launch(
            channel="msedge", headless=True, args=["--disable-background-networking"])) as browser:
        page = browser.new_page(offline=True)
        windows = CatalogOnly(audio.guard, page)
        with (patch("voice.session.Windows", return_value=windows),
              patch("voice.commands.win32gui.IsWindow", lambda _: True),
              patch("executor.context.win32gui.GetWindowRect", lambda _: (0, 0, 1280, 720)),
              patch("executor.context.dpi", lambda _: 96),
              closing(Session(audio, windows_voice=True)) as session,
              memory() as sample, AudioClock(audio) as clock):
            start = time.perf_counter()
            durations, readings, stops = [], [], []
            while time.perf_counter() - start < seconds:
                elapsed, cutoff = exercise(session, prompts, len(durations))
                durations.append(elapsed)
                if cutoff is not None:
                    stops.append(cutoff)
                until = min(start + seconds, time.perf_counter() + 8)
                while True:
                    readings.append(sample())
                    if not clock.thread.is_alive():
                        raise RuntimeError("Audio clock stopped")
                    if time.perf_counter() >= until:
                        break
                    time.sleep(min(1, max(0, until - time.perf_counter())))
                ram, paging, free = zip(*readings)
                summary = dict(mode="headless PCM simulation", edge=browser.version,
                               seconds=round(time.perf_counter() - start, 2), commands=len(durations),
                               simulated_stops=len(stops), missed_stops=len(durations) // 2 - len(stops),
                               simulated_stop_ms_p95=round(p95(stops), 3) if stops else None,
                               peak_controller_mib=max(ram), min_system_available_mib=min(free),
                               system_pages_in_per_sec_p95=p95(paging), ticks=clock.ticks,
                               missed_10ms_deadlines=clock.missed, device_dropouts=None,
                               turn_ms_p95=p95(durations), turn_ms_max=max(durations),
                               turns_over_5s=sum(t > 5000 for t in durations))
                output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
                print(summary, flush=True)
            session.timings.save(output.with_suffix(".sqlite3"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=1800)
    parser.add_argument("--output", type=Path, default=ROOT / ".benchmark-work/mixed.json")
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("Run at least one second")
    run(args.seconds, args.output)
