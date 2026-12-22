"""Check one frozen kit against the paired protocol and operator evidence."""

import argparse
import json
import math
from pathlib import Path

from benchmark.protocol import (FPS, SETTINGS_FIELDS, csv_rows, init_session, prompt_digest,
                                read_json)
from benchmark.report import p95, report
from .installer import digest, verify


def check_trials(session, bundle, version):
    settings = read_json(session / "settings.json")
    if settings["camera_fps"] != FPS or settings["agent_builds"]["jarvis"] != version:
        raise ValueError("Wrong frame rate or Jarvis build")
    package = bundle / "payload/benchmark"
    manifest = read_json(package / "fixtures.json")
    if read_json(session / "fixtures.json") != manifest:
        raise ValueError("Changed fixture definitions")
    for path in (package / "site").iterdir():
        if digest(session / "site" / path.name) != digest(path):
            raise ValueError(f"Fixture differs from the frozen build at {path.name}")
    prompts = {}
    for name, fixture in manifest["fixtures"].items():
        trial = {"test_id": name}
        prompts[name] = prompt_digest(package, trial, fixture)
        if prompt_digest(session, trial, fixture) != prompts[name]:
            raise ValueError(f"Changed prompt for {name}")
    for row in csv_rows(session / "captures.csv"):
        if row["prompt_sha256"] != prompts[row["test_id"]]:
            raise ValueError(f"Wrong prompt in {row['trial_id']}")
    results = report(session, session / "paired.md", title=f"Jarvis paired comparison · {version}")
    missing = [key for key in SETTINGS_FIELDS if not settings[key].strip()]
    if not settings["agent_builds"]["skydive"].strip():
        missing.append("Skydive build")
    issues = [f"Missing settings for {', '.join(missing)}"] if missing else []
    issues.extend(f"{name} {temperature} — {verdict}" for (name, temperature), verdict in results.items()
                  if verdict != "Pass")
    return issues


def check_stops(path, version):
    if not path.is_file():
        return ["Missing 100 live stop and focus trials"]
    rows = csv_rows(path)
    if len(rows) != 100:
        return ["Expected 100 takeover trials"]
    delays = []
    for number, row in enumerate(rows, 1):
        event = "stop" if number % 2 else "focus"
        if (row["build"] != version or row["mode"] != "live" or int(row["trial"]) != number
                or row["event"] != event or row["blocked"] != "True" or int(row["new_inputs"]) != 0):
            return [f"Failed or invalid live takeover trial {number}"]
        if event == "stop":
            delay = float(row["hotkey_ms"])
            if not math.isfinite(delay) or delay < 0:
                raise ValueError("Invalid hotkey measurement")
            delays.append(delay)
    return [] if p95(delays) <= 50 else [f"Hotkey p95 {p95(delays)} ms exceeded 50 ms"]


def check_attestation(path, version, fixtures):
    if not path.is_file():
        return ["Missing clean-account, disconnected network, endurance and redistribution evidence"]
    data = read_json(path)
    if data.get("build") != version:
        raise ValueError("Operator evidence is for another build")
    issues = []
    for key in ("clean_install", "upgrade", "rollback", "uninstall", "network_disconnected",
                "outbound_trace_reviewed", "no_remote_inference_or_telemetry", "rights_reviewed",
                "browser_open", "live_audio"):
        if data.get(key) is not True:
            issues.append(f"Unverified or failed {key}")
    for name in fixtures:
        if data.get("offline_workflow_and_spoken_reply", {}).get(name) is not True:
            issues.append(f"Missing offline result and spoken reply for {name}")
    for key in ("duration_s", "peak_mib", "pages_in_per_sec_p95", "audio_dropouts", "crashes",
                "dropped_stops", "stalls"):
        value = data.get(key)
        if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
            issues.append(f"Invalid or missing {key}")
        elif ((key == "duration_s" and value < 1800) or (key == "peak_mib" and value == 0)
              or (key in ("crashes", "dropped_stops") and value != 0) or (key == "stalls" and value >= 2)):
            issues.append(f"Endurance check failed for {key}")
    for field in ("operator", "trace_reference", "mixed_log_reference", "license_review_reference"):
        if not isinstance(data.get(field), str) or not data[field].strip():
            issues.append(f"Missing {field}")
    return issues


def audit(bundle, session, prepare=False):
    version = verify(bundle)
    if prepare:
        init_session(session)
        settings = read_json(session / "settings.json")
        settings["agent_builds"]["jarvis"] = version
        (session / "settings.json").write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    issues = check_trials(session, bundle, version)
    issues += check_stops(session / "takeover.csv", version)
    fixtures = read_json(session / "fixtures.json")["fixtures"]
    issues += check_attestation(session / "operator.json", version, fixtures)
    decision = "EXPERIMENTAL" if issues else "READY FOR RELEASE REVIEW"
    lines = [f"# Jarvis {version} · {decision}", "", f"Manifest SHA-256 `{digest(bundle / 'manifest.json')}`",
             "", "[Paired trial report](paired.md)", ""]
    lines.extend(f"- {issue}" for issue in issues)
    (session / "decision.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(decision, version, session / "decision.md")
    return not issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("session", type=Path)
    parser.add_argument("--prepare", action="store_true", help="Create a new, empty paired session")
    args = parser.parse_args()
    try:
        passed = audit(args.bundle, args.session, args.prepare)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Release check failed: {error}\n")
    if not passed and not args.prepare:
        parser.exit(2)
