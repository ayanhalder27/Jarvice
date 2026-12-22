"""Resolve only windows launched for this session and their approved controls."""

import os
import shutil
import subprocess
import uuid
from pathlib import Path

import win32gui
import win32process
from playwright.sync_api import sync_playwright
from pywinauto import Desktop

from .guard import Stopped

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / "benchmark/data/documents"
CATALOG = (ROOT / "benchmark/site/index.html").as_uri() + "?fixture=find"
CLASSES = {"notepad": "Notepad", "explorer": "CabinetWClass", "catalog": "Chrome_WidgetWin_1"}


def unique(matches):
    if len(matches) > 1:
        raise Stopped("Ambiguous target")
    return matches[0] if matches else None


class Windows:
    def __init__(self, guard):
        self.guard = guard
        self.desktop = Desktop(backend="uia")
        self.tag = "Jarvis-" + uuid.uuid4().hex[:12]
        self.folder = ROOT / ".benchmark-work" / self.tag
        self.folder.mkdir(parents=True)
        self.draft = self.folder / (self.tag + ".txt")
        self.draft.touch()
        self.documents = self.folder / (self.tag + "-docs")
        shutil.copytree(FILES, self.documents)
        self.windows = {}
        self.playwright = self.browser = self.page = None

    def matches(self, hwnd, app):
        if not win32gui.IsWindow(hwnd) or win32gui.GetClassName(hwnd) != CLASSES[app]:
            return False
        title = win32gui.GetWindowText(hwnd).lstrip("*")
        if app == "explorer":
            return title.split(" - ")[0] in (self.documents.name, str(self.documents))
        if app == "notepad":
            return title.split(" - ")[0] in (self.draft.name, self.draft.stem)
        return title.startswith(self.tag + " - ")

    def locate(self, app):
        found = []

        def visit(hwnd, unused):
            if win32gui.IsWindowVisible(hwnd) and self.matches(hwnd, app):
                found.append(hwnd)

        win32gui.EnumWindows(visit, None)
        return unique(found)

    def check(self, task, app, foreground=True):
        hwnd, pid = self.windows[app]
        if not self.matches(hwnd, app) or win32process.GetWindowThreadProcessId(hwnd)[1] != pid:
            raise Stopped("Window or active tab changed")
        if app == "catalog" and (self.page.is_closed() or self.page.url != CATALOG):
            raise Stopped("Catalog navigation changed")
        self.guard.check(task, hwnd if foreground else None)
        return hwnd

    def open(self, task, app):
        if app in self.windows:
            raise ValueError("Window already opened")
        self.guard.check(task)
        if app == "catalog":
            self.playwright = sync_playwright().start()
            self.guard.check(task)
            self.browser = self.playwright.chromium.launch(
                channel="msedge", headless=False, args=["--disable-background-networking"])
            self.guard.check(task)
            self.page = self.browser.new_page(viewport={"width": 820, "height": 320}, offline=True)
            self.guard.check(task)
            self.page.goto(CATALOG)
            self.guard.check(task)
            self.page.evaluate("tag => document.title = tag", self.tag)
        else:
            system = Path(os.environ["SystemRoot"])
            command = ([system / "System32/notepad.exe", self.draft] if app == "notepad"
                       else [system / "explorer.exe", self.documents])
            self.guard.check(task)
            subprocess.Popen(command)
        hwnd = self.guard.wait(task, lambda: self.locate(app), 15)
        self.windows[app] = hwnd, win32process.GetWindowThreadProcessId(hwnd)[1]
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
        hwnd = self.check(task, app)
        window = self.desktop.window(handle=hwnd).wrapper_object()
        controls = window.descendants(control_type=role)
        found = unique([control for control in controls
                        if control.element_info.name in label and control.is_visible()])
        self.check(task, app)
        return found

    def close(self):
        if self.playwright:
            try:
                if self.browser:
                    self.browser.close()
            finally:
                self.playwright.stop()
