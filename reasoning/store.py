"""Explicitly saved speech preferences and read-only workflow shortcuts."""

import re
import sqlite3
from contextlib import closing

from voice import ROOT
from .schema import Command

DATABASE = ROOT / ".benchmark-work" / "jarvis.sqlite3"
PREFERENCES = {"model": ("tiny", "base"), "voice": ("kokoro", "windows")}


def permitted(workflow):
    command = Command.model_validate(workflow)
    if command.action not in {"open", "find", "document", "search", "react"}:
        raise ValueError("Only approved, non-writing workflows can be saved")
    return command


def save(key, value, path=DATABASE):
    if key in PREFERENCES:
        if value not in PREFERENCES[key]:
            raise ValueError("Invalid preference")
    else:
        if not re.fullmatch(r"shortcut [a-z]+(?: [a-z]+){0,4}", key):
            raise ValueError("Use one to five words for a shortcut name")
        value = permitted(value).model_dump_json()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS approved (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("INSERT OR REPLACE INTO approved VALUES (?, ?)", (key, value))


def load(path=DATABASE):
    prefs, shortcuts = {}, {}
    if path.exists():
        with closing(sqlite3.connect(path)) as db:
            for key, value in db.execute("SELECT name, value FROM approved"):
                if key in PREFERENCES and value in PREFERENCES[key]:
                    prefs[key] = value
                elif key.startswith("shortcut "):
                    shortcuts[key] = permitted(Command.model_validate_json(value))
    return prefs, shortcuts
