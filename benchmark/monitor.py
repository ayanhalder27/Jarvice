"""Optional live session sampler. Keep counter I/O off the audio and UI threads."""

import csv
import threading
import time
from contextlib import contextmanager

import win32gui

from voice import STATE
from .windows import memory


@contextmanager
def monitor_session(session):
    path = STATE / f"resources-{session.timings.session}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = threading.Event()
    errors = []
    start = time.monotonic()

    def run():
        try:
            with path.open("x", encoding="utf-8", newline="") as stream, memory() as sample:
                writer = csv.writer(stream)
                writer.writerow(["elapsed_s", "controller_mib", "system_pages_in_per_sec",
                                 "available_mib", "audio_drops", "browser_open", "turns", "listener_alive"])
                while not done.wait(1):
                    handles = session.windows.windows.copy()
                    browser = any(name in handles and win32gui.IsWindow(handles[name][0])
                                  for name in ("reaction", "catalog"))
                    writer.writerow([round(time.monotonic() - start, 3), *sample(),
                                     session.audio.dropped, browser, session.audio.final_count,
                                     session.guard.thread.is_alive()])
                    stream.flush()
        except Exception as error:
            errors.append(error)

    thread = threading.Thread(target=run, daemon=True)
    print("Writing local resource samples to", path, flush=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join(3)
        if errors or thread.is_alive():
            print("Resource log incomplete:", errors or "sampler did not exit", flush=True)
