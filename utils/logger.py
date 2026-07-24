"""
utils/logger.py
----------------
Centralized logger. Every module imports get_logger(__name__) instead of
calling print(), so warehouse IT can audit scan/automation activity from
data/app.log (rotated daily) without touching the console.
"""

import logging
import os
from logging.handlers import TimedRotatingFileHandler

from config import DATA_DIR, LOG_FILE

os.makedirs(DATA_DIR, exist_ok=True)

_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)-25s | %(message)s"


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        # Already configured (avoids duplicate handlers on repeated imports)
        return logger

    logger.setLevel(logging.INFO)

    formatter = logging.Formatter(_FORMAT)

    file_handler = TimedRotatingFileHandler(
        LOG_FILE, when="midnight", backupCount=14, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger
