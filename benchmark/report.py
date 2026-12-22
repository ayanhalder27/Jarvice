"""Generate a frame-scored benchmark report and trial-level CSV."""

import json
import math
import statistics

from .protocol import (
    AGENTS, COUNTS, FPS, RESULT_FIELDS, TIME_FIELDS, csv_rows, digest, make_schedule, read_json,
    score_trial, write_csv,
)


def settings_digest(settings):
    common = {key: value for key, value in settings.items() if key != "agent_builds"}
    return digest(json.dumps(common, sort_keys=True).encode("utf-8"))


def p95(values):
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def load_results(session, manifest, settings, schedule):
    captures = {}
    scored = {}
    for row in csv_rows(session / "captures.csv"):
        trial_id = row["trial_id"]
        if trial_id not in schedule or trial_id in captures:
            raise ValueError(f"Unknown or duplicate capture {trial_id}")
        if any(row[key] != value for key, value in schedule[trial_id].items()):
            raise ValueError(f"Capture does not match schedule for {trial_id}")
        if row["fixture_version"] != manifest["version"] or row["settings_sha256"] != settings_digest(settings):
            raise ValueError(f"Fixture version or session settings changed after capturing {trial_id}")
        if row["agent_build"] != settings["agent_builds"][row["agent"]]:
            raise ValueError(f"The build recorded for {trial_id} differs from session settings")
        captures[trial_id] = row

    for annotation in csv_rows(session / "annotations.csv"):
        trial_id = annotation["trial_id"]
        if trial_id not in captures or trial_id in scored:
            raise ValueError(f"Missing capture or duplicate annotation for {trial_id}")
        capture = captures[trial_id]
        try:
            scored[trial_id] = score_trial(capture, manifest["fixtures"][capture["test_id"]], annotation)
        except ValueError as error:
            raise ValueError(f"{trial_id}: {error}") from error

    for test in manifest["fixtures"]:
        if len({row["prompt_sha256"] for row in captures.values() if row["test_id"] == test}) > 1:
            raise ValueError(f"Prompt recordings changed between {test} trials")
    return scored


def comparison(reference, candidate, count, metrics, temperature):
    if len(reference) != count or len(candidate) != count:
        pending = []
        if len(reference) != count:
            pending.append("Skydive reference")
        if len(candidate) != count:
            pending.append("Jarvis")
        return "Unverified · " + " and ".join(pending) + " pending"
    if sum(row["outcome"] == "success" for row in candidate) < sum(
        row["outcome"] == "success" for row in reference
    ):
        return "Fail · lower success count"

    reducers = (statistics.median, p95) if temperature == "warm" else (statistics.median,)
    differences = [
        reduce([row[metric] for row in candidate]) - reduce([row[metric] for row in reference])
        for metric in metrics for reduce in reducers
    ]
    frame_ms = 1000 / FPS
    if any(difference > frame_ms + 1e-9 for difference in differences):
        return "Fail · slower"
    if any(difference >= -frame_ms - 1e-9 for difference in differences):
        return "Unverified · repeat within one camera frame"
    return "Pass"


def display(value):
    return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", "")


