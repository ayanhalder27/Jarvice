"""Run a JSON workflow or the Phase 2 live checks on Windows."""

import argparse
import json
import time
from pathlib import Path

from .actions import Executor, validate
from .guard import Guard, Stopped
from .windows import Windows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--run", type=Path, metavar="WORKFLOW.json")
    args = parser.parse_args()
    if args.run:
        steps = json.loads(args.run.read_text(encoding="utf-8-sig"))
        if not isinstance(steps, list) or not steps:
            parser.error("Provide a nonempty array of actions")
        for step in steps:
            validate(step)

    print("Starting in one second. F12 or physical input stops this run.", flush=True)
    time.sleep(1)
    with Guard() as guard:
        windows = Windows(guard)
        print("Scratch files:", windows.folder, flush=True)
        try:
            if args.verify:
                from .checks import verify
                verify(windows)
            else:
                Executor(windows).run(steps)
                print("Verified all actions.")
        finally:
            windows.close()


if __name__ == "__main__":
    try:
        main()
    except (Stopped, ValueError, TimeoutError, LookupError, OSError) as error:
        raise SystemExit(f"Workflow stopped: {error}") from None
