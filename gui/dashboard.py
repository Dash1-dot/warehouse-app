"""
gui/dashboard.py
-----------------
The main kiosk window. Combines:
  - Live camera preview with green bounding-box feedback (vision/scanner.py)
  - The Selenium automation loop (automation/web_automation.py)
  - Kiosk lockdown (kiosk/kiosk_lock.py)
  - A scrolling activity log so operators can see what just happened

State machine for each scan cycle:
    IDLE -> (barcode detected) -> PROCESSING -> (Step A + B done) -> IDLE
The camera is paused during PROCESSING so the same physical label can't
trigger a second automation run while the first is still in flight --
this implements "Step C: reset" as described in the spec.
"""

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QLabel, QVBoxLayout, QHBoxLayout, QPushButton,
    QTextEdit, QFrame, QMessageBox
)
from PyQt5.QtCore import Qt, QDateTime
from PyQt5.QtGui import QPixmap, QFont

from kiosk.kiosk_lock import KioskLockMixin
from vision.scanner import CameraScanner
from automation.web_automation import WebAutomationWorker
from gui.admin_dialog import AdminDialog
from config import ROLE_ADMIN
from utils.logger import get_logger

logger = get_logger(__name__)


class Dashboard(KioskLockMixin, QMainWindow):
    def __init__(self, user_manager, username: str, role: str):
        super().__init__()
        self.user_manager = user_manager
        self.username = username
        self.role = role

        self.setWindowTitle("Warehouse Scanning Terminal")
        self.setStyleSheet(self._stylesheet())

        self._build_ui()
        self._start_workers()

        # Apply kiosk lockdown last, once everything else is wired up.
        self.enable_kiosk_mode()

    # ------------------------------------------------------------------ #
    # UI construction
    # ------------------------------------------------------------------ #
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(16)

        root.addLayout(self._build_header())

        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self._build_camera_panel(), stretch=3)
        body.addWidget(self._build_status_panel(), stretch=2)
        root.addLayout(body, stretch=1)

    def _build_header(self):
        header = QHBoxLayout()

        title = QLabel("📦 Return Processing Terminal")
        title.setObjectName("headerTitle")
        title.setFont(QFont("Segoe UI", 16, QFont.Bold))

        user_label = QLabel(f"Signed in as {self.username} ({self.role})")
        user_label.setObjectName("userLabel")

        header.addWidget(title)
        header.addStretch()
        header.addWidget(user_label)

        if self.role == ROLE_ADMIN:
            admin_btn = QPushButton("Admin Panel")
            admin_btn.setObjectName("secondaryBtn")
            admin_btn.clicked.connect(self._open_admin_panel)
            header.addWidget(admin_btn)

        exit_btn = QPushButton("Exit Kiosk")
        exit_btn.setObjectName("dangerBtn")
        exit_btn.clicked.connect(self._prompt_admin_exit)
        header.addWidget(exit_btn)

        return header

    def _build_camera_panel(self):
        frame = QFrame()
        frame.setObjectName("panel")
        layout = QVBoxLayout(frame)

        label = QLabel("Live Camera Feed")
        label.setObjectName("panelTitle")

        self.camera_view = QLabel()
        self.camera_view.setObjectName("cameraView")
        self.camera_view.setAlignment(Qt.AlignCenter)
        self.camera_view.setMinimumSize(800, 500)
        self.camera_view.setText("Starting camera...")

        self.scan_state_label = QLabel("● READY FOR NEXT PACKAGE")
        self.scan_state_label.setObjectName("scanStateReady")
        self.scan_state_label.setAlignment(Qt.AlignCenter)

        layout.addWidget(label)
        layout.addWidget(self.camera_view, stretch=1)
        layout.addWidget(self.scan_state_label)
        return frame

    def _build_status_panel(self):
        frame = QFrame()
        frame.setObjectName("panel")
        layout = QVBoxLayout(frame)

        label = QLabel("Activity Log")
        label.setObjectName("panelTitle")

        self.last_barcode_label = QLabel("Last scanned: —")
        self.last_barcode_label.setObjectName("lastBarcode")

        self.log_view = QTextEdit()
        self.log_view.setObjectName("logView")
        self.log_view.setReadOnly(True)

        layout.addWidget(label)
        layout.addWidget(self.last_barcode_label)
        layout.addWidget(self.log_view, stretch=1)
        return frame

    # ------------------------------------------------------------------ #
    # Workers: camera + automation
    # ------------------------------------------------------------------ #
    def _start_workers(self):
        self.scanner = CameraScanner()
        self.scanner.frame_ready.connect(self._on_frame)
        self.scanner.barcode_detected.connect(self._on_barcode_detected)
        self.scanner.camera_error.connect(self._on_camera_error)
        self.scanner.start()

        self.automation = WebAutomationWorker()
        self.automation.status_message.connect(self._log)
        self.automation.barcode_processed.connect(self._on_barcode_processed)
        self.automation.fatal_error.connect(self._on_automation_fatal_error)
        self.automation.driver_ready.connect(lambda: self._log("Automation browser ready."))
        self.automation.start()

        self._log("Camera and automation workers started.")

    def _shutdown_workers(self):
        """Called by KioskLockMixin right before the app actually exits."""
        logger.info("Shutting down camera and automation workers...")
        if hasattr(self, "scanner"):
            self.scanner.stop()
        if hasattr(self, "automation"):
            self.automation.stop()

    # ------------------------------------------------------------------ #
    # Camera signal handlers
    # ------------------------------------------------------------------ #
    def _on_frame(self, qimage):
        pixmap = QPixmap.fromImage(qimage).scaled(
            self.camera_view.width(), self.camera_view.height(),
            Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.camera_view.setPixmap(pixmap)

    def _on_camera_error(self, message: str):
        self._log(f"⚠ Camera error: {message}")

    def _on_barcode_detected(self, barcode: str):
        self._log(f"📷 Barcode scanned: {barcode}")
        self.last_barcode_label.setText(f"Last scanned: {barcode}")

        # Enter PROCESSING state: pause scanning until this barcode is
        # fully pushed through Step A and Step B.
        self.scanner.pause_scanning()
        self._set_scan_state(processing=True)
        self.automation.submit_barcode(barcode)

    # ------------------------------------------------------------------ #
    # Automation signal handlers
    # ------------------------------------------------------------------ #
    def _on_barcode_processed(self, barcode: str, success: bool):
        icon = "✔" if success else "✘"
        self._log(f"{icon} Automation loop finished for {barcode} (success={success})")

        # Step C: reset scanner memory / resume looking for the next package.
        self.scanner.resume_scanning()
        self._set_scan_state(processing=False)

    def _on_automation_fatal_error(self, message: str):
        self._log(f"🛑 FATAL automation error: {message}")
        QMessageBox.critical(self, "Automation Error", message)

    def _set_scan_state(self, processing: bool):
        if processing:
            self.scan_state_label.setText("● PROCESSING — please wait")
            self.scan_state_label.setObjectName("scanStateBusy")
        else:
            self.scan_state_label.setText("● READY FOR NEXT PACKAGE")
            self.scan_state_label.setObjectName("scanStateReady")
        # Re-apply stylesheet so the objectName change takes visual effect.
        self.scan_state_label.setStyleSheet(self.scan_state_label.styleSheet())
        self.style().unpolish(self.scan_state_label)
        self.style().polish(self.scan_state_label)

    # ------------------------------------------------------------------ #
    def _open_admin_panel(self):
        dialog = AdminDialog(self.user_manager, parent=self)
        dialog.exec_()

    def _log(self, message: str):
        timestamp = QDateTime.currentDateTime().toString("HH:mm:ss")
        self.log_view.append(f"[{timestamp}] {message}")
        logger.info(message)

    # ------------------------------------------------------------------ #
    @staticmethod
    def _stylesheet():
        return """
        QMainWindow { background-color: #10151c; }
        #headerTitle { color: #f5f7fa; }
        #userLabel { color: #8b98a9; margin-right: 12px; }
        #panel {
            background-color: #1b232e; border-radius: 12px;
            border: 1px solid #2b3646; padding: 12px;
        }
        #panelTitle { color: #f5f7fa; font-size: 13px; font-weight: 600; margin-bottom: 6px; }
        #cameraView {
            background-color: #05080c; border-radius: 8px; color: #5b6879;
        }
        #lastBarcode { color: #3b82f6; font-weight: 600; margin-bottom: 8px; }
        #logView {
            background-color: #0f151d; color: #c8d1dc; border: 1px solid #2b3646;
            border-radius: 8px; font-family: Consolas, monospace; font-size: 12px;
        }
        #scanStateReady {
            color: #22c55e; font-weight: 700; padding: 8px; margin-top: 8px;
        }
        #scanStateBusy {
            color: #f59e0b; font-weight: 700; padding: 8px; margin-top: 8px;
        }
        #secondaryBtn {
            background-color: #2b3646; color: #f5f7fa; border-radius: 6px;
            padding: 8px 14px; margin-left: 8px;
        }
        #secondaryBtn:hover { background-color: #364256; }
        #dangerBtn {
            background-color: #7f1d1d; color: #fecaca; border-radius: 6px;
            padding: 8px 14px; margin-left: 8px;
        }
        #dangerBtn:hover { background-color: #991b1b; }
        """
