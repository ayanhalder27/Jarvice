"""Repeatable in-memory barge-in test with a delayed copy of the rendered reply."""

import argparse
import csv
import threading
from collections import deque
from pathlib import Path
from unittest.mock import Mock

import numpy as np

from executor.actions import Executor
from executor.guard import Stopped
from . import ROOT, RATE
from .commands import parse
from .audio import Audio, BLOCK, SILENCE
from .speech import Recognizer, Speaker, floats, windows_speech


def trial(audio, reply, stop, number):
    previous_finals = audio.final_count
    delay = deque([SILENCE] * 5)
    start = 60 + (number * 7) % 41
    onset = start * 10 + np.argmax(np.abs(floats(stop)) >= 0.01) * 1000 / RATE
    task = audio.guard.new_utterance()
    audio.enqueue(task, reply)
    cutoff = None
    heard_reply = False
    for i in range(start + len(stop) // BLOCK + 95):
        far = audio.output()
        if i * 10 < onset:
            if not audio.active(task):
                raise AssertionError(f"Self-trigger in trial {number}")
            heard_reply |= far != SILENCE
        elif not audio.active(task):
            if far != SILENCE:
                raise AssertionError("Stale audio after cancellation")
            if cutoff is None:
                cutoff = i * 10
        offset = (i - start) * BLOCK
        near = stop[offset:offset + BLOCK] if offset >= 0 else b""
        signal = floats(near.ljust(BLOCK, b"\0")) + 0.15 * floats(delay.popleft())
        delay.append(far)
        audio.feed((signal.clip(-1, 1) * 32767).astype("<i2").tobytes(), far)

    if not heard_reply or cutoff is None:
        raise AssertionError("No interrupted reply")
    windows = Mock(guard=audio.guard, windows={})
    try:
        Executor(windows).run([["open", "notepad"]], task)
    except Stopped:
        pass
    else:
        raise AssertionError("Stale command escaped cancellation")
    windows.open.assert_not_called()
    try:
        audio.enqueue(task, reply)
    except Stopped:
        pass
    else:
        raise AssertionError("Accepted a stale reply")
    events = []
    while not audio.events.empty():
        turn, final, pcm, _ = audio.events.get_nowait()
        if final:
            events.append((turn, pcm))
    if audio.final_count != previous_finals + 1 or len(events) != 1 or not audio.active(events[0][0]):
        raise AssertionError("Missing or extra speech turn")
    return round(cutoff - onset, 2), events[0][1], windows.open.call_count


def verify(output=ROOT / "benchmark/results/voice-interruptions.csv"):
    audio = Audio(hands_free=True)
    reply = Speaker().render("Selected Harbor Inventory.")
    stop = windows_speech("Stop.")
    recognizer = Recognizer("tiny")
    results = []
    # The modeled microphone and speaker run on a sample clock, independent of OS volume.
    # No Windows actions or physical input hooks during isolated PCM replay.
    audio.guard.thread = threading.current_thread()
    for number in range(1, 21):
        cutoff, pcm, actions = trial(audio, reply, stop, number)
        if audio.interruption != audio.guard.generation:
            raise AssertionError("Interruption did not replace a playing reply")
        text = recognizer.decode(pcm, interrupted=True)
        action = parse(text).action
        print(number, cutoff, text, flush=True)
        results.append([number, cutoff, action, actions, "pass", "pass"])
    output.parent.mkdir(exist_ok=True, parents=True)
    with output.open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["trial", "pcm_cutoff_ms", "recognized_intent", "stale_actions",
                         "stale_reply_blocked", "echo_check"])
        writer.writerows(results)
    print("PCM cutoff p95 (ms)", sorted(row[1] for row in results)[18])
    print("Stop intents", sum(row[2] == "stop" for row in results), "/ 20")
    if any(row[2] != "stop" for row in results):
        raise AssertionError("An interruption was misrecognized")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "benchmark/results/voice-interruptions.csv")
    verify(parser.parse_args().output)
