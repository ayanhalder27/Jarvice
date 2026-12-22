"""Only explicit operations on the local benchmark are dispatchable."""

import win32gui

from .guard import Stopped
from .windows import FILES, unique

RECORDS = {
    "Harbor Inventory": "CAT-104", "Harbor Schedule": "CAT-106",
    "Orchard Maintenance": "CAT-208", "Orchard Map": "CAT-211",
    "Furnace Inspection": "CAT-302", "Lantern Checklist": "CAT-309",
    "Lantern Stock": "CAT-310",
}
DOCUMENTS = {p.stem: p.name for p in FILES.glob("*.txt")}
APPS = {"notepad", "explorer", "catalog", "reaction"}


def validate(step):
    if not isinstance(step, list) or not all(isinstance(x, str) for x in step):
        raise ValueError("Expected a list of strings")
    if len(step) not in (2, 3):
        raise ValueError("Invalid action length")
    action, app = step[:2]
    if len(step) == 2:
        if action in ("open", "focus") and app in APPS:
            return
        if action == "invoke" and app == "reaction":
            return
    else:
        label = step[2]
        if app == "notepad":
            if action == "find" and label == "Text editor":
                return
            if action in ("type", "wait") and len(label) <= 4096 and label.isprintable():
                return
        if app == "explorer" and label in DOCUMENTS and action in ("find", "invoke", "wait"):
            return
        if app == "catalog":
            if action == "type" and label in {*RECORDS, "Harbor", "Orchard", "Lantern", "CAT-"}:
                return
            if action in ("find", "invoke") and label in {*RECORDS, "Search"}:
                return
            if action in ("wait", "scroll") and label in RECORDS:
                return
    raise ValueError("Unapproved action, application or target")


