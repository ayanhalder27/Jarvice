"""Non-activating Qt windows for a click-through preview and a separate Stop button."""

import ctypes
import signal
import threading
import time
from ctypes import wintypes

import pythoncom
import win32gui
from PySide6.QtCore import Qt, QTimer, QRect
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

FLAGS = (Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint |
         Qt.WindowDoesNotAcceptFocus)
EXCLUDE_FROM_CAPTURE = 0x11
user = ctypes.WinDLL("user32", use_last_error=True)
user.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user.GetWindowDisplayAffinity.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]


def protect(widget):
    widget.setAttribute(Qt.WA_ShowWithoutActivating)
    hwnd = int(widget.winId())
    affinity = wintypes.DWORD()
    if (not user.SetWindowDisplayAffinity(hwnd, EXCLUDE_FROM_CAPTURE)
            or not user.GetWindowDisplayAffinity(hwnd, ctypes.byref(affinity))
            or affinity.value != EXCLUDE_FROM_CAPTURE):
        raise RuntimeError("Windows capture exclusion unavailable")
    return hwnd


class Preview(QWidget):
    def __init__(self):
        super().__init__(None, FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hwnd = protect(self)
        self.pending = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#043d47"), 5))
        painter.drawRoundedRect(self.rect().adjusted(3, 3, -3, -3), 8, 8)
        painter.setPen(QPen(QColor("#42f5ca"), 3))
        painter.drawRoundedRect(self.rect().adjusted(3, 3, -3, -3), 8, 8)
        if self.pending:
            timings, task, started = self.pending
            self.pending = None
            timings.since(task, "outline_paint", started)


class Panel(QWidget):
    def __init__(self):
        super().__init__(None, FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.status = self.transcript = ""
        protect(self)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#10212e"))
        painter.drawRoundedRect(self.rect(), 15, 15)
        painter.setBrush(QColor("#42f5ca"))
        painter.drawEllipse(17, 16, 9, 9)
        for text, size, color, left, top in [
            (self.status, 10, "#7ef4dd", 34, 8),
            (self.transcript, 11, "#f2f7fa", 16, 32),
        ]:
            painter.setPen(QColor(color))
            painter.setFont(QFont("Segoe UI", size, QFont.DemiBold if top == 8 else QFont.Normal))
            width = self.width() - left - 16
            visible = painter.fontMetrics().elidedText(text, Qt.ElideRight, width)
            painter.drawText(QRect(left, top, width, 24), Qt.AlignVCenter, visible)


class Overlay:
    def __init__(self, guard):
        self.guard = guard
        self.exiting = threading.Event()
        self.transcript = "Hold F8 to speak"
        self.status = "Ready"
        self.target = None
        self.timings = None
        self.shown = None
        self.panel = Panel()
        self.preview = Preview()
        self.stop = QPushButton("■   Stop    F12")
        self.stop.setWindowFlags(FLAGS)
        self.stop.setFocusPolicy(Qt.NoFocus)
        self.stop.setCursor(Qt.PointingHandCursor)
        self.stop.setStyleSheet("""
            QPushButton { background: #ac2637; color: white; border-radius: 15px;
                          font: 600 14px 'Segoe UI'; }
            QPushButton:hover { background: #c73243; }
        """)
        self.stop.pressed.connect(lambda: guard.stop("Stop button"))
        protect(self.stop)
        self.timer = QTimer()
        self.timer.timeout.connect(self.refresh)
        self.timer.start(30)
        self.refresh()
        self.panel.show()
        self.stop.show()

    def highlight(self, task, hwnd, rectangle, label):
        self.target = task, hwnd, rectangle, label, time.perf_counter(), self.guard.view_epoch

    def refresh(self):
        target = self.target
        status = self.guard.reason or self.status
        area = QApplication.primaryScreen().availableGeometry()
        top = area.bottom() - 87
        width = min(560, area.width() - 160)
        x = area.center().x() - (width + 124) // 2
        default_panel = QRect(x, top, width + 124, 66)
        if target:
            task, hwnd, rect, label, started, epoch = target
            if (task == self.guard.generation and not self.guard.reason and epoch == self.guard.view_epoch
                    and time.perf_counter() - started < 0.75 and win32gui.GetForegroundWindow() == hwnd):
                status = "Target  ·  " + label
                left, y, right, bottom = rect
                for screen in QApplication.screens():
                    origin = screen.geometry().topLeft()
                    ratio = screen.devicePixelRatio()
                    x0 = origin.x() + round((left - origin.x()) / ratio)
                    y0 = origin.y() + round((y - origin.y()) / ratio)
                    if screen.geometry().contains(x0, y0):
                        self.preview.setGeometry(x0 - 5, y0 - 5, round((right - left) / ratio) + 10,
                                                 round((bottom - y) / ratio) + 10)
                        if self.shown is not target:
                            self.shown = target
                            timings = self.timings
                            if timings and timings.enabled:
                                self.preview.pending = timings, task, started
                            self.preview.update()
                        self.preview.show()
                        if self.preview.geometry().intersects(default_panel):
                            top = area.top() + 16
                        break
                else:
                    self.preview.hide()
            else:
                self.preview.hide()
        self.panel.setGeometry(x, top, width, 66)
        self.stop.setGeometry(x + width + 8, top, 116, 66)
        if (self.panel.status, self.panel.transcript) != (status, self.transcript):
            self.panel.status, self.panel.transcript = status, self.transcript
            self.panel.update()

    def quit(self):
        self.exiting.set()
        self.guard.stop("Session ended")


def run_overlay(guard, work):
    """Keep Qt on the main thread while the desktop worker owns UIA and Playwright."""
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    overlay = Overlay(guard)
    failures = []

    def run():
        pythoncom.CoInitialize()
        try:
            work(overlay)
        except BaseException as error:
            failures.append(error)
        finally:
            pythoncom.CoUninitialize()

    worker = threading.Thread(target=run)
    previous = signal.signal(signal.SIGINT, lambda *_: overlay.quit())
    try:
        worker.start()
        overlay.timer.timeout.connect(lambda: app.quit() if not worker.is_alive() else None)
        app.exec()
    finally:
        signal.signal(signal.SIGINT, previous)
        overlay.quit()
        worker.join()
        overlay.timer.stop()
        for widget in (overlay.preview, overlay.panel, overlay.stop):
            widget.close()
    if failures:
        raise failures[0]
