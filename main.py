"""
main.py
-------
Entry point. Flow:
    1. Launch QApplication.
    2. Show LoginScreen (fullscreen, no escape) until credentials succeed.
    3. Launch the Dashboard (kiosk-locked main window) for that user.

Run with:  python main.py
"""

import sys
from PyQt5.QtWidgets import QApplication

from auth.user_manager import UserManager
from auth.login_screen import LoginScreen
from gui.dashboard import Dashboard
from utils.logger import get_logger

logger = get_logger("main")


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)

    user_manager = UserManager()

    login = LoginScreen(user_manager)
    if login.exec_() != LoginScreen.Accepted:
        # Login dialog has no cancel path in kiosk mode, but keep this
        # as a safe fallback in case exec_() returns unexpectedly.
        logger.warning("Login was not completed. Exiting.")
        sys.exit(0)

    logger.info(
        "Launching dashboard for user '%s' (role=%s).",
        login.authenticated_user, login.authenticated_role,
    )

    dashboard = Dashboard(
        user_manager=user_manager,
        username=login.authenticated_user,
        role=login.authenticated_role,
    )
    dashboard.show()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
