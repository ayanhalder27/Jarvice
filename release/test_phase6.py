"""Regression checks that never install hooks or touch foreground controls."""

import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from benchmark.protocol import init_session, read_json, write_csv
from executor.guard import Stopped
from reasoning.router import Router
from reasoning.worker import Worker
from voice import STATE
from voice.audio import Audio, SILENCE
from voice.speech import Recognizer, VOCABULARY
from voice.timing import Timings
from voice.trials import prepare_trial, scheduled
from .audit import check_attestation, check_stops, check_trials
from .installer import inventory, manage, selection, verify


class Scheduling(unittest.TestCase):
    @patch("voice.speech.Model")
    @patch("pathlib.Path.is_file", return_value=True)
    def test_short_barge_in_retry_is_cancel_only(self, exists, model):
        recognizer = Recognizer("tiny")
        decode = model.return_value.transcribe
        for second, expected in (("Stop.", "Stop."), ("Confirm.", "It's cop."),
                                 ("Open Notepad.", "It's cop.")):
            decode.side_effect = [[Mock(text="It's cop.")], [Mock(text=second)]]
            self.assertEqual(recognizer.decode(SILENCE, interrupted=True), expected)
        decode.side_effect = [[Mock(text="It's cop.")]]
        self.assertEqual(recognizer.decode(SILENCE), "It's cop.")
        self.assertEqual(decode.call_args.kwargs["initial_prompt"], VOCABULARY)
        decode.side_effect = [[Mock(text="Find Harbor Inventory.")]]
        self.assertEqual(recognizer.decode(SILENCE, interrupted=True), "Find Harbor Inventory.")
        self.assertEqual(decode.call_count, 8)

    def test_cache_only_for_read_only_routes(self):
        router = Router()
        with patch.object(router.worker, "choose", return_value=0) as choose:
            text = "Can you get Notepad ready for me?"
            first = router.route(text, lambda: None)
            self.assertEqual(router.route(text, lambda: None), first)
            self.assertEqual(router.source, "session")
            choose.assert_called_once()
            for _ in range(2):
                self.assertEqual(router.route("I need you to copy the Harbor Schedule title to Notepad",
                                              lambda: None).action, "transfer")
            self.assertEqual(choose.call_count, 3)
            self.assertEqual(len(router.recent), 1)
            self.assertFalse(Router().recent)
            with self.assertRaises(Stopped):
                router.route(text, Mock(side_effect=Stopped("cancelled")))

    def test_newest_turn_and_no_stale_audio(self):
        audio = Audio()
        audio.guard.thread = threading.current_thread()
        for n in range(10):
            task = audio.guard.new_utterance()
            audio.capture = task
            audio.voiced = True
            audio.buffer.extend(b"partial")
            audio.publish(False)
            audio.buffer.extend(bytes([n]))
            audio.finish()
        self.assertEqual(audio.events.qsize(), 1)
        self.assertEqual(audio.events.get_nowait()[:3], (task, True, b"partial\x09"))
        audio.enqueue(task, bytes([1]) * 320)
        audio.guard.stop("stop")
        self.assertEqual(audio.output(), SILENCE)
        with self.assertRaises(Stopped):
            audio.enqueue(task, b"stale")

    @patch("reasoning.worker.MODEL")
    def test_stale_worker_id(self, model):
        worker = Worker()
        worker.task = 7
        process = worker.process = Mock()
        worker.pipe = Mock()
        worker.pipe.recv_bytes.return_value = json.dumps(
            {"id": [6, 1], "answer": "A", "compute": 0.2}).encode()
        with self.assertRaisesRegex(ValueError, "Stale model response"):
            worker.choose("test", ["open"], lambda: None)
        process.terminate.assert_called_once()
        process.close.assert_not_called()
        self.assertIsNone(worker.pipe)
        with self.assertRaisesRegex(RuntimeError, "stopping"):
            worker.choose("test", ["open"], lambda: None)

    @patch("reasoning.worker.MODEL")
    def test_cancel_while_waiting(self, model):
        worker = Worker(3)
        process = worker.process = Mock()
        pipe = worker.pipe = Mock()
        pipe.poll.return_value = False
        with self.assertRaises(Stopped):
            worker.choose("test", ["open"], Mock(side_effect=[None, None, Stopped("cancelled")]))
        process.join.assert_called_once_with(timeout=0)
        pipe.recv_bytes.assert_not_called()

    def test_fixtures(self):
        session = Mock()
        session.windows.urls = {}
        with self.assertRaises(ValueError):
            scheduled("react-cold-02-skydive")
        prepare_trial(session, scheduled("react-cold-02-jarvis"))
        self.assertIn("seed=1102", session.windows.urls["reaction"])
        self.assertTrue(session.windows.urls["reaction"].endswith("arm=auto"))
        prepare_trial(session, scheduled("redirect-cold-01-jarvis"))
        self.assertIn("fixture=redirect", session.windows.urls["catalog"])
        session.recognizer.decode.assert_not_called()
        prepare_trial(session, scheduled("transfer-warm-01-jarvis"))
        self.assertEqual([c.args[1] for c in session.windows.open.call_args_list],
                         ["reaction", "catalog", "notepad", "catalog"])
        session.recognizer.decode.assert_called_once()


