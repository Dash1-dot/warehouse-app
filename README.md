# Warehouse Scanning Kiosk

A full-screen Windows kiosk terminal that scans package barcodes via webcam
and automatically drives the Temu Logistics portal (unpacking confirmation
+ packing operation) for each scan.

## Project Structure

```
warehouse_kiosk_app/
├── main.py                    # Entry point
├── config.py                  # All tunable constants & selectors
├── requirements.txt
├── auth/
│   ├── user_manager.py        # Credential storage + PBKDF2 hashing
│   └── login_screen.py        # Fullscreen login dialog (no "forgot pwd")
├── kiosk/
│   └── kiosk_lock.py          # Fullscreen lock, close interception,
│                               # Windows-key hook, admin exit dialog
├── vision/
│   └── scanner.py             # OpenCV + pyzbar camera thread
├── automation/
│   └── web_automation.py      # Selenium automation loop (Step A/B/C)
├── gui/
│   ├── dashboard.py           # Main kiosk window
│   └── admin_dialog.py        # Admin-only user management panel
├── utils/
│   └── logger.py              # Rotating file + console logging
└── data/                      # Created at runtime: users.json, logs,
                                # Chrome profile (all git-ignored)
```

## 1. Install

Requires Python 3.10+ and Google Chrome installed on the target machine.

```bash
python -m venv venv
venv\Scripts\activate            # Windows
pip install -r requirements.txt
```

`pyzbar` needs the Visual C++ Redistributable on Windows for its bundled
`zbar` DLLs — install it from https://aka.ms/vs/17/release/vc_redist.x64.exe
if you see an `ImportError` about zbar on first run.

## 2. First Run — Default Accounts

On first launch, `data/users.json` is auto-created with two seed accounts:

| Username | Password  | Role   |
|----------|-----------|--------|
| admin    | admin123  | admin  |
| worker   | worker123 | worker |

**Change both passwords immediately** via the in-app Admin Panel (log in as
`admin`, click "Admin Panel" in the header) before deploying to the floor.
There is intentionally no other way to reset a password from the UI.

## 3. Configure the Logistics Site Selectors (Required)

`config.py` contains placeholder CSS/XPath selectors for the popup fields
on `work-eu.logisticsmngmt.com`. These **must** be updated to match the
live DOM before the automation loop will work:

```python
SEL_UNPACK_PARCEL_INPUT = "input[name='parcelNumber']"
SEL_UNPACK_OK_BUTTON = "//button[contains(text(),'OK')]"
SEL_PACKING_NAV_LINK = "//a[contains(text(),'Return Packing Operating')]"
SEL_PACKING_ITEM_BARCODE_INPUT = "input[name='itemBarcode']"
```

**How to find the real values:** open the portal in Chrome, press `F12` →
right-click the target field → *Inspect* → in DevTools right-click the
highlighted HTML element → *Copy → Copy selector* (for CSS) or
*Copy → Copy XPath* (for XPath). Paste the result into `config.py`.

## 4. First-Time Portal Login

The automation browser uses a **persistent Chrome profile**
(`data/chrome_profile/`) rather than scripting your company credentials.
The first time you run the app:

1. Start the app and log in as a worker.
2. The automation Chrome window opens to the logistics portal.
3. Manually sign in once (handles SSO/MFA safely).
4. The session persists in the profile folder for all future runs — no
   credentials are ever stored by this app.

## 5. Run

```bash
python main.py
```

The app opens the login screen fullscreen, then the kiosk dashboard
fullscreen after successful login.

## 6. Exiting Kiosk Mode

- Clicking the **X**, pressing **Alt+F4**, or the OS sending a close
  signal all route through the same admin-password modal — the window
  never actually closes without it.
- The **Windows key and Alt+Tab** are additionally blocked at the OS level
  via a `ctypes` low-level keyboard hook while the app is running, so
  workers can't switch away to the desktop.
- Click **"Exit Kiosk"** in the header, or trigger any close attempt, and
  enter an admin account's password to unlock and quit cleanly.

⚠️ Because the keyboard hook affects the whole Windows session, always
test on a machine you can restart before deploying widely — if the app
crashes before removing the hook, a reboot clears it.

## 7. How the Automation Loop Works

1. **Camera thread** (`vision/scanner.py`) continuously reads frames,
   decodes barcodes with `pyzbar`, and draws a green box + label on any
   hit. On a new (non-duplicate) barcode, it emits `barcode_detected` and
   pauses itself.
2. **Dashboard** receives the barcode, shows "PROCESSING" state, and hands
   it to the automation worker's queue.
3. **Automation thread** (`automation/web_automation.py`):
   - **Step A** — fills the "Unpacking confirmation" popup's Parcel
     number field on Page 1 and clicks OK.
   - **Step B** — navigates to Page 2, fills Item Barcode, presses Enter.
   - **Step C** — the loop returns; the dashboard resumes the camera
     scanner, ready for the next physical package.
4. All activity is timestamped in the on-screen log and in
   `data/app.log` (rotated daily, 14-day retention).

## 8. Customization Notes

- **Multiple cameras**: change `CAMERA_INDEX` in `config.py`.
- **Duplicate-scan cooldown**: `DUPLICATE_SCAN_COOLDOWN_SEC` controls how
  long before the same barcode can trigger the loop again (default 4s).
- **Selenium timeouts**: `SELENIUM_WAIT_TIMEOUT` (default 10s) — raise
  this if the portal is slow on your warehouse network.
- **Adding more admins/workers**: use the in-app Admin Panel, or call
  `UserManager().add_user(username, password, role)` from a Python shell.

## 9. Known Limitations

- The Windows-key hook only blocks the key while `main.py` is running as a
  normal user process; for kiosk deployments at scale, pairing this with
  Windows' built-in **Assigned Access** (Settings → Accounts → Other
  users → Kiosk) or a Group Policy that disables the key entirely gives
  defense in depth.
- If the barcode format on your labels isn't supported by `pyzbar`
  (e.g. proprietary 2D formats), swap in `cv2.barcode_BarcodeDetector` or
  a vendor SDK inside `vision/scanner.py::_detect_and_annotate` — the rest
  of the app is decoupled from the detection engine.
