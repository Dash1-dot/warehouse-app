"""
kiosk/kiosk_lock.py
--------------------
Kiosk lockdown behavior for the main window, split into two layers:

Layer 1 - Qt-level (cross-platform, always active):
    - Frameless, always-on-top, true fullscreen window covering the taskbar.
    - closeEvent() is intercepted for ANY close request (X button, Alt+F4,
      taskkill-via-window-message, etc). The window never actually closes
      until an admin password is verified.
    - keyPressEvent() swallows common escape-hatch shortcuts Qt can see
      (Escape, Alt+F4 combo as interpreted by Qt, F11).

Layer 2 - Windows-level (optional, Windows only):
    - A low-level keyboard hook (WH_KEYBOARD_LL via ctypes) that swallows
      the Windows key and Alt+Tab BEFORE the OS shell ever sees them. This
      is required because the Start menu / task switcher are owned by
      explorer.exe, not by your application -- Qt cannot intercept those
      keys through normal event handling. This hook needs to run on the
      same thread that pumps Windows messages, so it's driven by a QTimer
      tick from the Qt event loop rather than a separate thread.

    IMPORTANT: a low-level keyboard hook affects the whole OS session for
    as long as the app runs. Always pair this with a reliable admin-exit
    path (see ExitAuthDialog below) so the machine is never unrecoverable
    without a reboot.
"""

import sys
import ctypes
from ctypes import wintypes

from PyQt5.QtWidgets import QDialog, QLabel, QLineEdit, QPushButton, QVBoxLayout, QMessageBox
from PyQt5.QtCore import Qt, QTimer

from utils.logger import get_logger

logger = get_logger(__name__)

IS_WINDOWS = sys.platform == "win32"


# =========================================================================
# Layer 2: Windows low-level keyboard hook
# =========================================================================
class WindowsKeyBlocker:
    """
    Blocks the Windows key (Left/Right) and Alt+Tab at the OS level using
    SetWindowsHookEx(WH_KEYBOARD_LL, ...). No-ops on non-Windows platforms
    so the app remains runnable on Linux/macOS for development/testing.

    Usage: instantiate once, call .install() after the main window is
    shown, and .uninstall() right before a verified admin exit.
    """

    WH_KEYBOARD_LL = 13
    WM_KEYDOWN = 0x0100
    WM_SYSKEYDOWN = 0x0104
    VK_LWIN = 0x5B
    VK_RWIN = 0x5C
    VK_TAB = 0x09
    VK_ESCAPE = 0x1B

    def __init__(self):
        self._hook_id = None
        self._hook_proc = None  # keep a reference so it isn't garbage-collected
        self._user32 = ctypes.windll.user32 if IS_WINDOWS else None

    def install(self):
        if not IS_WINDOWS:
            logger.info("WindowsKeyBlocker skipped (not running on Windows).")
            return

        HOOKPROC = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
        )
        self._hook_proc = HOOKPROC(self._low_level_handler)

        self._hook_id = self._user32.SetWindowsHookExW(
            self.WH_KEYBOARD_LL, self._hook_proc, None, 0
        )
        if not self._hook_id:
            logger.error("Failed to install low-level keyboard hook.")
        else:
            logger.info("Low-level keyboard hook installed (Win key / Alt+Tab blocked).")

    def uninstall(self):
        if IS_WINDOWS and self._hook_id:
            self._user32.UnhookWindowsHookEx(self._hook_id)
            self._hook_id = None
            logger.info("Low-level keyboard hook removed.")

    def _low_level_handler(self, n_code, w_param, l_param):
        if n_code == 0 and w_param in (self.WM_KEYDOWN, self.WM_SYSKEYDOWN):
            # struct KBDLLHOOKSTRUCT { DWORD vkCode; ... } -- first DWORD at l_param
            vk_code = ctypes.cast(l_param, ctypes.POINTER(wintypes.DWORD))[0]
            if vk_code in (self.VK_LWIN, self.VK_RWIN, self.VK_TAB):
                return 1  # non-zero return = swallow the key, don't pass to OS
        return self._user32.CallNextHookEx(self._hook_id, n_code, w_param, l_param)


