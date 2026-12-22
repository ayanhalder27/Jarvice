"""Read a missing label from a stable crop of the approved catalog only."""

from pathlib import Path

import cv2
import numpy as np
import tesserocr

from .guard import Stopped

DATA = Path(__file__).resolve().parents[1] / ".benchmark-work/voice"


class LabelReader:
    def __init__(self):
        self.engine = tesserocr.PyTessBaseAPI(path=str(DATA), lang="eng", psm=tesserocr.PSM.SINGLE_LINE)
        self.previous = None
        self.label = None
        self.reads = 0

    def read(self, png):
        frame = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
        if frame is None or frame.size > 500000:
            raise Stopped("Invalid label image")
        # Keep a single most recent crop. A change anywhere can affect the whole word.
        if self.previous is not None and self.previous.shape == frame.shape:
            delta = cv2.absdiff(frame, self.previous)
            if not cv2.countNonZero(delta):
                return self.label
        self.previous = self.label = None
        _, ink = cv2.threshold(frame, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
        x, y, width, height = cv2.boundingRect(ink)
        if width < 10 or height < 8:
            raise Stopped("Missing visual label")
        line = frame[y:y + height, x:x + width]
        line = cv2.resize(line, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        line = cv2.copyMakeBorder(line, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255)
        self.engine.SetImageBytes(line.tobytes(), line.shape[1], line.shape[0], 1, line.strides[0])
        self.reads += 1
        text = self.engine.GetUTF8Text().strip()
        confidence = self.engine.MeanTextConf()
        self.engine.Clear()
        if confidence < 85 or not text or not text.isprintable():
            raise Stopped("Uncertain visual label")
        self.previous, self.label = frame, text
        return text

    def close(self):
        self.previous = self.label = None
        self.engine.End()
