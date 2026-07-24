"""
gui/admin_dialog.py
--------------------
Admin-only panel, reachable from the dashboard only when the logged-in
user's role is "admin". Lets an admin reset a worker's password or add a
new worker account -- this is the ONLY place passwords can be changed,
satisfying the "no forgot password on the UI" requirement.
"""

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QComboBox, QListWidget, QMessageBox
)
from PyQt5.QtCore import Qt

from auth.user_manager import UserManager
from config import ROLE_ADMIN, ROLE_WORKER


class AdminDialog(QDialog):
    def __init__(self, user_manager: UserManager, parent=None):
        super().__init__(parent)
        self.user_manager = user_manager
        self.setWindowTitle("Admin Panel")
        self.setModal(True)
        self.setFixedSize(420, 480)
        self._build_ui()
        self._refresh_user_list()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("<b>Accounts</b>"))
        self.user_list = QListWidget()
        layout.addWidget(self.user_list)

        layout.addWidget(QLabel("<b>Reset password for selected user</b>"))
        self.new_password_input = QLineEdit()
        self.new_password_input.setPlaceholderText("New password")
        self.new_password_input.setEchoMode(QLineEdit.Password)
        layout.addWidget(self.new_password_input)

        reset_btn = QPushButton("Reset Password")
        reset_btn.clicked.connect(self._reset_password)
        layout.addWidget(reset_btn)

        layout.addWidget(QLabel("<b>Add new user</b>"))
        row = QHBoxLayout()
        self.new_username_input = QLineEdit()
        self.new_username_input.setPlaceholderText("Username")
        self.role_select = QComboBox()
        self.role_select.addItems([ROLE_WORKER, ROLE_ADMIN])
        row.addWidget(self.new_username_input)
        row.addWidget(self.role_select)
        layout.addLayout(row)

        self.new_user_password_input = QLineEdit()
        self.new_user_password_input.setPlaceholderText("Initial password")
        self.new_user_password_input.setEchoMode(QLineEdit.Password)
        layout.addWidget(self.new_user_password_input)

        add_btn = QPushButton("Add User")
        add_btn.clicked.connect(self._add_user)
        layout.addWidget(add_btn)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

    def _refresh_user_list(self):
        self.user_list.clear()
        for user in self.user_manager.list_users():
            self.user_list.addItem(f"{user['username']}  ({user['role']})")

    def _selected_username(self):
        item = self.user_list.currentItem()
        if not item:
            return None
        return item.text().split()[0]

    def _reset_password(self):
        username = self._selected_username()
        new_password = self.new_password_input.text()
        if not username or not new_password:
            QMessageBox.warning(self, "Missing info", "Select a user and enter a new password.")
            return
        self.user_manager.set_password(username, new_password)
        self.new_password_input.clear()
        QMessageBox.information(self, "Success", f"Password updated for '{username}'.")

    def _add_user(self):
        username = self.new_username_input.text().strip()
        password = self.new_user_password_input.text()
        role = self.role_select.currentText()
        if not username or not password:
            QMessageBox.warning(self, "Missing info", "Enter a username and password.")
            return
        try:
            self.user_manager.add_user(username, password, role)
        except ValueError as exc:
            QMessageBox.warning(self, "Error", str(exc))
            return
        self.new_username_input.clear()
        self.new_user_password_input.clear()
        self._refresh_user_list()
        QMessageBox.information(self, "Success", f"User '{username}' created.")
