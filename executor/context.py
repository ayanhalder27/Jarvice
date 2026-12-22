"""Scope control identities to the active window, document and display geometry."""

import ctypes
from ctypes import wintypes

import win32gui

from .guard import Stopped

dpi = ctypes.windll.user32.GetDpiForWindow
dpi.argtypes = [wintypes.HWND]
dpi.restype = wintypes.UINT

# Reloading creates a fresh document even if the URL stays the same.
WATCH_PAGE = """() => {
    if (!window.jarvisView) {
        const view = {revision: 0};
        const changed = () => view.revision++;
        new MutationObserver(changed).observe(document.documentElement, {
            attributes:true, childList:true, characterData:true, subtree:true
        });
        for (const event of ['focusin', 'focusout', 'resize', 'scroll', 'hashchange'])
            window.addEventListener(event, changed, true);
        window.jarvisView = view;
    }
    return [performance.timeOrigin, location.href, window.jarvisView.revision,
            innerWidth, innerHeight, devicePixelRatio];
}"""


class Screen:
    def __init__(self, windows):
        self.windows = windows
        self.scope = None
        self.controls = {}
        self.reader = None
        self.hits = 0

    def invalidate(self):
        self.scope = None
        self.controls.clear()
        if self.reader:
            self.reader.previous = self.reader.label = None

    def observe(self, task, app):
        hwnd = self.windows.check(task, app)
        page = self.windows.pages.get(app)
        view = page.evaluate(WATCH_PAGE) if page else None
        scope = (hwnd, self.windows.guard.view_epoch, win32gui.GetWindowRect(hwnd), dpi(hwnd), view)
        if self.scope != scope:
            self.invalidate()
            self.scope = scope
        return scope

    def browser(self, task, app, role, name):
        self.observe(task, app)
        key = role, name
        page = self.windows.pages[app]
        node = self.controls.get(key)
        if node is not None and node.evaluate("el => el.isConnected"):
            self.hits += 1
            return node
        matches = page.get_by_role(role, name=name, exact=True).element_handles()
        if len(matches) > 1:
            raise Stopped("Ambiguous browser control")
        if matches:
            self.controls[key] = matches[0]
            return matches[0]
        return None

    def native(self, task, app, role, labels):
        hwnd = self.observe(task, app)[0]
        key = role, tuple(sorted(labels))
        cached = self.controls.get(key)
        if cached:
            identity, control = cached
            info = control.element_info
            if (info.name in labels and info.control_type == role and control.is_visible()
                    and tuple(info.element.GetRuntimeId()) == identity):
                self.hits += 1
                return control
            self.invalidate()
        window = self.windows.desktop.window(handle=hwnd).wrapper_object()
        matches = [control for control in window.descendants(control_type=role)
                   if control.element_info.name in labels and control.is_visible()]
        if len(matches) > 1:
            raise Stopped("Ambiguous Windows control")
        if not matches:
            return None
        control = matches[0]
        self.controls[key] = tuple(control.element_info.element.GetRuntimeId()), control
        return control

    def visual_label(self, task, button):
        # Only unnamed result controls on our own offline page qualify for capture.
        self.windows.check(task, "catalog")
        page = self.windows.page
        if not button.evaluate("""el => el.matches('#results button') &&
                !el.textContent.trim() && !el.getAttribute('aria-label') &&
                !el.getAttribute('aria-labelledby') && el.childElementCount === 1 &&
                el.firstElementChild.matches('canvas')"""):
            raise Stopped("Control is outside the approved visual fallback")
        if not button.is_visible() or not button.is_enabled():
            raise Stopped("Visual control unavailable")
        surface = button.query_selector("canvas")
        # The screenshot clip is viewport-relative. Wait for the scroll event
        # before recording the revision, including on short or scaled windows.
        surface.scroll_into_view_if_needed(timeout=1500)
        pixels = surface.evaluate("""async el => {
            await new Promise(requestAnimationFrame);
            const r = el.getBoundingClientRect();
            if (r.top < 0 || r.bottom > innerHeight || r.left < 0 || r.right > innerWidth ||
                el.width * el.height > 500000) return null;
            return el.toDataURL();
        }""")
        scope = self.observe(task, "catalog")
        box = surface.bounding_box()
        if not pixels or not box or box["width"] * box["height"] > 500000:
            raise Stopped("Uncertain visual bounds")
        if not self.reader:
            from .vision import LabelReader
            self.reader = LabelReader()
        # No frame queue. If the UI changes during OCR, discard the stale result.
        self.windows.check(task, "catalog")
        # Hiding the caret changes inline styles and trips our mutation observer.
        image = page.screenshot(clip=box, caret="initial", scale="css", timeout=1500)
        label = self.reader.read(image)
        if self.observe(task, "catalog") != scope or surface.bounding_box() != box:
            raise Stopped("Page changed during recognition")
        if page.screenshot(clip=box, caret="initial", scale="css", timeout=1500) != image:
            raise Stopped("Visual label changed during recognition")
        self.windows.check(task, "catalog")
        return label, pixels

    def close(self):
        self.invalidate()
        if self.reader:
            self.reader.close()
            self.reader = None
