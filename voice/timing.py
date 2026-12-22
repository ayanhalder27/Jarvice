"""Opt-in, bounded timing data. No speech, user text, titles or screenshots."""

import sqlite3
import statistics
import time
import uuid
from collections import deque
from contextlib import closing

from . import STATE


class Timings:
    def __init__(self, enabled=False):
        self.enabled = enabled
        self.rows = deque(maxlen=8192)
        self.session = uuid.uuid4().hex

    def add(self, task, stage, seconds):
        if self.enabled:
            self.rows.append((self.session, task, stage, round(seconds * 1000, 3)))

    def since(self, task, stage, start):
        self.add(task, stage, time.perf_counter() - start)

    def save(self, path=STATE / "timings.sqlite3"):
        # Called after the stream closes. Never access disk in the callback.
        if not self.rows:
            return
        path.parent.mkdir(exist_ok=True, parents=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS timings "
                       "(session TEXT, task INTEGER, stage TEXT, ms REAL)")
            db.executemany("INSERT INTO timings VALUES (?, ?, ?, ?)", self.rows.copy())
            db.execute("DELETE FROM timings WHERE rowid <= (SELECT max(rowid) - 50000 FROM timings)")
        self.rows.clear()


def summary(path):
    from benchmark.report import p95

    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        last = db.execute("SELECT session FROM timings ORDER BY rowid DESC LIMIT 1").fetchone()
        if not last:
            raise ValueError("No timing rows")
        stages = {}
        for name, ms in db.execute("SELECT stage, ms FROM timings WHERE session=?", last):
            stages.setdefault(name, []).append(ms)
    for name, values in sorted(stages.items()):
        yield name, len(values), round(statistics.median(values), 3), p95(values), max(values)


if __name__ == "__main__":
    import argparse
    import csv
    import sys
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Print the latest session's timing breakdown as CSV.")
    parser.add_argument("database", nargs="?", type=Path, default=STATE / "timings.sqlite3")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("stage", "count", "median_ms", "p95_ms", "max_ms"))
    writer.writerows(summary(args.database))
