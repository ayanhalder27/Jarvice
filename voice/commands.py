"""Conservative speech grammar and verified executor workflows."""

import re
import time
from dataclasses import dataclass

import win32gui

from executor.actions import Executor, RECORDS, DOCUMENTS
from executor.guard import Stopped
from executor.windows import PAGES


@dataclass(frozen=True)
class Intent:
    action: str
    value: str = ""


def parse(text, prepared=()):
    raw = text.strip()
    words = re.sub(r"[^a-z0-9]+", " ", raw.lower()).strip()
    words = words.removeprefix("please ").replace("note pad", "notepad")
    if words in {"stop", "cancel", "stop now", "jarvis stop", "never mind"}:
        return Intent("stop")
    if words in {"confirm", "confirm write"}:
        return Intent("confirm")
    if words in {"click the target", "click the target as soon as it appears"}:
        return Intent("react")
    if words in {"open notepad", "open notepad and put the cursor in the editor"}:
        return Intent("open", "notepad")
    if words in {"open explorer", "open file explorer", "open the documents folder"}:
        return Intent("open", "explorer")
    if words in {"open catalog", "open the catalog"}:
        return Intent("open", "catalog")
    for name in DOCUMENTS:
        if words == "select " + name.lower() + " in explorer":
            return Intent("document", name)
    for name in dict.fromkeys((*prepared, *RECORDS)):
        title = name.lower()
        if words in {f"find {title}", f"select {title}", f"find the {title} record in the catalog and select it",
                     f"search the catalog for {title} and select the record",
                     f"change that to {title}", f"change that to {title} select {title} instead",
                     f"select {title} instead"}:
            return Intent("find", name)
        if words in {f"copy {title} to notepad",
                     f"find {title} in the catalog and copy its title into the blank notepad draft"}:
            return Intent("transfer", name)
    match = re.fullmatch(r"(?:type|dictate)\s+(.+)", raw, re.I)
    if match:
        value = re.sub(r"^the following sentence exactly,? with a period at the end[.:]?\s+",
                       "", match[1], flags=re.I)
        if value.isprintable() and 0 < len(value) <= 240:
            return Intent("dictate", value)
    return Intent("unknown")


def prepare(text):
    """Precompute candidate labels from a partial transcript without touching the UI."""
    words = text.casefold()
    return tuple(title for title in RECORDS if title.casefold().split()[0] in words)


class Dialogue:
    def __init__(self, windows):
        self.windows = windows
        self.guard = windows.guard
        self.executor = Executor(windows)
        self.pending = None

    def activate(self, task, app):
        self.guard.check(task)
        existing = self.windows.windows.get(app)
        if existing and not win32gui.IsWindow(existing[0]):
            del self.windows.windows[app]
        if app in PAGES and app in self.windows.pages and self.windows.pages[app].is_closed():
            self.windows.windows.pop(app, None)
        # Re-resolve the session's window if an interrupted launch already opened it.
        if app not in self.windows.windows:
            hwnd = self.windows.locate(app)
            if hwnd and (app not in PAGES or app in self.windows.pages):
                self.windows.bind(app, hwnd)
        action = "focus" if app in self.windows.windows else "open"
        self.executor.run([[action, app]], task)

    def respond(self, task, intent):
        self.guard.check(task)
        pending, self.pending = self.pending, None
        if intent.action == "stop":
            self.guard.stop("Voice stop")
            return ""
        if intent.action == "confirm":
            if not pending or pending[0] + 1 != task or time.monotonic() > pending[1]:
                return "There is no current write to confirm."
            intent = pending[2]
        elif intent.action in {"dictate", "transfer"}:
            self.pending = task, time.monotonic() + 30, intent
            return f"Write this to the blank draft? {intent.value.rstrip('.')}."
        if intent.action == "unknown":
            return "Please repeat the command."
        if intent.action == "open":
            self.activate(task, intent.value)
            return {"notepad": "Notepad is focused.", "explorer": "Documents are open.",
                    "catalog": "The catalog is open."}[intent.value]
        if intent.action == "react":
            self.activate(task, "reaction")
            self.executor.run([["invoke", "reaction"]], task)
            return "Target clicked."
        if intent.action == "document":
            self.activate(task, "explorer")
            self.executor.run([["invoke", "explorer", intent.value]], task)
            return f"Selected {intent.value}."
        value = intent.value
        if intent.action in {"find", "transfer"}:
            self.activate(task, "catalog")
            self.executor.run([["type", "catalog", value], ["invoke", "catalog", "Search"],
                               ["invoke", "catalog", value], ["wait", "catalog", value]], task)
            if intent.action == "find":
                return f"Selected {value}."
            self.windows.check(task, "catalog")
            title = self.windows.page.locator("#results span").inner_text(timeout=500)
            if title != value:
                raise Stopped("The selected title changed")
            value = title
        if intent.action not in {"transfer", "dictate"}:
            raise ValueError("Unknown intent")
        self.activate(task, "notepad")
        self.executor.run([["type", "notepad", value], ["wait", "notepad", value]], task)
        return "Text verified in Notepad."