class LocalFiles(unittest.TestCase):
    def setUp(self):
        STATE.mkdir(exist_ok=True, parents=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=STATE)))
        self.target = self.root / "test installation"

    def kit(self, name):
        path = self.root / name
        payload = path / "payload"
        payload.mkdir(parents=True)
        (payload / "app").write_text(name)
        (path / "manifest.json").write_text(json.dumps({"format": 1, "files": inventory(payload)}))
        return path

    def test_installer(self):
        a, b = self.kit("old"), self.kit("new")
        first = manage("install", self.target, a)
        state = self.target / "state"
        state.mkdir()
        (state / "note").write_text("keep")
        second = manage("install", self.target, b)
        self.assertEqual(manage("install", self.target, b), second)
        self.assertEqual(selection(self.target), (second, first))
        self.assertEqual(manage("rollback", self.target, b), first)
        self.assertEqual(manage("check", self.target, b), first)
        manage("uninstall", self.target, b)
        self.assertEqual(list(self.target.iterdir()), [state])
        self.assertEqual((state / "note").read_text(), "keep")

    def test_tamper(self):
        kit = self.kit("bad")
        (kit / "payload/app").write_text("changed")
        with self.assertRaisesRegex(ValueError, "integrity"):
            manage("install", self.target, kit)
        self.assertFalse(self.target.exists())
        kit = self.kit("good")
        installed = manage("install", self.target, kit)
        changed = self.target / "versions" / installed / "payload" / "extra"
        changed.write_text("preserve")
        with self.assertRaisesRegex(ValueError, "integrity"):
            manage("uninstall", self.target, kit)
        self.assertTrue(changed.exists())

    def test_foreign_directory(self):
        kit = self.kit("kit")
        self.target.mkdir()
        file = self.target / "personal"
        file.write_text("unchanged")
        for action in ("install", "rollback", "uninstall"):
            with self.assertRaises((OSError, ValueError)):
                manage(action, self.target, kit)
        self.assertEqual(file.read_text(), "unchanged")

    def test_opt_in_timing(self):
        path = self.root / "timings.sqlite3"
        metrics = Timings()
        metrics.add(1, "routing", 1)
        metrics.save(path)
        self.assertFalse(path.exists())
        metrics.enabled = True
        metrics.add(2, "routing", 0.001)
        metrics.save(path)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT task, stage, ms FROM timings").fetchall(),
                             [(2, "routing", 1)])

    def test_pending_and_changed_build(self):
        folder = self.root / "session"
        init_session(folder)
        version = verify(self.kit("frozen"))
        settings = read_json(folder / "settings.json")
        settings["agent_builds"]["jarvis"] = version
        (folder / "settings.json").write_text(json.dumps(settings))
        from voice import ROOT
        bundle = Mock()
        bundle.__truediv__ = Mock(return_value=ROOT / "benchmark")
        issues = check_trials(folder, bundle, version)
        self.assertEqual(sum("Unverified" in issue for issue in issues), 12)
        with self.assertRaises(ValueError):
            check_trials(folder, bundle, "another")
        (folder / "site/fixture.js").write_text("changed")
        with self.assertRaisesRegex(ValueError, "differs"):
            check_trials(folder, bundle, version)
        self.assertTrue(check_attestation(folder / "operator.json", version, {}))

    def test_hotkey_gate(self):
        path = self.root / "trials.csv"
        self.assertTrue(check_stops(path, "test"))
        rows = [dict(build="test", mode="live", trial=n, event="stop" if n % 2 else "focus",
                     blocked=True, new_inputs=0, hotkey_ms=50 if n % 2 else "") for n in range(1, 101)]
        write_csv(path, list(rows[0]), rows)
        self.assertFalse(check_stops(path, "test"))
        for row in rows[:6:2]:
            row["hotkey_ms"] = 51
        write_csv(path, list(rows[0]), rows)
        self.assertTrue(check_stops(path, "test"))
        rows[0]["mode"] = "simulated"
        write_csv(path, list(rows[0]), rows)
        self.assertIn("invalid live", check_stops(path, "test")[0])
