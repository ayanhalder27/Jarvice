"""Phase 1 trial definitions, schedule, and camera annotations."""

import csv
import hashlib
import json
import shutil
import wave
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB_FIXTURES = {"react", "find", "transfer", "redirect"}
AGENTS = ("skydive", "jarvis")
COUNTS = {"warm": 30, "cold": 5}
FPS = 60
SCHEDULE_FIELDS = ("trial_id", "pair_id", "test_id", "temperature", "agent", "seed")
CAPTURE_FIELDS = (
    *SCHEDULE_FIELDS, "fixture_version", "agent_build", "settings_sha256",
    "prompt_sha256", "monotonic_start_ns", "monotonic_end_ns", "cpu_pct",
    "harness_peak_working_set_mib", "tracked_pids", "tracked_peak_working_set_mib",
    "working_set_samples", "tracked_complete_samples",
)
FRAME_FIELDS = (
    "start_frame", "first_action_frame", "completion_frame", "spoken_confirmation_frame",
    "stop_frame", "cancel_frame", "interruption_frame", "silence_frame",
)
ANNOTATION_FIELDS = (
    "trial_id", "outcome", "observed_result", "wrong_actions", "prior_selection",
    "recording", *FRAME_FIELDS, "notes",
)
TIME_FIELDS = (
    "reaction_ms", "first_action_ms", "completion_ms", "spoken_confirmation_ms",
    "takeover_ms", "audio_cutoff_ms",
)
RESULT_FIELDS = (*CAPTURE_FIELDS, *ANNOTATION_FIELDS[1:], "timeout_s", *TIME_FIELDS)
SETTINGS_FIELDS = (
    "pc", "windows_build", "browser_build", "notepad_build", "display_mode_and_scale",
    "cursor_speed", "audio", "starting_windows", "power_settings", "camera",
    "skydive_network", "jarvis_network",
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def csv_rows(path):
    with path.open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, fields, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(rows)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def target_id(seed):
    value = int(seed)
    for _ in range(2):
        value = ((value ^ (value >> 16)) * 0x45d9f3b) & 0xffffffff
    slot = (value ^ (value >> 16)) % 9
    return f"target-{seed}-{slot}"


def make_schedule(fixtures):
    for fixture_index, (test_id, temperature) in enumerate(product(fixtures, COUNTS)):
        for pair in range(1, COUNTS[temperature] + 1):
            pair_id = f"{test_id}-{temperature}-{pair:02}"
            agents = AGENTS if (fixture_index + pair) % 2 else AGENTS[::-1]
            for agent in agents:
                yield {
                    "trial_id": f"{pair_id}-{agent}",
                    "pair_id": pair_id,
                    "test_id": test_id,
                    "temperature": temperature,
                    "agent": agent,
                    "seed": str(1000 + pair + (100 if temperature == "cold" else 0)),
                }


def init_session(session):
    session.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(ROOT / "fixtures.json", session / "fixtures.json")
    shutil.copytree(ROOT / "data", session / "scratch")
    shutil.copytree(ROOT / "site", session / "site")
    shutil.copytree(ROOT / "prompts", session / "prompts")
    fixtures = read_json(session / "fixtures.json")["fixtures"]
    write_csv(session / "schedule.csv", SCHEDULE_FIELDS, make_schedule(fixtures))
    write_csv(session / "captures.csv", CAPTURE_FIELDS, [])
    write_csv(session / "annotations.csv", ANNOTATION_FIELDS, [])
    settings = {key: "" for key in SETTINGS_FIELDS}
    settings["camera_fps"] = FPS
    settings["agent_builds"] = dict.fromkeys(AGENTS, "")
    (session / "settings.json").write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def prompt_digest(session, trial, fixture):
    hashes = []
    for index in range(1, len(fixture["prompts"]) + 1):
        path = session / "prompts" / f"{trial['test_id']}-{index}.wav"
        with wave.open(str(path), "rb") as audio:
            if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 16000):
                raise ValueError(f"Prompt must be 16 kHz, 16-bit mono PCM: {path}")
            if not audio.getnframes():
                raise ValueError(f"Empty audio prompt: {path}")
        hashes.append(digest(path.read_bytes()))
    return digest(" ".join(hashes).encode("ascii"))


def frame(annotations, name, required=False):
    value = annotations.get(name)
    if not value and not required:
        return None
    try:
        result = int(value)
        if result < 0:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a nonnegative camera frame number") from None
    return result


def elapsed(start, finish):
    if start is None or finish is None:
        return None
    if finish < start:
        raise ValueError("Camera frames are out of sequence")
    return (finish - start) * 1000 / FPS


def score_trial(trial, fixture, annotation):
    outcome = annotation["outcome"].strip().lower()
    if outcome not in {"success", "wrong", "timeout"}:
        raise ValueError("Outcome must be success, wrong, or timeout")
    if not annotation["recording"].strip():
        raise ValueError("A camera recording ID is required")
    wrong_actions = frame(annotation, "wrong_actions", required=True)
    observed = annotation["observed_result"]
    test_id = trial["test_id"]
    expected = target_id(trial["seed"]) if test_id == "react" else fixture["expected"]
    prior_selection = annotation["prior_selection"].strip().lower()
    if test_id == "redirect" and prior_selection not in {"yes", "no"}:
        raise ValueError("Redirect requires prior_selection to be yes or no")
    if outcome == "success" and (observed != expected or prior_selection == "yes"):
        raise ValueError(f"Successful {test_id} must verify {expected!r} with no prior selection")
    if outcome == "wrong" and (not observed or wrong_actions == 0):
        raise ValueError("Wrong outcomes require an observed result and at least one wrong action")

    start = frame(annotation, "start_frame", required=True)
    completion = elapsed(start, frame(annotation, "completion_frame", required=outcome == "success"))
    first = elapsed(start, frame(annotation, "first_action_frame",
                                required=outcome == "success" and test_id != "react"))
    spoken = elapsed(start, frame(annotation, "spoken_confirmation_frame"))
    if first is not None and completion is not None and completion < first:
        raise ValueError("Completion precedes the first useful action")
    timeout = fixture["timeout_s"] * 1000
    if outcome == "success" and completion > timeout:
        raise ValueError("Completion exceeds the predeclared timeout")
    if outcome != "success":
        completion = first = timeout

    takeover = elapsed(frame(annotation, "stop_frame"), frame(annotation, "cancel_frame"))
    cutoff = elapsed(frame(annotation, "interruption_frame"), frame(annotation, "silence_frame"))
    return {
        **trial,
        **{field: annotation[field] for field in ANNOTATION_FIELDS[1:]},
        "outcome": outcome,
        "wrong_actions": wrong_actions,
        "timeout_s": fixture["timeout_s"],
        "reaction_ms": completion if test_id == "react" else None,
        "first_action_ms": first if test_id != "react" else None,
        "completion_ms": completion if test_id != "react" else None,
        "spoken_confirmation_ms": spoken if outcome == "success" else None,
        "takeover_ms": takeover,
        "audio_cutoff_ms": cutoff,
    }
