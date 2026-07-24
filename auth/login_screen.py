"""
auth/login_screen.py
---------------------
Clean, full-screen login dialog shown before the kiosk dashboard loads.
Deliberately has NO "Forgot password" link/button -- resets are backend
or Admin-Panel only, per the security spec.
"""

from PyQt5.QtWidgets import (
    QDialog, QLabel, QLineEdit, QPushButton, QVBoxLayout, QHBoxLayout,
    QMessageBox, QFrame
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

from auth.user_manager import UserManager


class LoginScreen(QDialog):
    """
    Modal login screen. On success, self.authenticated_user and
    self.authenticated_role are populated and the dialog is accepted.
    """

    def __init__(self, user_manager: UserManager, parent=None):
        super().__init__(parent)
        self.user_manager = user_manager
        self.authenticated_user = None
        self.authenticated_role = None

        # Full-screen, borderless -- this IS the kiosk's entry point, so it
        # should never reveal the desktop behind it.
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.showFullScreen()
        self.setStyleSheet(self._stylesheet())

        self._build_ui()

    # ------------------------------------------------------------------ #
    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignCenter)

        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(420)
        card_layout = QVBoxLayout(card)
        card_layout.setSpacing(18)
        card_layout.setContentsMargins(40, 40, 40, 40)

        title = QLabel("Warehouse Scanning Terminal")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignCenter)
        title.setFont(QFont("Segoe UI", 18, QFont.Bold))

        subtitle = QLabel("Sign in to start your shift")
        subtitle.setObjectName("subtitle")
        subtitle.setAlignment(Qt.AlignCenter)

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Username")
        self.username_input.setObjectName("input")
        self.username_input.returnPressed.connect(self._focus_password)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Password")
        self.password_input.setEchoMode(QLineEdit.Password)
        self.password_input.setObjectName("input")
        self.password_input.returnPressed.connect(self._attempt_login)

        self.error_label = QLabel("")
        self.error_label.setObjectName("error")
        self.error_label.setAlignment(Qt.AlignCenter)
        self.error_label.setWordWrap(True)

        login_btn = QPushButton("Log In")
        login_btn.setObjectName("loginBtn")
        login_btn.setCursor(Qt.PointingHandCursor)
        login_btn.clicked.connect(self._attempt_login)

        # NOTE: intentionally no "Forgot password?" widget here.
        footer = QLabel("Password resets are handled by your site administrator.")
        footer.setObjectName("footer")
        footer.setAlignment(Qt.AlignCenter)
        footer.setWordWrap(True)

        for w in (title, subtitle, self.username_input, self.password_input,
                  self.error_label, login_btn, footer):
            card_layout.addWidget(w)

        outer.addWidget(card, alignment=Qt.AlignCenter)
        self.username_input.setFocus()

    def _focus_password(self):
        self.password_input.setFocus()

    def _attempt_login(self):
        username = self.username_input.text().strip()
        password = self.password_input.text()

        if not username or not password:
            self.error_label.setText("Please enter both username and password.")
            return

        role = self.user_manager.authenticate(username, password)
        if role is None:
            self.error_label.setText("Invalid username or password.")
            self.password_input.clear()
            self.password_input.setFocus()
            return

        self.authenticated_user = username.lower()
        self.authenticated_role = role
        self.accept()

    # ------------------------------------------------------------------ #
    def keyPressEvent(self, event):
        # Block Escape from closing the login dialog -- there is no
        # "cancel" path out of login on a kiosk terminal.
        if event.key() == Qt.Key_Escape:
            event.ignore()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        # Prevent Alt+F4 / window-manager close at the login stage too.
        event.ignore()

    @staticmethod
    def _stylesheet():
        return """
        QDialog { background-color: #10151c; }
        #card {
            background-color: #1b232e;
            border-radius: 14px;
            border: 1px solid #2b3646;
        }
        #title { color: #f5f7fa; }
        #subtitle { color: #8b98a9; font-size: 13px; margin-bottom: 10px; }
        #input {
            background-color: #0f151d;
            color: #f5f7fa;
            border: 1px solid #2b3646;
            border-radius: 8px;
            padding: 12px;
            font-size: 14px;
        }
        #input:focus { border: 1px solid #3b82f6; }
        #loginBtn {
            background-color: #3b82f6;
            color: white;
            border-radius: 8px;
            padding: 12px;
            font-size: 14px;
            font-weight: 600;
        }
        #loginBtn:hover { background-color: #2f6fd9; }
        #error { color: #f87171; font-size: 12px; min-height: 16px; }
        #footer { color: #5b6879; font-size: 11px; margin-top: 6px; }
        """
