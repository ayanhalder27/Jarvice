"""Offline integration checks for the catalog. No desktop focus or input hooks."""

import unittest
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright

from .actions import Executor, RECORDS
from .context import Screen
from .guard import Guard, Stopped
from .windows import PAGES, Windows


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch(channel="msedge", headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(offline=True, viewport={"width": 1000, "height": 600})
        self.addCleanup(self.page.close)
        windows = Mock(spec=Windows)
        windows.page = self.page
        windows.pages = {"catalog": self.page}
        windows.check.return_value = 1
        windows.guard = Guard()
        windows.guard.thread = Mock()
        windows.guard.thread.is_alive.return_value = True
        self.enterContext(patch("executor.context.win32gui.GetWindowRect", return_value=(0, 0, 1000, 600)))
        self.enterContext(patch("executor.context.dpi", return_value=96))
        self.screen = windows.screen = Screen(windows)
        self.addCleanup(self.screen.close)
        self.executor = Executor(windows)

    def search(self, query):
        self.executor.catalog(0, "type", query)
        self.executor.catalog(0, "invoke", "Search")

    def test_moved_delayed(self):
        self.page.goto(PAGES["catalog"] + "&layout=moved&delay=yes")
        self.page.locator("#query").wait_for()
        self.search("Harbor")
        self.assertEqual(self.executor.results(0), ("Harbor Inventory", "Harbor Schedule"))
        self.executor.catalog(0, "invoke", "Harbor Schedule")
        self.assertIsNone(self.screen.reader)

    def test_cache(self):
        self.page.goto(PAGES["catalog"])
        def lookup():
            return self.screen.browser(0, "catalog", "button", "Search")
        first = lookup()
        self.assertIs(first, lookup())
        self.page.evaluate("document.body.dataset.changed = 'true'")
        self.assertIsNot(first, lookup())
        self.page.reload()
        self.assertIsNotNone(lookup())
        self.assertEqual(self.screen.hits, 1)

    def test_visual(self):
        self.page.goto(PAGES["catalog"] + "&labels=visual")
        for title in RECORDS:
            with self.subTest(title=title):
                self.search(title)
                reads = self.screen.reader.reads
                self.assertEqual(self.executor.results(0), (title,))
                self.assertEqual(self.screen.reader.reads, reads)
                self.executor.catalog(0, "invoke", title)
        self.page.locator("canvas").evaluate("el => el.width = el.width")
        with self.assertRaises(Stopped):
            self.executor.results(0)

    def test_change_during_recognition(self):
        self.page.goto(PAGES["catalog"] + "&labels=visual")
        self.search("Harbor Schedule")
        reader = self.screen.reader
        read = reader.read

        def change_label(image):
            label = read(image)
            # Canvas pixels can change without a DOM mutation.
            self.page.locator("canvas").evaluate("el => el.getContext('2d').clearRect(0,0,324,44)")
            return label

        with patch.object(reader, "read", change_label):
            with self.assertRaisesRegex(Stopped, "Visual label changed"):
                self.executor.catalog(0, "invoke", "Harbor Schedule")
        self.assertIsNone(self.page.locator("#selection").get_attribute("data-record-id"))


if __name__ == "__main__":
    unittest.main()
