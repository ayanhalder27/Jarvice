"""Compare local Qwen settings while the PCM pipeline runs. No device access."""

import argparse
import csv
import statistics
import time
from contextlib import closing
from pathlib import Path

from reasoning.router import Router
from voice import STATE
from voice.audio import Audio
from .load import AudioClock
from .windows import memory


CASES = (
    ("Can you get Notepad ready for me?", "open", "notepad"),
    ("Let me browse the local catalog", "open", "catalog"),
    ("I'd like to see my documents folder", "open", "explorer"),
    ("The entry I want is Furnace Inspection", "find", "Furnace Inspection"),
    ("Let's go with Harbor Schedule", "find", "Harbor Schedule"),
    ("Pick Harbor Notes from the documents folder", "document", "Harbor Notes"),
    ("I'd like a list of the Lantern records", "search", "Lantern"),
)


def compare(output, device=False):
    audio = Audio()
    output.parent.mkdir(exist_ok=True, parents=True)
    with (output.open("w", encoding="utf-8", newline="") as stream,
          audio.stream() if device else AudioClock(audio) as clock):
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["audio", "threads", "case", "first_load", "routing_ms", "inference_ms",
                         "worker_overhead_ms", "total_ms", "correct", "late_ticks", "device_drops",
                         "system_pages_in_per_sec", "available_mib"])
        for threads in (2, 3):
            router = Router(threads=threads)
            warm = []
            with closing(router.worker) as worker, memory() as sample:
                for index, (text, action, target) in enumerate(CASES):
                    before = audio.dropped if device else clock.missed
                    start = time.perf_counter()
                    command = router.route(text, lambda: None, task=index + 1)
                    duration = time.perf_counter() - start
                    after = audio.dropped if device else clock.missed
                    if not (clock.active if device else clock.thread.is_alive()):
                        raise RuntimeError("Audio pipeline stopped")
                    correct = (command.action, command.target) == (action, target)
                    if router.source != "qwen" or not worker.elapsed or not correct:
                        raise AssertionError(f"Unexpected routing for case {index}")
                    _, paging, available = sample()
                    times = [round(1000 * value, 3) for value in
                             (duration - worker.elapsed, worker.compute, worker.elapsed - worker.compute, duration)]
                    writer.writerow(["device" if device else "PCM", threads, index, index == 0,
                                     *times, correct, "" if device else after - before,
                                     after - before if device else "", paging, available])
                    stream.flush()
                    if index:
                        warm.append(times[-1])
                    print(threads, index, times, flush=True)
            print(threads, "threads, warm median ms", statistics.median(warm), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", action="store_true", help="Open WASAPI with push-to-talk released")
    parser.add_argument("--output", type=Path, default=STATE / "threads.csv")
    args = parser.parse_args()
    compare(args.output, args.device)
