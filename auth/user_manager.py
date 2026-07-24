"""
auth/user_manager.py
---------------------
Handles credential storage and verification. No "Forgot Password" UI is
ever exposed here by design -- password resets are only possible through
UserManager.set_password(), which the Admin Panel calls after the admin
has already authenticated. Passwords are never stored or logged in plaintext.

Storage: a simple local JSON file (data/users.json). For larger deployments,
swap _load()/_save() for a call to a central auth API or SQL database --
the rest of the app only depends on the public methods below, so nothing
else needs to change.
"""

import json
import os
import hashlib
import secrets

from config import USERS_FILE, DATA_DIR, PBKDF2_ITERATIONS, PBKDF2_ALGO, ROLE_ADMIN, ROLE_WORKER
from utils.logger import get_logger

logger = get_logger(__name__)


class UserManager:
    def __init__(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        if not os.path.exists(USERS_FILE):
            self._seed_default_users()
        self._users = self._load()

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def authenticate(self, username: str, password: str):
        """
        Returns the user's role ("admin"/"worker") on success, or None on
        failure. Uses constant-time comparison to resist timing attacks.
        """
        record = self._users.get(username.strip().lower())
        if not record:
            logger.warning("Login failed: unknown user '%s'", username)
            return None

        candidate_hash = self._hash_password(password, bytes.fromhex(record["salt"]))
        if secrets.compare_digest(candidate_hash, record["hash"]):
            logger.info("User '%s' authenticated (role=%s)", username, record["role"])
            return record["role"]

        logger.warning("Login failed: bad password for '%s'", username)
        return None

    def is_admin(self, username: str) -> bool:
        record = self._users.get(username.strip().lower())
        return bool(record) and record["role"] == ROLE_ADMIN

    def set_password(self, username: str, new_password: str):
        """Admin-only operation (enforce the admin check in the caller/UI)."""
        username = username.strip().lower()
        if username not in self._users:
            raise ValueError(f"No such user: {username}")
        salt = secrets.token_bytes(16)
        self._users[username]["salt"] = salt.hex()
        self._users[username]["hash"] = self._hash_password(new_password, salt)
        self._save()
        logger.info("Password reset for user '%s'", username)

    def add_user(self, username: str, password: str, role: str = ROLE_WORKER):
        username = username.strip().lower()
        if username in self._users:
            raise ValueError(f"User '{username}' already exists")
        salt = secrets.token_bytes(16)
        self._users[username] = {
            "role": role,
            "salt": salt.hex(),
            "hash": self._hash_password(password, salt),
        }
        self._save()
        logger.info("Created new user '%s' (role=%s)", username, role)

    def list_users(self):
        return [{"username": u, "role": r["role"]} for u, r in self._users.items()]

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _hash_password(password: str, salt: bytes) -> str:
        return hashlib.pbkdf2_hmac(
            PBKDF2_ALGO, password.encode("utf-8"), salt, PBKDF2_ITERATIONS
        ).hex()

    def _load(self):
        with open(USERS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

    def _save(self):
        with open(USERS_FILE, "w", encoding="utf-8") as f:
            json.dump(self._users, f, indent=2)

    def _seed_default_users(self):
        """
        Creates a starter users.json with one admin and one worker account
        on first run only. CHANGE THESE DEFAULT PASSWORDS IMMEDIATELY via
        the Admin Panel before deploying to the warehouse floor.
        """
        logger.warning(
            "No users.json found -- seeding default accounts "
            "(admin/admin123, worker/worker123). CHANGE THESE PASSWORDS."
        )
        users = {}
        for username, password, role in [
            ("admin", "admin123", ROLE_ADMIN),
            ("worker", "worker123", ROLE_WORKER),
        ]:
            salt = secrets.token_bytes(16)
            users[username] = {
                "role": role,
                "salt": salt.hex(),
                "hash": self._hash_password(password, salt),
            }
        with open(USERS_FILE, "w", encoding="utf-8") as f:
            json.dump(users, f, indent=2)