def report(session, output, replay=None, *, title="Jarvis Phase 1 baseline"):
    manifest = read_json(session / "fixtures.json")
    settings = read_json(session / "settings.json")
    scheduled = csv_rows(session / "schedule.csv")
    if scheduled != list(make_schedule(manifest["fixtures"])):
        raise ValueError("Session schedule differs from the fixture protocol")
    schedule = {trial["trial_id"]: trial for trial in scheduled}
    scored = load_results(session, manifest, settings, schedule)
    write_csv(session / "results.csv", RESULT_FIELDS, [scored[key] for key in schedule if key in scored])
    verdicts = {}
    lines = [
        f"# {title}", "",
        f"Fixture build {manifest['version']}. Camera protocol {FPS} fps. "
        "Durations use camera frame differences. Failed trials use the full fixture timeout "
        "for reaction, first useful action, or completion.", "",
        "## Session settings", "",
        "| Setting | Value |", "| --- | --- |",
    ]
    for key, value in settings.items():
        if key == "agent_builds":
            for agent in AGENTS:
                lines.append(f"| {agent.title()} build | {display(value[agent] or 'Pending')} |")
        else:
            lines.append(f"| {key.replace('_', ' ').capitalize()} | {display(value or 'Pending')} |")

    lines += [
        "", "## Paired comparison", "",
        "| Fixture | Temperature | Skydive scored | Jarvis scored | Verdict |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for test_id in manifest["fixtures"]:
        for temperature, count in COUNTS.items():
            ref = [row for row in scored.values() if row["test_id"] == test_id
                   and row["temperature"] == temperature and row["agent"] == "skydive"]
            cand = [row for row in scored.values() if row["test_id"] == test_id
                    and row["temperature"] == temperature and row["agent"] == "jarvis"]
            metrics = ("reaction_ms",) if test_id == "react" else ("first_action_ms", "completion_ms")
            verdict = comparison(ref, cand, count, metrics, temperature)
            verdicts[test_id, temperature] = verdict
            lines.append(f"| {test_id.title()} | {temperature} | {len(ref)}/{count} | {len(cand)}/{count} | {verdict} |")

    lines += [
        "", "## Timing and correctness", "",
        "| Fixture | Agent | Temperature | Metric | Samples | Success / scored | Wrong | Timeouts | Wrong actions | Median ms | p95 ms | Min–max ms |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for test_id in manifest["fixtures"]:
        for temperature in COUNTS:
            for agent in AGENTS:
                rows = [row for row in scored.values() if row["test_id"] == test_id
                        and row["temperature"] == temperature and row["agent"] == agent]
                if not rows:
                    continue
                outcomes = [row["outcome"] for row in rows]
                errors = sum(row["wrong_actions"] for row in rows)
                for metric in TIME_FIELDS:
                    values = [row[metric] for row in rows if row[metric] is not None]
                    if not values:
                        continue
                    name = metric.removesuffix("_ms").replace("_", " ")
                    lines.append(
                        f"| {test_id.title()} | {agent.title()} | {temperature} | "
                        f"{name} | {len(values)} | {outcomes.count('success')}/{len(rows)} | "
                        f"{outcomes.count('wrong')} | {outcomes.count('timeout')} | {errors} | "
                        f"{statistics.median(values):.2f} | {p95(values):.2f} | "
                        f"{min(values):.2f}–{max(values):.2f} |"
                    )
    if not scored:
        lines += ["", "No camera-scored trials are available."]

    failures = [row for row in scored.values() if row["outcome"] != "success" or row["wrong_actions"]]
    if failures:
        lines += ["", "### Failures and wrong actions", "",
                  "| Trial | Outcome | Wrong actions | Observed result | Recording | Notes |",
                  "| --- | --- | ---: | --- | --- | --- |"]
        for row in failures:
            values = [display(row[key]) for key in (
                "trial_id", "outcome", "wrong_actions", "observed_result", "recording", "notes"
            )]
            lines.append("| " + " | ".join(values) + " |")

    if replay is not None:
        replay_rows = csv_rows(replay)
        lines += ["", "## Fixture replay", "",
                  "Browser-only fixture verification using a fixed seed and a fresh page for each attempt. "
                  "These trials do not enter the paired camera comparison.", "",
                  "| Attempt | Seed | Visible target | Clicked target | Browser reaction ms | Outcome |",
                  "| ---: | ---: | --- | --- | ---: | --- |"]
        for row in replay_rows:
            cells = [display(row[field]) for field in (
                "attempt", "seed", "target_id", "clicked_id", "reaction_ms", "outcome"
            )]
            lines.append("| " + " | ".join(cells) + " |")
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return verdicts
