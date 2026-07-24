"""
config.py
---------
Single source of truth for all tunable constants. Keeping configuration
centralized means the rest of the codebase never hardcodes paths, URLs,
timings, or selectors -- makes the app easy to adapt to a different
warehouse site or camera setup without touching business logic.
"""

import os

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
USERS_FILE = os.path.join(DATA_DIR, "users.json")
CHROME_PROFILE_DIR = os.path.join(DATA_DIR, "chrome_profile")
LOG_FILE = os.path.join(DATA_DIR, "app.log")

# ---------------------------------------------------------------------------
# Camera / Computer Vision
# ---------------------------------------------------------------------------
CAMERA_INDEX = 0                # OS index of the USB webcam/scanner camera
FRAME_WIDTH = 1280
FRAME_HEIGHT = 720
SCAN_FPS_TARGET = 30

# Cooldown (seconds) after a successful scan before the same barcode value
# can be accepted again. Prevents the automation loop from re-firing on the
# same physical label while it's still in front of the camera.
DUPLICATE_SCAN_COOLDOWN_SEC = 4.0

# ---------------------------------------------------------------------------
# Web Automation (Selenium)
# ---------------------------------------------------------------------------
LOGISTICS_URL = "https://work-eu.logisticsmngmt.com/"

# --- TODO: Replace these placeholder selectors with the real ones from the
# --- live site. Open the page, press F12 -> Inspect Element on each field.
#
# Page 1: "Return Order Management" -> "Unpacking confirmation" popup
SEL_UNPACK_PARCEL_INPUT = "input[name='parcelNumber']"      # CSS selector
SEL_UNPACK_OK_BUTTON = "//button[contains(text(),'OK')]"     # XPath

# Page 2: "Return Packing Operating"
SEL_PACKING_NAV_LINK = "//a[contains(text(),'Return Packing Operating')]"
SEL_PACKING_ITEM_BARCODE_INPUT = "input[name='itemBarcode']"

# Explicit-wait timeout (seconds) for each Selenium element lookup
SELENIUM_WAIT_TIMEOUT = 10

# ---------------------------------------------------------------------------
# Security / Kiosk
# ---------------------------------------------------------------------------
# Roles: "admin" can exit the kiosk and manage users; "worker" cannot.
ROLE_ADMIN = "admin"
ROLE_WORKER = "worker"

# PBKDF2 hashing parameters (used by auth/user_manager.py)
PBKDF2_ITERATIONS = 200_000
PBKDF2_ALGO = "sha256"
