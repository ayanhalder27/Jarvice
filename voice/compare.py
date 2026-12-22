"""Score final command and argument equality on the fixed Phase 1 recordings."""

import csv
import statistics
import time

from . import ROOT
from .commands import Intent, parse
from .speech import Recognizer, read_prompt

EXPECTED = {
    "dictate-1": Intent("dictate", "The orange notebook contains three sample receipts."),
    "find-1": Intent("find", "Harbor Inventory"),
    "launch-1": Intent("open", "notepad"),
    "react-1": Intent("react"),
    "redirect-1": Intent("find", "Furnace Inspection"),
    "redirect-2": Intent("find", "Lantern Checklist"),
    "transfer-1": Intent("transfer", "Orchard Maintenance"),
}


def compare():
    scores = {}
    rows = []
    prompts = {name: read_prompt(ROOT / "benchmark/prompts" / (name + ".wav")) for name in EXPECTED}
    for size in ("tiny", "base"):
        recognizer = Recognizer(size)
        recognizer.decode(prompts["launch-1"])
        times = []
        correct = 0
        for name, audio in prompts.items():
            start = time.perf_counter()
            transcript = recognizer.decode(audio)
            result = parse(transcript)
            duration = (time.perf_counter() - start) * 1000
            passed = result == EXPECTED[name]
            correct += int(passed)
            times.append(duration)
            rows.append([size, name, transcript, result.action, result.value, passed, round(duration, 2)])
        median = statistics.median(times)
        scores[size] = (-correct, median)
        print(f"{size}: {correct}/{len(times)} correct, median {median:.1f} ms", flush=True)
    with (ROOT / "benchmark/results/voice-recognition.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["model", "prompt", "transcript", "action", "argument", "correct", "decode_ms"])
        writer.writerows(rows)
    print("Selected", min(scores, key=scores.get))


if __name__ == "__main__":
    compare()
