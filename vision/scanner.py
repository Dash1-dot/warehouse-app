"""
vision/scanner.py
------------------
Camera capture + barcode detection, run entirely on a background QThread
so the GUI never freezes waiting on frame reads or decode calls.

Emits:
    frame_ready(QImage)   -- every processed frame, for live preview
    barcode_detected(str) -- once per newly-recognized barcode, respecting
                              a cooldown so the same label isn't re-fired
                              on every frame while it sits under the camera.

Detection uses pyzbar (supports EAN/UPC/Code128/QR/etc, the formats most
common on shipping labels). Green bounding boxes are drawn directly on the
frame before it's converted to QImage, so "detected" feedback is visible
in the same frame the operator sees.
"""

import time
import cv2
import numpy as np
from pyzbar import pyzbar

from PyQt5.QtCore import QThread, pyqtSignal
from PyQt5.QtGui import QImage

from config import CAMERA_INDEX, FRAME_WIDTH, FRAME_HEIGHT, DUPLICATE_SCAN_COOLDOWN_SEC
from utils.logger import get_logger

logger = get_logger(__name__)


class CameraScanner(QThread):
    frame_ready = pyqtSignal(QImage)
    barcode_detected = pyqtSignal(str)
    camera_error = pyqtSignal(str)

    def __init__(self, camera_index: int = CAMERA_INDEX, parent=None):
        super().__init__(parent)
        self.camera_index = camera_index
        self._running = False
        self._paused = False  # set True while automation is processing a scan
        self._last_barcode = None
        self._last_scan_time = 0.0

    # ------------------------------------------------------------------ #
    # Public controls
    # ------------------------------------------------------------------ #
    def pause_scanning(self):
        """Call while the automation loop is busy with the current barcode,
        so we don't queue up duplicate detections."""
        self._paused = True

    def resume_scanning(self):
        """Call once Step C (reset) completes -- ready for the next package."""
        self._paused = False

    def stop(self):
        self._running = False
        self.wait(2000)

    # ------------------------------------------------------------------ #
    # Thread body
    # ------------------------------------------------------------------ #
    def run(self):
        cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW if _is_windows() else 0)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)

        if not cap.isOpened():
            self.camera_error.emit(f"Could not open camera index {self.camera_index}.")
            logger.error("Camera open failed (index=%s)", self.camera_index)
            return

        self._running = True
        logger.info("Camera scanner started on index %s.", self.camera_index)

        while self._running:
            ok, frame = cap.read()
            if not ok:
                self.camera_error.emit("Lost connection to camera.")
                logger.error("Camera read failed; stopping scanner thread.")
                break

            if not self._paused:
                frame = self._detect_and_annotate(frame)

            self.frame_ready.emit(self._to_qimage(frame))

        cap.release()
        logger.info("Camera scanner stopped.")

    # ------------------------------------------------------------------ #
    # Detection
    # ------------------------------------------------------------------ #
    def _detect_and_annotate(self, frame: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        barcodes = pyzbar.decode(gray)

        for barcode in barcodes:
            (x, y, w, h) = barcode.rect
            data = barcode.data.decode("utf-8", errors="ignore").strip()
            if not data:
                continue

            # Green bounding box = successful detection feedback for the operator.
            cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 200, 0), 3)
            cv2.putText(
                frame, data, (x, max(y - 10, 15)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 0), 2
            )

            self._maybe_emit_detection(data)

        return frame

    def _maybe_emit_detection(self, data: str):
        now = time.time()
        is_duplicate = (
            data == self._last_barcode
            and (now - self._last_scan_time) < DUPLICATE_SCAN_COOLDOWN_SEC
        )
        if is_duplicate:
            return

        self._last_barcode = data
        self._last_scan_time = now
        logger.info("Barcode detected: %s", data)
        self.barcode_detected.emit(data)

    # ------------------------------------------------------------------ #
    @staticmethod
    def _to_qimage(frame: np.ndarray) -> QImage:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        bytes_per_line = ch * w
        # .copy() so the QImage owns its own buffer after the numpy array
        # is garbage collected / reused by OpenCV on the next frame.
        return QImage(rgb.data, w, h, bytes_per_line, QImage.Format_RGB888).copy()


def _is_windows() -> bool:
    import sys
    return sys.platform == "win32"
