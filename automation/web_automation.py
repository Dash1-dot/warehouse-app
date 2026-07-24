"""
automation/web_automation.py
-----------------------------
Drives the Temu Logistics portal via Selenium in response to each scanned
barcode. Runs on its own QThread so a slow page/network never freezes the
camera preview or the rest of the GUI.

Design choices:
  - A PERSISTENT Chrome profile (data/chrome_profile) is used instead of
    scripting the company login form. That means a human logs in once
    (handling any MFA/SSO), and the session cookie persists across app
    restarts -- we never store or automate warehouse portal credentials.
  - One barcode is processed at a time via a simple queue; the scanner is
    paused (vision/scanner.py) while a job is in flight and resumed only
    after Step C completes, which naturally serializes the automation loop
    as required by the spec.
  - All selectors live in config.py so they can be updated without digging
    into automation logic when the site's DOM changes.
"""

import queue

from PyQt5.QtCore import QThread, pyqtSignal

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service

from config import (
    LOGISTICS_URL, CHROME_PROFILE_DIR, SELENIUM_WAIT_TIMEOUT,
    SEL_UNPACK_PARCEL_INPUT, SEL_UNPACK_OK_BUTTON,
    SEL_PACKING_NAV_LINK, SEL_PACKING_ITEM_BARCODE_INPUT,
)
from utils.logger import get_logger

logger = get_logger(__name__)


class WebAutomationWorker(QThread):
    """
    Long-lived worker thread. Barcodes are pushed via submit_barcode()
    from the GUI thread and processed serially in run()'s loop.
    """

    status_message = pyqtSignal(str)          # human-readable progress text
    barcode_processed = pyqtSignal(str, bool)  # (barcode, success)
    driver_ready = pyqtSignal()
    fatal_error = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._running = False
        self.driver = None

    # ------------------------------------------------------------------ #
    # Public API (called from the GUI thread)
    # ------------------------------------------------------------------ #
    def submit_barcode(self, barcode: str):
        self._queue.put(barcode)

    def stop(self):
        self._running = False
        self._queue.put(None)  # unblock the queue.get()
        self.wait(5000)
        if self.driver:
            try:
                self.driver.quit()
            except WebDriverException:
                pass

    # ------------------------------------------------------------------ #
    # Thread body
    # ------------------------------------------------------------------ #
    def run(self):
        try:
            self.driver = self._launch_browser()
        except WebDriverException as exc:
            logger.exception("Failed to launch Chrome for automation.")
            self.fatal_error.emit(f"Could not start browser: {exc}")
            return

        self.driver.get(LOGISTICS_URL)
        self.status_message.emit(
            "Browser ready. If not already signed in, log in manually once -- "
            "the session will persist for future runs."
        )
        self.driver_ready.emit()

        self._running = True
        while self._running:
            barcode = self._queue.get()  # blocks until a barcode arrives
            if barcode is None:
                break
            self._process_barcode(barcode)

        logger.info("Web automation worker stopped.")

    # ------------------------------------------------------------------ #
    # Automation loop: Step A -> Step B -> Step C
    # ------------------------------------------------------------------ #
    def _process_barcode(self, barcode: str):
        logger.info("Processing barcode through automation loop: %s", barcode)
        try:
            self._step_a_unpacking_confirmation(barcode)
            self._step_b_packing_operation(barcode)
            self.status_message.emit(f"✔ Completed automation loop for {barcode}")
            self.barcode_processed.emit(barcode, True)
        except TimeoutException as exc:
            logger.exception("Automation step timed out for barcode %s", barcode)
            self.status_message.emit(f"✘ Timed out processing {barcode}: {exc}")
            self.barcode_processed.emit(barcode, False)
        except WebDriverException as exc:
            logger.exception("Selenium error for barcode %s", barcode)
            self.status_message.emit(f"✘ Browser error processing {barcode}: {exc}")
            self.barcode_processed.emit(barcode, False)
        # Step C (cache reset) is implicit: this method returns, the queue
        # loop goes back to blocking on the next barcode, and the GUI
        # re-arms the camera scanner once barcode_processed fires.

    def _step_a_unpacking_confirmation(self, barcode: str):
        """
        Page 1 - Return Order Management: fill the 'Unpacking confirmation'
        popup's Parcel number field and click OK.
        """
        self.status_message.emit("Step A: submitting unpacking confirmation...")
        wait = WebDriverWait(self.driver, SELENIUM_WAIT_TIMEOUT)

        parcel_input = wait.until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, SEL_UNPACK_PARCEL_INPUT))
        )
        parcel_input.clear()
        parcel_input.send_keys(barcode)

        ok_button = wait.until(
            EC.element_to_be_clickable((By.XPATH, SEL_UNPACK_OK_BUTTON))
        )
        ok_button.click()
        logger.info("Step A complete for %s", barcode)

    def _step_b_packing_operation(self, barcode: str):
        """
        Page 2 - Return Packing Operating: fill Item Barcode and press Enter.
        Navigates via the in-page nav link rather than driver.get() so we
        stay inside whatever single-page-app state the portal maintains.
        """
        self.status_message.emit("Step B: submitting packing operation...")
        wait = WebDriverWait(self.driver, SELENIUM_WAIT_TIMEOUT)

        try:
            nav_link = wait.until(
                EC.element_to_be_clickable((By.XPATH, SEL_PACKING_NAV_LINK))
            )
            nav_link.click()
        except TimeoutException:
            # Already on the packing page (nav link not present) -- continue.
            logger.info("Packing nav link not found; assuming already on Page 2.")

        item_input = wait.until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, SEL_PACKING_ITEM_BARCODE_INPUT))
        )
        item_input.clear()
        item_input.send_keys(barcode)
        item_input.send_keys(Keys.ENTER)
        logger.info("Step B complete for %s", barcode)

    # ------------------------------------------------------------------ #
    @staticmethod
    def _launch_browser() -> webdriver.Chrome:
        options = Options()
        options.add_argument(f"--user-data-dir={CHROME_PROFILE_DIR}")
        options.add_argument("--start-maximized")
        # Keep the automation browser out of the way of the fullscreen
        # kiosk GUI; adjust window placement per your dual-monitor setup.
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        service = Service(ChromeDriverManager().install())
        return webdriver.Chrome(service=service, options=options)
