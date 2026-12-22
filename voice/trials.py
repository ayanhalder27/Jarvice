"""Match one scheduled Jarvis camera trial to approved local fixtures only."""

from urllib.parse import urlencode

from benchmark.protocol import ROOT, WEB_FIXTURES, make_schedule, read_json
from executor.windows import SITE
from .speech import read_prompt


def scheduled(trial_id):
    fixtures = read_json(ROOT / "fixtures.json")["fixtures"]
    for row in make_schedule(fixtures):
        if row["agent"] == "jarvis" and row["trial_id"] == trial_id:
            return row
    raise ValueError("Use a Jarvis trial ID from schedule.csv")


def prepare_trial(session, row):
    """Do not preselect a record or bypass write confirmation."""
    task = session.guard.begin()
    windows = session.windows
    test = row["test_id"]
    if row["temperature"] == "warm":
        session.recognizer.decode(read_prompt(ROOT / "prompts/launch-1.wav"),
                                  lambda: not session.audio.active(task))
        session.guard.check(task)
    if test in ("transfer", "dictate"):
        windows.open(task, "notepad")
    if test in WEB_FIXTURES:
        app = "reaction" if test == "react" else "catalog"
        params = dict(fixture=test, seed=row["seed"], trial=row["trial_id"])
        if test == "react":
            params["arm"] = "auto"
        windows.urls[app] = SITE + "?" + urlencode(params)
        windows.open(task, app)
    print("Prepared", row["trial_id"], flush=True)
