"""Conservative speech grammar and verified executor workflows."""

import re
import time
from dataclasses import dataclass

import win32gui

from executor.actions import Executor, RECORDS, DOCUMENTS
from executor.guard import Stopped
from executor.windows import PAGES
from reasoning.schema import Command, command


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
        self.draft = None
        self.results = ()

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

    def respond(self, task, request, question="Please repeat the command."):
        self.guard.check(task)
        pending, self.pending = self.pending, None
        if isinstance(request, Intent):
            request = from_intent(request)
        request = Command.model_validate(request)
        if request.action == "stop":
            self.guard.stop("Voice stop")
            return ""
        if request.action == "clarify":
            return question
        if request.action == "confirm":
            if not pending or pending[0] + 1 != task or time.monotonic() > pending[1]:
                return "There is no current write to confirm."
            request = Command.model_validate(pending[2])
        elif request.action in {"dictate", "transfer", "replace", "clear"}:
            self.pending = task, time.monotonic() + 30, request
            if request.action == "clear":
                return "Delete the last dictation from the draft? Say confirm to clear it."
            value = request.arguments.get("text", request.target)
            if request.action == "replace":
                return f"Replace the draft with this shorter version? {value}"
            return f"Write this to the blank draft? {value.rstrip('.')}."
        return self._execute(task, request)

    def _execute(self, task, request):
        action, target = request.action, request.target
        self.guard.check(task)
        self.windows.check_sensitive_focus()
        if action == "open":
            self.activate(task, target)
            return {"notepad": "Notepad is focused.", "explorer": "Documents are open.",
                    "catalog": "The catalog is open."}[target]
        if action == "react":
            self.activate(task, "reaction")
            self.executor.run([["invoke", "reaction"]], task)
            return "Target clicked."
        if action == "document":
            self.activate(task, "explorer")
            self.executor.run([["invoke", "explorer", target]], task)
            return f"Selected {target}."
        if action in {"replace", "clear"}:
            if self.draft != request.arguments["before"] or "notepad" not in self.windows.windows:
                raise Stopped("No matching session draft")
            self.executor.run([["focus", "notepad"]], task)
            text = request.arguments.get("text", "")
            self.executor.replace_draft(task, self.draft, text)
            self.draft = text or None
            return "Draft shortened." if text else "Draft cleared."
        if action == "choose":
            if target not in self.results:
                raise Stopped("No matching search context")
            self.executor.run([["focus", "catalog"]], task)
            if self.executor.results(task) != self.results:
                self.results = ()
                raise Stopped("Search results changed")
            self.executor.run([["invoke", "catalog", target], ["wait", "catalog", target]], task)
            return f"Selected {target}."
        value = request.arguments.get("text", target)
        if action in {"find", "transfer", "search"}:
            self.results = ()
            self.activate(task, "catalog")
            self.executor.run([["type", "catalog", target], ["invoke", "catalog", "Search"]], task)
            self.results = self.executor.results(task)
            if action == "search":
                return f"Found {len(self.results)} records. " + ", ".join(self.results) + "."
            if self.results != (target,):
                raise Stopped("Unexpected record list")
            self.executor.run([["invoke", "catalog", target], ["wait", "catalog", target]], task)
            if action == "find":
                return f"Selected {target}."
            value = self.results[0]
        if action not in {"transfer", "dictate"}:
            raise ValueError("Unknown command")
        self.activate(task, "notepad")
        self.executor.run([["type", "notepad", value], ["wait", "notepad", value]], task)
        readback = self.executor.read_draft(task)
        if readback != value:
            raise Stopped("Draft did not match the selected record")
        self.draft = readback
        if action == "transfer":
            return f"Notepad reads: {readback}."
        return "Text verified in Notepad."


def from_intent(intent):
    if intent.action in {"stop", "confirm"}:
        return command(intent.action)
    if intent.action == "dictate":
        return command("dictate", "notepad", text=intent.value)
    if intent.action == "react":
        return command("react", "reaction")
    if intent.action == "unknown":
        return command("clarify")
    return command(intent.action, intent.value)