class Executor:
    def __init__(self, windows):
        self.windows = windows
        self.guard = windows.guard
        self.last_write = None

    def run(self, steps, task=None):
        opened = set(self.windows.windows)
        for step in steps:
            validate(step)
            action, app = step[:2]
            if action == "open":
                if app in opened:
                    raise ValueError("Application already open")
                opened.add(app)
            elif app not in opened:
                raise ValueError("Open the application before using it")
        if task is None:
            task = self.guard.begin()
        for step in steps:
            self.guard.check(task)
            action, app = step[:2]
            if action == "open":
                self.windows.open(task, app)
            elif action == "focus":
                self.windows.focus(task, app)
            elif app == "reaction":
                self.windows.react(task)
            elif app == "catalog":
                self.catalog(task, action, step[2])
            elif app == "explorer":
                self.explorer(task, action, step[2])
            else:
                self.notepad(task, action, step[2])
            self.windows.check(task, app)

    def lookup(self, task, resolve):
        for attempt in range(2):
            self.guard.check(task)
            control = resolve()
            if control is not None:
                return control
            if attempt == 0:
                self.guard.changed.clear()
                self.guard.changed.wait(0.25)
        raise LookupError("Control missing after one retry")

    def notepad(self, task, action, label):
        editor = self.lookup(task, lambda: self.windows.native(
            task, "notepad", "Document", {"Text editor"}))
        if action == "find":
            return
        value = editor.iface_value
        if action == "type":
            if (editor.element_info.element.CurrentIsPassword or value.CurrentValue
                    or value.CurrentIsReadOnly or not editor.has_keyboard_focus()):
                raise Stopped("Expected a focused, empty, writable draft")
            self.write_editor(task, editor, "", label)
        self.guard.wait(task, lambda: value.CurrentValue == label)

    def replace_draft(self, task, before, text):
        if not before or len(text) >= len(before) or (text and not text.isprintable()):
            raise Stopped("Invalid edit")
        editor = self.lookup(task, lambda: self.windows.native(
            task, "notepad", "Document", {"Text editor"}))
        if editor.element_info.element.CurrentIsPassword or not editor.has_keyboard_focus():
            raise Stopped("Expected a focused draft")
        self.write_editor(task, editor, before, text)
        self.guard.wait(task, lambda: editor.iface_value.CurrentValue == text)
        self.windows.check(task, "notepad")

    def write_editor(self, task, editor, before, text):
        self.windows.highlight_native(task, "notepad", editor, "Notepad draft")
        value = editor.iface_value
        if value.CurrentIsReadOnly or value.CurrentValue != before:
            raise Stopped("The draft has changed")
        hwnd = self.windows.check(task, "notepad")
        if not editor.handle or not win32gui.IsChild(hwnd, editor.handle) or not editor.has_keyboard_focus():
            raise Stopped("Editor no longer belongs to the focused window")
        self.guard.check(task, hwnd)
        value.SetValue(text)
        self.last_write = task, hwnd, editor.handle

    def read_draft(self, task):
        editor = self.lookup(task, lambda: self.windows.native(
            task, "notepad", "Document", {"Text editor"}))
        if not editor.has_keyboard_focus() or editor.element_info.element.CurrentIsPassword:
            raise Stopped("Cannot verify draft")
        text = editor.iface_value.CurrentValue
        self.windows.check(task, "notepad")
        return text

    def results(self, task):
        self.windows.check(task, "catalog")
        titles = tuple(title for title, _, _ in self.records(task))
        if not titles or len(set(titles)) != len(titles) or any(t not in RECORDS for t in titles):
            raise Stopped("Unexpected or ambiguous catalog results")
        self.windows.check(task, "catalog")
        return titles

    def records(self, task):
        self.windows.check(task, "catalog")
        buttons = self.windows.page.locator("#results button").element_handles()
        if len(buttons) > len(RECORDS):
            raise Stopped("Unexpected result count")
        rows = []
        for button in buttons:
            title = button.query_selector("span")
            pixels = None
            if title:
                name = title.inner_text()
                if name not in RECORDS or button.inner_text() != f"{name} ({RECORDS[name]})":
                    raise Stopped("Unrecognized record")
            else:
                name, pixels = self.windows.screen.visual_label(task, button)
            if name not in RECORDS:
                raise Stopped("Unknown visual record")
            rows.append((name, button, pixels))
        return rows

    def explorer(self, task, action, label):
        item = self.lookup(task, lambda: self.windows.native(
            task, "explorer", "ListItem", {label, DOCUMENTS[label]}))
        if action == "find":
            return
        selection = item.iface_selection_item
        if action == "invoke":
            self.windows.highlight_native(task, "explorer", item, label)
            self.windows.check(task, "explorer")
            selection.Select()
        self.guard.wait(task, lambda: selection.CurrentIsSelected)

    def catalog(self, task, action, label):
        page = self.windows.page
        self.windows.check(task, "catalog")
        if action == "wait":
            expected = RECORDS[label]
            self.guard.wait(task, lambda: page.locator("#selection").get_attribute(
                "data-record-id", timeout=500) == expected)
            return
        if action == "type":
            role, name = "searchbox", "Search catalog"
        else:
            role = "button"
            name = "Search" if label == "Search" else "{} ({})".format(label, RECORDS[label])

        pixels = None

        def resolve():
            nonlocal pixels
            found = self.windows.screen.browser(task, "catalog", role, name)
            if found is None and label in RECORDS and role == "button":
                match = unique([(node, image) for title, node, image in self.records(task)
                                if title == label])
                if match:
                    found, pixels = match
            return found

        node = self.lookup(task, resolve)
        if not node.is_visible() or not node.is_enabled():
            raise Stopped("Control is unavailable")
        if action == "find":
            return
        if pixels:
            node.scroll_into_view_if_needed(timeout=1500)
        self.windows.highlight_browser(task, "catalog", node, name)
        if action == "invoke" and label == "Search":
            query = page.locator("#query").input_value(timeout=500)
            expected = [name for name in RECORDS if query in name or query in RECORDS[name]]
            if not query or not expected:
                raise Stopped("Expected an approved, nonempty search")
        hwnd = self.windows.check(task, "catalog")
        self.guard.check(task, hwnd)
        # Resolve and act on the same DOM node. No global keystrokes or pointer input.
        applied = node.evaluate("""(el, [action, value, name, pixels]) => {
            if (!el.isConnected || !document.hasFocus() || el.disabled ||
                el.type === 'password' || document.activeElement?.type === 'password')
                return false;
            if (action === 'type') {
                if (!el.matches('#query[type=search]')) return false;
            } else if (value === 'Search') {
                if (!el.matches('#search-form button') || el.innerText !== name) return false;
            } else {
                if (!el.matches('#results button')) return false;
                if (pixels) {
                    const canvas = el.querySelector('canvas');
                    if (!canvas || canvas.toDataURL() !== pixels) return false;
                } else if (el.innerText !== name) return false;
            }
            if (action === 'type') {
                el.value = value;
                el.dispatchEvent(new Event('input', {bubbles:true}));
            } else if (action === 'scroll') {
                el.scrollIntoView({block:'center', behavior:'instant'});
            } else {
                el.click();
            }
            return true;
        }""", [action, label, name, pixels])
        if not applied:
            raise Stopped("Catalog control changed before dispatch")
        if action == "type":
            self.guard.wait(task, lambda: node.input_value() == label)
        elif action == "scroll":
            self.guard.wait(task, lambda: node.evaluate(
                "el => el.getBoundingClientRect().top >= 0 && el.getBoundingClientRect().bottom <= innerHeight"))
        elif label == "Search":
            self.guard.wait(task, lambda: page.locator("#results button").count() == len(expected))
            if list(self.results(task)) != expected:
                raise Stopped("The result order or identity changed")
        else:
            self.catalog(task, "wait", label)
