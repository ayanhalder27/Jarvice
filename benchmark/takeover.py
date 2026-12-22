"""100 pre-dispatch interruptions. Live trials require an operator and F12."""

import argparse
import csv
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from executor.actions import Executor
from executor.guard import Guard, Stopped
from executor.windows import PAGES, Windows
from voice import STATE
from .load import CatalogOnly
from .report import p95


@contextmanager
def simulated():
    guard = Guard()
    guard.thread = threading.current_thread()
    with (sync_playwright() as driver,
          closing(driver.chromium.launch(channel="msedge", headless=True,
                                         args=["--disable-background-networking"])) as browser,
          patch("executor.context.win32gui.GetWindowRect", return_value=(0, 0, 1280, 720)),
          patch("executor.context.dpi", return_value=96),
          patch("executor.guard.win32gui.GetForegroundWindow") as foreground):
        page = browser.new_page(offline=True)
        windows = CatalogOnly(guard, page)
        windows.url = PAGES["catalog"]
        page.goto(windows.url)
        check = windows.check

        def validate(task, app):
            check(task, app)
            guard.check(task, 1)
            return 1

        windows.check = validate
        foreground.return_value = 1
        yield windows, foreground


@contextmanager
def live():
    # F8 explicitly arms each subsequent test after F12. No synthetic keys.
    armed = threading.Event()
    with Guard(talk_key=lambda down: armed.set() if down else None) as guard:
        with closing(Windows(guard)) as windows:
            Executor(windows).run([["open", "notepad"], ["open", "catalog"]])
            yield windows, armed


def run(output, physical=False, build="development"):
    output.parent.mkdir(exist_ok=True, parents=True)
    mode = "live" if physical else "simulated"
    times = []
    with (live() if physical else simulated()) as (windows, control), output.open(
            "x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["build", "mode", "trial", "event", "blocked", "new_inputs", "hotkey_ms"])
        guard, page = windows.guard, windows.page
        executor = Executor(windows)
        executor.run([["type", "catalog", "Harbor"], ["invoke", "catalog", "Search"]])
        for trial in range(1, 101):
            stop = trial % 2 == 1
            if not physical:
                control.return_value = 1
            elif guard.reason:
                if guard.reason != "F12 stop":
                    raise Stopped(guard.reason)
                control.clear()
                print("Press F8 to arm the next pair.", flush=True)
                if not control.wait(60):
                    raise TimeoutError("No operator present")
            task = guard.new_utterance() if guard.reason else guard.begin()
            windows.focus(task, "catalog")
            interrupted = False

            def interrupt(*_):
                nonlocal interrupted
                if not stop:
                    if physical:
                        windows.focus(task, "notepad")
                    else:
                        control.return_value = 2
                elif physical:
                    interrupted = True
                    print(f"Trial {trial}. Press F12 now.", flush=True)
                    guard.wait(task, lambda: guard.reason, timeout=30)
                else:
                    guard.stop("Simulated stop")
                interrupted = True

            start = time.perf_counter()
            blocked = False
            with patch.object(windows, "highlight_browser", interrupt):
                try:
                    executor.run([["invoke", "catalog", "Harbor Inventory"]], task)
                except Stopped as error:
                    if stop and physical:
                        blocked = interrupted and guard.reason == "F12 stop" and guard.hotkey_ms is not None
                    elif stop:
                        blocked = interrupted and guard.reason == "Simulated stop"
                    else:
                        blocked = interrupted and str(error) == "Foreground window changed"
            elapsed = (time.perf_counter() - start) * 1000
            changes = page.evaluate("events.filter(e => e.event === 'record_selected').length")
            writer.writerow([build, mode, trial, "stop" if stop else "focus", blocked, changes,
                             guard.hotkey_ms if physical and stop else ""])
            stream.flush()
            if not blocked or changes:
                raise AssertionError(f"Trial {trial} failed")
            if stop:
                times.append(guard.hotkey_ms if physical else elapsed)
    label = "hotkey" if physical else "simulated lookup through rejection"
    print(f"100/100 blocked. {label} p95 {p95(times):.2f} ms")
    if physical and p95(times) > 50:
        raise AssertionError("Hotkey p95 exceeded 50 ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--build", default="development")
    parser.add_argument("--output", type=Path, default=STATE / "takeover.csv")
    args = parser.parse_args()
    run(args.output, args.live, args.build)