# =========================================================================
# Admin exit-authorization dialog
# =========================================================================
class ExitAuthDialog(QDialog):
    """
    Secure modal shown whenever ANY close attempt is detected. The kiosk
    window remains fullscreen and on top behind it; only a correct admin
    password unlocks the real close.
    """

    def __init__(self, user_manager, parent=None):
        super().__init__(parent)
        self.user_manager = user_manager
        self.authorized = False

        self.setWindowFlags(Qt.Dialog | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        self.setModal(True)
        self.setFixedWidth(380)
        self.setStyleSheet(self._stylesheet())
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(14)

        title = QLabel("Admin Authorization Required")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignCenter)

        msg = QLabel("This terminal is locked. Enter the admin password to exit kiosk mode.")
        msg.setWordWrap(True)
        msg.setAlignment(Qt.AlignCenter)
        msg.setObjectName("msg")

        self.pw_input = QLineEdit()
        self.pw_input.setEchoMode(QLineEdit.Password)
        self.pw_input.setPlaceholderText("Admin password")
        self.pw_input.setObjectName("input")
        self.pw_input.returnPressed.connect(self._verify)

        self.error_label = QLabel("")
        self.error_label.setObjectName("error")
        self.error_label.setAlignment(Qt.AlignCenter)

        confirm_btn = QPushButton("Authorize Exit")
        confirm_btn.setObjectName("confirmBtn")
        confirm_btn.clicked.connect(self._verify)

        cancel_btn = QPushButton("Cancel (Stay Locked)")
        cancel_btn.setObjectName("cancelBtn")
        cancel_btn.clicked.connect(self.reject)

        for w in (title, msg, self.pw_input, self.error_label, confirm_btn, cancel_btn):
            layout.addWidget(w)

        self.pw_input.setFocus()

    def _verify(self):
        password = self.pw_input.text()
        # Any username with role "admin" may authorize the exit. We check
        # against all known admin accounts so any admin on shift can unlock.
        for user in self.user_manager.list_users():
            if user["role"] == "admin":
                if self.user_manager.authenticate(user["username"], password):
                    self.authorized = True
                    self.accept()
                    return
        self.error_label.setText("Incorrect admin password.")
        self.pw_input.clear()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)

    @staticmethod
    def _stylesheet():
        return """
        QDialog { background-color: #1b232e; border: 2px solid #3b82f6; border-radius: 12px; }
        #title { color: #f5f7fa; font-size: 15px; font-weight: 600; }
        #msg { color: #8b98a9; font-size: 12px; }
        #input {
            background-color: #0f151d; color: #f5f7fa; border: 1px solid #2b3646;
            border-radius: 8px; padding: 10px; font-size: 13px;
        }
        #error { color: #f87171; font-size: 12px; min-height: 16px; }
        #confirmBtn {
            background-color: #ef4444; color: white; border-radius: 8px;
            padding: 10px; font-weight: 600;
        }
        #confirmBtn:hover { background-color: #dc2626; }
        #cancelBtn {
            background-color: transparent; color: #8b98a9; border: 1px solid #2b3646;
            border-radius: 8px; padding: 10px;
        }
        #cancelBtn:hover { border-color: #3b82f6; color: #f5f7fa; }
        """


# =========================================================================
# Mixin applied to the main kiosk window (see gui/dashboard.py)
# =========================================================================
class KioskLockMixin:
    """
    Mix into a QMainWindow subclass to get full kiosk lockdown behavior.
    The host class must set self.user_manager before calling enable_kiosk_mode().
    """

    def enable_kiosk_mode(self):
        self.setWindowFlags(
            Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        )
        self.showFullScreen()

        self._key_blocker = WindowsKeyBlocker()
        # Install after the window is fully shown so we don't lock
        # ourselves out during startup errors.
        QTimer.singleShot(500, self._key_blocker.install)

        logger.info("Kiosk mode enabled (fullscreen + close interception armed).")

    def closeEvent(self, event):
        """
        Fires on ANY close attempt: X button, Alt+F4, OS shutdown signal,
        taskbar right-click > Close (if taskbar were visible), etc.
        """
        event.ignore()  # never allow the default close to proceed directly
        self._prompt_admin_exit()

    def keyPressEvent(self, event):
        # Belt-and-suspenders: swallow common escape shortcuts Qt itself
        # can observe. Alt+F4 is normally translated straight into a
        # closeEvent by Qt/Windows, which is already handled above, but we
        # also block it here in case a widget with focus intercepts it first.
        blocked_combos = [
            (Qt.Key_F4, Qt.AltModifier),
            (Qt.Key_F11, Qt.NoModifier),
            (Qt.Key_Escape, Qt.NoModifier),
        ]
        for key, modifier in blocked_combos:
            if event.key() == key and event.modifiers() == modifier:
                event.ignore()
                return
        super().keyPressEvent(event)

    def _prompt_admin_exit(self):
        dialog = ExitAuthDialog(self.user_manager, parent=self)
        dialog.exec_()
        if dialog.authorized:
            logger.warning("Kiosk exit authorized by admin. Shutting down.")
            if hasattr(self, "_key_blocker"):
                self._key_blocker.uninstall()
            self._shutdown_workers()
            # Use the real Qt close path now that we're authorized.
            from PyQt5.QtWidgets import QApplication
            QApplication.instance().quit()

    def _shutdown_workers(self):
        """
        Override in the dashboard to stop camera/Selenium threads cleanly
        before the process exits. Left as a no-op here so the mixin has
        no hard dependency on those modules.
        """
        pass
