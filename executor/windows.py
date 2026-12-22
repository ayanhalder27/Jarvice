"""Resolve only windows launched for this session and their approved controls."""

import os
import shutil
import subprocess
import uuid
from pathlib import Path

import win32gui
import win32process
from playwright.sync_api import sync_playwright

# Avoid writing machine-specific COM wrappers into a verified installation.
if os.environ.get("JARVIS_STATE"):
    import comtypes.client
    comtypes.client.gen_dir = None

from pywinauto import Desktop
from pywinauto.uia_defines import IUIA
from comtypes import COMError

from .guard import Stopped
from .context import Screen
from voice import STATE

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / "benchmark/data/documents"
SITE = (ROOT / "benchmark/site/index.html").as_uri()
PAGES = {"catalog": SITE + "?fixture=find", "reaction": SITE + "?fixture=react&seed=1001"}
CLASSES = {"notepad": "Notepad", "explorer": "CabinetWClass",
           "catalog": "Chrome_WidgetWin_1", "reaction": "Chrome_WidgetWin_1"}


def unique(matches):
    if len(matches) > 1:
        raise Stopped("Ambiguous target")
    return matches[0] if matches else None


class Windows:
    def __init__(self, guard, overlay=None, scale=None):
        self.guard = guard
        self.overlay = overlay
        self.scale = scale
        self.urls = PAGES.copy()
        self.screen = Screen(self)
        self.desktop = Desktop(backend="uia")
        self.tag = "Jarvis-" + uuid.uuid4().hex[:12]
        self.folder = STATE / self.tag
        self.folder.mkdir(parents=True)
        self.draft = self.folder / (self.tag + ".txt")
        self.draft.touch()
        self.documents = self.folder / (self.tag + "-docs")
        shutil.copytree(FILES, self.documents)
        self.windows = {}
        self.playwright = self.browser = None
        self.pages = {}

    @property
    def page(self):
        return self.pages["catalog"]

    def matches(self, hwnd, app):
        if not win32gui.IsWindow(hwnd) or win32gui.GetClassName(hwnd) != CLASSES[app]:
            return False
        title = win32gui.GetWindowText(hwnd).lstrip("*")
        if app == "explorer":
            return title.split(" - ")[0] in (self.documents.name, str(self.documents))
        if app == "notepad":
            return title.split(" - ")[0] in (self.draft.name, self.draft.stem)
        return title.startswith(self.tag + "-" + app + " - ")

    def locate(self, app):
        found = []

        def visit(hwnd, unused):
            if win32gui.IsWindowVisible(hwnd) and self.matches(hwnd, app):
                found.append(hwnd)

        win32gui.EnumWindows(visit, None)
        return unique(found)

    def bind(self, app, hwnd):
        self.windows[app] = hwnd, win32process.GetWindowThreadProcessId(hwnd)[1]

    def check_sensitive_focus(self):
        try:
            focused = IUIA().iuia.GetFocusedElement()
            if focused and focused.CurrentIsPassword:
                self.guard.stop("Password field focused")
                raise Stopped("Password field focused")
        except COMError as error:
            raise Stopped("Cannot establish focused control") from error

    def check(self, task, app, foreground=True):
        hwnd, pid = self.windows[app]
        if not self.matches(hwnd, app) or win32process.GetWindowThreadProcessId(hwnd)[1] != pid:
            raise Stopped("Window or active tab changed")
        if app in PAGES and (self.pages[app].is_closed() or self.pages[app].url != self.urls[app]):
            raise Stopped("Catalog navigation changed")
        self.check_sensitive_focus()
        self.guard.check(task, hwnd if foreground else None)
        return hwnd

    def open(self, task, app):
        if app in self.windows:
            raise ValueError("Window already opened")
        self.check_sensitive_focus()
        self.guard.check(task)
        if app in PAGES:
            if not self.playwright:
                self.playwright = sync_playwright().start()
            if not self.browser or not self.browser.is_connected():
                self.guard.check(task)
                args = ["--disable-background-networking", "--window-size=1000,760"]
                if self.scale is not None:
                    args.append(f"--force-device-scale-factor={self.scale}")
                self.browser = self.playwright.chromium.launch(channel="msedge", headless=False, args=args)
            self.guard.check(task)
            page = self.browser.new_page(no_viewport=True, offline=True)
            self.pages[app] = page
            page.on("framenavigated", lambda _: self.screen.invalidate())
            self.guard.check(task)
            page.goto(self.urls[app])
            self.guard.check(task)
            page.evaluate("tag => document.title = tag", self.tag + "-" + app)
        else:
            system = Path(os.environ["SystemRoot"])
            command = ([system / "System32/notepad.exe", self.draft] if app == "notepad"
                       else [system / "explorer.exe", self.documents])
            self.guard.check(task)
            subprocess.Popen(command)
        hwnd = self.guard.wait(task, lambda: self.locate(app), 15)
        self.bind(app, hwnd)
        self.check(task, app, foreground=False)
        self.focus(task, app)
        if app == "explorer":
            window = self.desktop.window(handle=hwnd).wrapper_object()
            self.guard.wait(task, lambda: window.descendants(control_type="ListItem"))
        if app == "catalog":
            self.guard.wait(task, lambda: self.page.locator("#query").is_visible())
        self.check(task, app)

    def focus(self, task, app):
        hwnd = self.check(task, app, foreground=False)
        if win32gui.IsIconic(hwnd):
            self.guard.check(task)
            win32gui.ShowWindow(hwnd, 9)
        if win32gui.GetForegroundWindow() != hwnd:
            element = self.desktop.window(handle=hwnd).wrapper_object().element_info.element
            self.check(task, app, foreground=False)
            element.SetFocus()
        self.guard.wait(task, lambda: win32gui.GetForegroundWindow() == hwnd)
        self.check(task, app)
        if app == "notepad":
            editor = self.guard.wait(task, lambda: self.native(
                task, app, "Document", {"Text editor"}))
            if not editor.has_keyboard_focus():
                self.check(task, app)
                editor.element_info.element.SetFocus()
            self.guard.wait(task, editor.has_keyboard_focus)

    def native(self, task, app, role, label):
        found = self.screen.native(task, app, role, label)
        self.check(task, app)
        return found

    def highlight_native(self, task, app, control, label):
        if self.overlay:
            hwnd = self.check(task, app)
            box = control.rectangle()
            self.overlay.highlight(task, hwnd, (box.left, box.top, box.right, box.bottom), label)

    def highlight_browser(self, task, app, node, label):
        if not self.overlay:
            return
        hwnd = self.check(task, app)
        # Edge's render child starts below the toolbar. DOM bounds are in CSS pixels.
        render = []

        def collect(child, unused):
            if (win32gui.GetClassName(child) == "Chrome_RenderWidgetHostHWND"
                    and win32gui.IsWindowVisible(child)):
                render.append(child)

        win32gui.EnumChildWindows(hwnd, collect, None)
        if len(render) != 1:
            return
        x, y = win32gui.ClientToScreen(render[0], (0, 0))
        left, top, right, bottom, scale = node.evaluate("""el => {
            const r = el.getBoundingClientRect();
            return [Math.max(0,r.left), Math.max(0,r.top), Math.min(innerWidth,r.right),
                    Math.min(innerHeight,r.bottom), devicePixelRatio];
        }""")
        if right > left and bottom > top:
            rect = (x + round(left * scale), y + round(top * scale),
                    x + round(right * scale), y + round(bottom * scale))
            self.overlay.highlight(task, hwnd, rect, label)

    def reset_catalog(self, task, moved=False, delayed=False, visual=False):
        url = PAGES["catalog"]
        if moved:
            url += "&layout=moved"
        if delayed:
            url += "&delay=yes"
        if visual:
            url += "&labels=visual"
        if "catalog" not in self.windows:
            self.urls["catalog"] = url
            self.open(task, "catalog")
            return
        self.focus(task, "catalog")
        hwnd = self.check(task, "catalog")
        self.urls["catalog"] = url
        self.page.goto(url)
        self.guard.check(task, hwnd)
        self.page.evaluate("tag => document.title = tag", self.tag + "-catalog")
        self.guard.wait(task, lambda: self.matches(hwnd, "catalog") and self.page.locator("#query").is_visible())
        self.check(task, "catalog")

    def react(self, task):
        page = self.pages["reaction"]
        self.check(task, "reaction")
        automatic = self.urls["reaction"].endswith("&arm=auto")
        if not automatic and page.locator("#arm").is_disabled():
            self.check(task, "reaction")
            page.reload()
            self.guard.check(task, self.windows["reaction"][0])
            page.evaluate("tag => document.title = tag", self.tag + "-reaction")
            hwnd = self.windows["reaction"][0]
            self.guard.wait(task, lambda: self.matches(hwnd, "reaction"))

        def invoke(button):
            node = unique(button.element_handles())
            if node is None or not node.is_visible() or not node.is_enabled():
                raise Stopped("Reaction control unavailable")
            self.check(task, "reaction")
            node.evaluate("""el => {
                if (!el.isConnected || !document.hasFocus() || el.disabled)
                    throw Error('Stale reaction control');
                el.click();
            }""")

        if not automatic:
            invoke(page.get_by_role("button", name="Arm target", exact=True))
        target = page.get_by_role("button", name="Target", exact=True)
        self.guard.wait(task, target.is_visible, 15 if automatic else 5)
        target_id = target.get_attribute("id", timeout=500)
        invoke(target)
        self.guard.wait(task, lambda: page.locator("#reaction-status").inner_text() == "Clicked " + target_id)

    def close(self):
        self.screen.close()
        if self.playwright:
            try:
                if self.browser:
                    self.browser.close()
            finally:
                self.playwright.stop()
