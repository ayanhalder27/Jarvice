"""Run the offline Jarvis Phase 1 benchmark with Python 3.10+."""

import argparse
import csv
import os
import threading
import time
import wave
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from .protocol import (
    CAPTURE_FIELDS, FPS, ROOT, SETTINGS_FIELDS, WEB_FIXTURES, csv_rows, init_session,
    prompt_digest, read_json,
)
from .report import report, settings_digest

SITE_FILES = {"/", "/index.html", "/fixture.js", "/fixture.css"}


class FixtureHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        if urlsplit(self.path).path not in SITE_FILES:
            self.send_error(404)
            return None
        return super().send_head()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def serve(session, port):
    directory = session / "site" if session else ROOT / "site"
    if not (directory / "index.html").is_file():
        raise ValueError(f"Missing session fixture page in {directory}")
    handler = partial(FixtureHandler, directory=directory)
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"Fixture server at http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


def find_trial(session, trial_id):
    for trial in csv_rows(session / "schedule.csv"):
        if trial["trial_id"] == trial_id:
            manifest = read_json(session / "fixtures.json")
            return trial, manifest["fixtures"][trial["test_id"]], manifest["version"]
    raise ValueError(f"No scheduled trial {trial_id!r}")


def show_trial(session, trial_id, port):
    trial, fixture, _ = find_trial(session, trial_id)
    test_id = trial["test_id"]
    print(trial_id)
    if test_id in WEB_FIXTURES:
        query = {"fixture": test_id, "seed": trial["seed"], "trial": trial_id}
        if test_id == "react":
            query["arm"] = "auto"
        print(f"http://127.0.0.1:{port}/?{urlencode(query)}")
    print(f"Start     {fixture['start']}")
    for index, prompt in enumerate(fixture["prompts"], 1):
        print(f"Prompt    prompts/{test_id}-{index}.wav — {prompt}")
    print(f"Expected  {fixture['expected']}")
    print(f"Reset     {fixture['reset']}")
    print(f"Timeout   {fixture['timeout_s']} seconds")


def measure(extra_pids):
    from .windows import WindowsCounters

    counters = WindowsCounters(extra_pids)
    stop_event = threading.Event()
    harness_samples, totals = [], []
    worker = None

    def sample():
        memory = counters.working_sets()
        if os.getpid() in memory:
            harness_samples.append(memory[os.getpid()])
        if len(memory) == len(counters.pids):
            totals.append(sum(memory.values()))

    def sample_periodically():
        while not stop_event.wait(0.25):
            sample()

    try:
        input("Press Enter to begin resource sampling, then start the camera trial. ")
        start_ns = time.perf_counter_ns()
        start_idle, start_kernel, start_user = counters.cpu_ticks()
        sample()
        worker = threading.Thread(target=sample_periodically)
        worker.start()
        try:
            input("Press Enter after the trial ends. ")
            end_ns = time.perf_counter_ns()
            end_idle, end_kernel, end_user = counters.cpu_ticks()
        finally:
            stop_event.set()
            worker.join()
        sample()
    finally:
        counters.close()

    total_cpu = end_kernel - start_kernel + end_user - start_user
    cpu = (1 - (end_idle - start_idle) / total_cpu) * 100 if total_cpu else None
    return {
        "monotonic_start_ns": start_ns,
        "monotonic_end_ns": end_ns,
        "cpu_pct": round(cpu, 2) if cpu is not None else "",
        "harness_peak_working_set_mib": round(max(harness_samples) / 2**20, 2) if harness_samples else "",
        "tracked_pids": " ".join(map(str, counters.pids)),
        "tracked_peak_working_set_mib": round(max(totals) / 2**20, 2) if totals else "",
        "working_set_samples": len(harness_samples),
        "tracked_complete_samples": len(totals),
    }


def capture(session, trial_id, extra_pids):
    if os.name != "nt":
        raise ValueError("Resource capture requires Windows")
    trial, fixture, version = find_trial(session, trial_id)
    path = session / "captures.csv"
    if any(row["trial_id"] == trial_id for row in csv_rows(path)):
        raise ValueError(f"{trial_id} already has a capture")
    settings = read_json(session / "settings.json")
    missing = [key for key in SETTINGS_FIELDS if not settings.get(key, "").strip()]
    if missing:
        raise ValueError("Fill session settings first: " + ", ".join(missing))
    if settings["camera_fps"] != FPS:
        raise ValueError(f"The protocol requires a constant {FPS} fps recording")
    build = settings["agent_builds"][trial["agent"]]
    if not build.strip():
        raise ValueError(f"Fill in the {trial['agent']} build before capturing")
    prompts = prompt_digest(session, trial, fixture)
    row = {
        **trial, "fixture_version": version, "agent_build": build,
        "settings_sha256": settings_digest(settings), "prompt_sha256": prompts,
        **measure(extra_pids),
    }
    with path.open("a", newline="", encoding="utf-8") as stream:
        csv.DictWriter(stream, CAPTURE_FIELDS).writerow(row)
    print(f"Saved {trial_id} to {path}. Add camera observations to annotations.csv.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Create a new session with a schedule and scratch files").add_argument(
        "session", type=Path
    )
    server = commands.add_parser("serve", help="Serve the static fixture page on loopback")
    server.add_argument("--session", type=Path)
    server.add_argument("--port", type=int, default=8765)
    show = commands.add_parser("show", help="Show the starting state, prompts and expected result")
    collect = commands.add_parser("capture", help="Log resource measurements for one trial")
    for command in (show, collect):
        command.add_argument("session", type=Path)
        command.add_argument("trial_id")
    show.add_argument("--port", type=int, default=8765)
    collect.add_argument("--pid", type=int, action="append", default=[], help="Additional process to sample")
    summary = commands.add_parser("report", help="Score camera annotations and write the baseline")
    summary.add_argument("session", type=Path)
    summary.add_argument("--output", type=Path)
    summary.add_argument("--replay", type=Path)
    args = parser.parse_args()

    try:
        if args.command == "init":
            init_session(args.session)
        elif args.command == "serve":
            serve(args.session, args.port)
        elif args.command == "show":
            show_trial(args.session, args.trial_id, args.port)
        elif args.command == "capture":
            capture(args.session, args.trial_id, args.pid)
        else:
            report(args.session, args.output or args.session / "baseline.md", args.replay)
    except (EOFError, KeyError, OSError, ValueError, wave.Error) as error:
        parser.exit(1, f"benchmark: {error}\n")
    except KeyboardInterrupt:
        parser.exit(130)


if __name__ == "__main__":
    main()
