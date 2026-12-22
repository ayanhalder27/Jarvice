"""Live Windows acceptance tasks, using only session-owned fixtures."""

from unittest.mock import patch

from .actions import DOCUMENTS, RECORDS, Executor
from .guard import Stopped


def tasks():
    yield "Launch catalog", [["open", "catalog"]]
    yield "Search control", [["find", "catalog", "Search"]]
    yield "Search by ID prefix", [["type", "catalog", "CAT-"], ["invoke", "catalog", "Search"]]
    yield "Scroll to last record", [["scroll", "catalog", "Lantern Stock"]]
    for title in RECORDS:
        yield "Select " + title, [
            ["type", "catalog", title], ["invoke", "catalog", "Search"],
            ["find", "catalog", title], ["invoke", "catalog", title], ["wait", "catalog", title],
        ]
    yield "Launch Explorer", [["open", "explorer"]]
    for name in sorted(DOCUMENTS):
        yield "Select " + name, [
            ["find", "explorer", name], ["invoke", "explorer", name], ["wait", "explorer", name],
        ]
    yield "Launch Notepad", [["open", "notepad"], ["find", "notepad", "Text editor"]]
    yield "Verify empty draft", [["wait", "notepad", ""]]
    yield "Restore catalog", [["focus", "catalog"], ["wait", "catalog", "Lantern Stock"]]
    yield "Restore Explorer", [["focus", "explorer"], ["wait", "explorer", "Orchard Checklist"]]
    yield "Write and verify draft", [
        ["focus", "notepad"], ["type", "notepad", "Jarvis phase two."],
        ["wait", "notepad", "Jarvis phase two."],
    ]


def switch_focus(executor):
    windows = executor.windows
    executor.run([["focus", "notepad"]])
    original = windows.native
    query = windows.page.locator("#query")
    before = query.input_value()
    changed = []

    def resolve_and_switch(task, *args):
        editor = original(task, *args)
        if editor:
            windows.focus(task, "catalog")
            changed.append(editor)
        return editor

    with patch.object(windows, "native", resolve_and_switch):
        try:
            executor.run([["type", "notepad", "Unexpected write"]])
        except Stopped:
            if not changed or windows.guard.reason:
                raise
        else:
            raise AssertionError("Focus switch failed to block the write")
    if query.input_value() != before or changed[0].iface_value.CurrentValue != "":
        raise AssertionError("Unexpected text change after focus switch")
    print("Focus switch blocked. Both fields unchanged.", flush=True)


def verify(windows):
    executor = Executor(windows)
    suite = list(tasks())
    if len(suite) != 20:
        raise AssertionError("Expected 20 acceptance tasks")
    for number, (name, steps) in enumerate(suite, 1):
        if number == 20:
            switch_focus(executor)
        executor.run(steps)
        print(f"{number:02} PASS {name}", flush=True)
    print("20/20 passed. Wrong-window writes: 0.")
