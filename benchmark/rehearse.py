"""Rehearse all six cases with a headless browser and a simulated editor.

Never creates native windows or hooks, records camera results or accesses an
audio device. The Windows synthesizer writes to a memory stream.
"""

import threading
from contextlib import closing
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright

from executor.guard import Stopped
from executor.windows import Windows
from voice.audio import Audio
from voice.commands import Dialogue, Intent
from voice.session import Session
from voice.speech import read_prompt
from voice.trials import prepare_trial, scheduled
from .load import CatalogOnly
from .protocol import ROOT, read_json, target_id


class Fixtures(CatalogOnly):
    react = Windows.react

    def reset(self):
        self.urls = {}
        self.windows.clear()
        self.pages.clear()
        self.current = None
        self.editor = Mock(handle=2)
        self.editor.element_info.element.CurrentIsPassword = False
        self.editor.has_keyboard_focus.side_effect = lambda: self.current == "notepad"
        value = self.editor.iface_value
        value.CurrentIsReadOnly = False
        value.CurrentValue = ""
        value.SetValue.side_effect = lambda text: setattr(value, "CurrentValue", text)

    def locate(self, app):
        return None

    def open(self, task, app):
        self.guard.check(task)
        if app in self.urls:
            self.pages[app] = self.page
            self.page.goto(self.urls[app])
        elif app != "notepad":
            raise AssertionError(f"Unexpected app {app}")
        self.windows[app] = (1, 1)
        self.focus(task, app)

    def focus(self, task, app):
        self.current = app
        self.check(task, app)

    def check(self, task, app):
        self.guard.check(task)
        if (app != self.current or app not in self.windows or
                (app != "notepad" and self.page.url != self.urls[app])):
            raise Stopped("Wrong simulated target")
        return 1

    def native(self, task, app, role, labels):
        self.check(task, app)
        return self.editor

    def highlight_native(self, task, app, control, label):
        self.check(task, app)


def rehearse(session, name, fixture):
    trial = scheduled(f"{name}-cold-01-jarvis")
    windows = session.windows
    windows.reset()
    session.dialogue = Dialogue(windows)
    prepare_trial(session, trial)
    guard = session.guard
    page = windows.page
    corrections = []
    if name == "redirect":
        # Interrupt the in-flight executor only after the fixture starts searching.
        page.expose_function("correctSearch", lambda: corrections.append(guard.new_utterance()))
        page.evaluate("""() => {
            const status = document.querySelector('#search-status');
            const observer = new MutationObserver(() => {
                if (status.innerText.startsWith('Searching')) {
                    observer.disconnect();
                    window.correctSearch();
                }
            });
            observer.observe(status, {childList: true});
        }""")
    for i in range(1, len(fixture["prompts"]) + 1):
        pcm = read_prompt(ROOT / f"prompts/{name}-{i}.wav")
        task = corrections[0] if i == 2 else guard.new_utterance()
        try:
            session.handle(task, True, pcm)
        except Stopped:
            if name == "redirect" and i == 1 and len(corrections) == 1:
                continue
            raise
        if name == "redirect" and i == 1:
            raise AssertionError("Initial search was not interrupted")
        if not session.audio.reply or session.audio.reply[0] != task or not any(session.audio.reply[1]):
            raise AssertionError("No synthesized reply")
    if name in ("dictate", "transfer"):
        if not session.dialogue.pending or windows.editor.iface_value.CurrentValue:
            raise AssertionError("Unconfirmed write")
        task = guard.new_utterance()
        reply = session.dialogue.respond(task, Intent("confirm"))
        session.speak(task, reply)
        result = windows.editor.iface_value.CurrentValue
    elif name == "react":
        result = page.locator("#reaction-status").inner_text()
        if result != "Clicked " + target_id(trial["seed"]):
            raise AssertionError(result)
        return
    elif name == "launch":
        if not windows.editor.has_keyboard_focus():
            raise AssertionError("Editor did not receive focus")
        return
    else:
        result = page.locator("#selection").get_attribute("data-record-id")
    if result != fixture["expected"]:
        raise AssertionError(f"{name} produced {result!r}")
    if name in ("find", "transfer", "redirect"):
        selections = page.evaluate("events.filter(e => e.event === 'record_selected').map(e => e.record_id)")
        if selections != [("CAT-208" if name == "transfer" else result)]:
            raise AssertionError(f"Unexpected selections: {selections}")


def main():
    audio = Audio()
    audio.guard.thread = threading.current_thread()
    with sync_playwright() as driver, closing(driver.chromium.launch(
            channel="msedge", headless=True, args=["--disable-background-networking"])) as browser:
        page = browser.new_page(offline=True)
        windows = Fixtures(audio.guard, page)
        with (patch("voice.session.Windows", return_value=windows),
              patch("voice.commands.win32gui.IsWindow", lambda _: True),
              patch("executor.guard.win32gui.GetForegroundWindow", lambda: 1),
              patch("executor.actions.win32gui.IsChild", lambda parent, child: (parent, child) == (1, 2)),
              patch("executor.context.win32gui.GetWindowRect", lambda _: (0, 0, 1280, 720)),
              patch("executor.context.dpi", lambda _: 96),
              closing(Session(audio, windows_voice=True)) as session,
              patch.object(session.router.worker, "request", side_effect=AssertionError("Unexpected inference"))):
            for name, fixture in read_json(ROOT / "fixtures.json")["fixtures"].items():
                rehearse(session, name, fixture)
                print("PASS rehearsal", name, flush=True)


if __name__ == "__main__":
    main()
