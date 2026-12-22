"""Live Phase 5 acceptance checks on the session's offline windows."""

import time
from contextlib import closing

import win32con
import win32gui
from PySide6.QtCore import QMetaObject, Qt

from executor.actions import Executor
from executor.context import dpi
from executor.guard import Stopped
from executor.overlay import run_overlay
from executor.windows import Windows, unique
from . import ROOT
from .audio import Audio, SILENCE
from .commands import Intent
from .session import Session
from .speech import read_prompt


def check_outline(windows, task):
    """Compare the actual preview HWND against Edge's independent UIA bounds."""
    hwnd = windows.check(task, "catalog")
    root = windows.desktop.window(handle=hwnd).wrapper_object()
    control = windows.guard.wait(task, lambda: unique([
        item for item in root.descendants(control_type="Button")
        if item.element_info.name == "Search" and item.is_visible()
    ]))
    box = control.rectangle()
    expected = (box.left, box.top, box.right, box.bottom)
    node = windows.screen.browser(task, "catalog", "button", "Search")
    windows.highlight_browser(task, "catalog", node, "Search")
    preview = windows.overlay.preview.hwnd
    windows.guard.wait(task, lambda: win32gui.IsWindowVisible(preview), 1)
    left, top, right, bottom = win32gui.GetWindowRect(preview)
    # The border is padded by five Qt logical pixels on each side.
    pad = round(5 * dpi(preview) / 96)
    actual = (left + pad, top + pad, right - pad, bottom - pad)
    error = max(abs(a - b) for a, b in zip(actual, expected))
    if error > 3:
        raise AssertionError(f"Preview {actual} missed UIA bounds {expected}")
    windows.check(task, "catalog")
    return error


def check_scale(windows, task):
    windows.reset_catalog(task)
    if windows.page.evaluate("devicePixelRatio") != windows.scale:
        raise AssertionError("Edge did not apply the requested scale")
    normal = check_outline(windows, task)
    executor = Executor(windows)
    executor.run([["type", "catalog", "Harbor"], ["invoke", "catalog", "Search"]], task)
    if windows.screen.reader is not None:
        raise AssertionError("OCR ran for named controls")
    hwnd = windows.check(task, "catalog")
    win32gui.SetWindowPos(hwnd, 0, 40, 40, 960, 760, win32con.SWP_NOACTIVATE | win32con.SWP_NOZORDER)
    windows.reset_catalog(task, moved=True, delayed=True, visual=True)
    moved = check_outline(windows, task)
    executor.run([["type", "catalog", "Harbor Inventory"], ["invoke", "catalog", "Search"],
                  ["invoke", "catalog", "Harbor Inventory"]], task)
    if not windows.screen.reader or not windows.screen.reader.reads:
        raise AssertionError("Missing visual recognition")
    print(f"PASS Edge {windows.scale:.0%}, outline errors {normal}/{moved} px, OCR selection", flush=True)


def check_voice(session, task, pcm):
    start = time.perf_counter()
    session.handle(task, True, pcm)
    elapsed = (time.perf_counter() - start) * 1000
    session.guard.wait(task, lambda: "Harbor Inventory" in session.overlay.panel.transcript)
    if (session.dialogue.results != ("Harbor Inventory",) or not session.audio.reply
            or session.windows.page.locator("#selection").get_attribute("data-record-id") != "CAT-104"):
        raise AssertionError("Voice selection or reply failed")
    print(f"PASS recorded Find to queued reply {elapsed:.0f} ms", flush=True)
    dialogue = session.dialogue
    guard = session.guard
    dialogue.respond(guard.begin(), Intent("transfer", "Orchard Maintenance"))
    if "notepad" in session.windows.windows:
        raise AssertionError("Draft opened before confirmation")
    task = guard.begin()
    reply = dialogue.respond(task, Intent("confirm"))
    if reply != "Notepad reads: Orchard Maintenance." or dialogue.draft != "Orchard Maintenance":
        raise AssertionError("Wrong draft readback")
    print("PASS confirmed transfer and native readback", flush=True)


def check_stop(overlay, audio, task):
    audio.enqueue(task, b"\x01\x00" * 320)
    QMetaObject.invokeMethod(overlay.stop, "click", Qt.QueuedConnection)
    try:
        audio.guard.wait(task, lambda: False, 2)
    except Stopped:
        if audio.guard.reason != "Stop button" or audio.output() != SILENCE:
            raise
    print("PASS Stop button cancelled task and playback", flush=True)


def verify(audio, overlay):
    pcm = read_prompt(ROOT / "benchmark/prompts/find-1.wav")
    with closing(Session(audio, windows_voice=True, overlay=overlay)) as session:
        with audio.guard as guard:
            task = guard.begin()
            # Device smoke check only. Push-to-talk stays released.
            with audio.stream() as stream:
                time.sleep(0.6)
                if not stream.active or audio.capture is not None or not audio.events.empty():
                    raise AssertionError("Expected idle duplex stream")
                print(f"PASS WASAPI stream, {audio.dropped} dropped blocks", flush=True)
            for scale in (1.0, 1.5):
                with closing(Windows(guard, overlay, scale)) as windows:
                    check_scale(windows, task)
            session.windows.scale = 1.25
            check_scale(session.windows, task)
            session.windows.reset_catalog(task, moved=True, visual=True)
            check_voice(session, task, pcm)
            check_stop(overlay, audio, guard.generation)


if __name__ == "__main__":
    print("Live desktop checks. Leave input idle. F12 cancels.", flush=True)
    audio = Audio()
    run_overlay(audio.guard, lambda overlay: verify(audio, overlay))
