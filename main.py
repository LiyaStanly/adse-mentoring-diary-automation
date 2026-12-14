"""
UNIVERSITY AUTOMATION
Run this single file:   python main.py

1. Extract attendance from screenshots
2. Fill attendance in ADSE
3. Extract academic marks and CIA data from KnowledgePro
4. Fill academic marks in ADSE
0. Exit

Works for any number of semesters (1-8): whatever is available for you
is detected automatically. This tool never clicks Save/Submit in ADSE -
the final save is always yours.
"""

import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

# Keep the terminal output readable on every Windows console.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent
AUTOMATION = ROOT / "automation"
FRONTEND = ROOT / "attendance_upload_frontend"

PROFILE_DIR = ROOT / "browser_profile"
RAW = ROOT / "collected_data" / "raw"

ATTENDANCE_JSON = FRONTEND / "attendance_extracted.json"
MARKCARD_JSON = RAW / "markcards_all_semesters.json"
CIA_JSON = RAW / "cia_all_semesters.json"

HOME_URL = (
    "https://kp.christuniversity.in/KnowledgePro/"
    "StudentLoginNewAction.do?method=returnHomePage"
)

UPLOAD_PORT = int(os.environ.get("ATTENDANCE_PORT", "5000"))

REQUIRED_PACKAGES = {
    "flask": "Flask",
    "PIL": "Pillow",
    "pytesseract": "pytesseract",
    "playwright": "playwright",
}

LINE = "=" * 58

SAVE_NOTICE = (
    "FINAL SAVE STAYS WITH YOU\n"
    "  This tool only fills the forms. It never clicks Save / Submit.\n"
    "  Review everything in Chrome and press Save yourself."
)


# --------------------------------------------------
# SETUP CHECKS
# --------------------------------------------------

def ensure_dependencies():
    missing = [
        package for module, package in REQUIRED_PACKAGES.items()
        if importlib.util.find_spec(module) is None
    ]

    if not missing:
        return

    print("\nSome required Python packages are missing:")
    print("  " + ", ".join(missing))

    answer = input("Install them now? [Y/n]: ").strip().lower()

    if answer not in ("", "y", "yes"):
        print("Cannot continue without them. Run:")
        print("  python -m pip install -r requirements.txt")
        sys.exit(1)

    result = subprocess.run([
        sys.executable, "-m", "pip", "install",
        "-r", str(ROOT / "requirements.txt")
    ])

    if result.returncode != 0:
        print("\nInstallation failed. Run this yourself and try again:")
        print("  python -m pip install -r requirements.txt")
        sys.exit(1)

    importlib.invalidate_caches()
    print("\nPackages installed.")


def find_tesseract():
    found = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")

    if found:
        return found

    for path in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ):
        if Path(path).exists():
            return path

    return None


def find_chrome():
    found = (
        os.environ.get("CHROME_PATH")
        or shutil.which("chrome")
        or shutil.which("google-chrome")
        or shutil.which("chrome.exe")
    )

    if found:
        return found

    for path in (
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
    ):
        if path and Path(path).exists():
            return path

    return None


def require_chrome():
    if find_chrome():
        return True

    print("\nGoogle Chrome was not found on this computer.")
    print("Install Chrome from https://www.google.com/chrome and try again.")
    return False


def require_tesseract():
    if find_tesseract():
        return True

    print("\nTesseract OCR is not installed (needed to read screenshots).")
    print("Windows: open PowerShell and run")
    print("  winget install --id UB-Mannheim.TesseractOCR")
    print("or download it from https://github.com/UB-Mannheim/tesseract/wiki")
    print("Then close this window, open a new terminal and run main.py again.")
    return False


# --------------------------------------------------
# SAVED-DATA STATUS
# --------------------------------------------------

def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def attendance_semesters():
    data = read_json(ATTENDANCE_JSON) or {}
    return sorted(
        int(s) for s, records in data.get("semesters", {}).items() if records
    )


def markcard_semesters():
    data = read_json(MARKCARD_JSON) or {}
    return sorted(
        int(card["semester"]) for card in data.get("mark_cards", [])
        if str(card.get("semester", "")).isdigit()
    )


def cia_semesters():
    data = read_json(CIA_JSON) or {}
    return sorted(int(s) for s in data.get("semesters", {}) if s.isdigit())


def describe(semesters):
    if not semesters:
        return "none yet"
    return "semester " + ", ".join(str(s) for s in semesters)


def show_status():
    print("\nSaved data:")
    print("  Attendance :", describe(attendance_semesters()))
    print("  Marks      :", describe(markcard_semesters()))
    print("  CIA        :", describe(cia_semesters()))


# --------------------------------------------------
# 1. EXTRACT ATTENDANCE FROM SCREENSHOTS
# --------------------------------------------------

def wait_for_port(port, seconds=20):
    deadline = time.time() + seconds

    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.3)

    return False


def extract_attendance():
    print("\n" + LINE)
    print("1. EXTRACT ATTENDANCE FROM SCREENSHOTS")
    print(LINE)

    if not require_tesseract():
        return

    url = f"http://127.0.0.1:{UPLOAD_PORT}"

    environment = os.environ.copy()
    environment["ATTENDANCE_AUTO_FILL"] = "0"
    environment["ATTENDANCE_PORT"] = str(UPLOAD_PORT)

    process = subprocess.Popen(
        [sys.executable, str(FRONTEND / "app.py")],
        cwd=str(FRONTEND),
        env=environment,
    )

    try:
        if not wait_for_port(UPLOAD_PORT):
            print("\nThe upload page could not start.")
            print(f"Is something else using port {UPLOAD_PORT}?")
            process.terminate()
            return

        print(f"\nThe upload page is open at {url}")
        print("  - Upload your ESPro attendance screenshots, semester by semester.")
        print("  - Upload every semester you have (1-8). Skip the ones you don't.")
        print("  - Click 'Finish & Submit' on the page when you are done.")

        webbrowser.open(url)

        process.wait()

    except KeyboardInterrupt:
        process.terminate()
        print("\nStopped.")

    print("\nAttendance extracted:", describe(attendance_semesters()))

    print_attendance_report()

    if attendance_semesters():
        print("\nNext: choose option 2 to fill it in ADSE.")
    else:
        print("No attendance was extracted. Run option 1 again.")


def print_attendance_report():
    """List every subject that was read, and what could not be used."""

    data = read_json(ATTENDANCE_JSON) or {}
    skipped = data.get("skipped_subjects", {})

    for semester in sorted(data.get("semesters", {}), key=int):
        records = data["semesters"][semester]

        print(f"\n  Semester {semester}: {len(records)} subject(s) read")

        for record in records:
            parts = []

            for kind in ("theory", "practical"):
                values = record.get(kind)
                if values:
                    parts.append(
                        f"{kind.title()} {values['classes_attended']}"
                        f"/{values['classes_held']}"
                    )

            flag = "   <-- CHECK: will be skipped in ADSE" \
                if record.get("needs_review") else ""

            print(f"    - {record['subject']}  ({', '.join(parts) or 'no numbers'})"
                  + flag)

        for item in skipped.get(semester, []):
            print(f"    x {item['subject']}  (not filled: {item['reason']})")

    print(
        "\n  If a subject is missing or its name looks wrong, upload a clearer "
        "screenshot\n  (expand the subject fully) and run option 1 again."
    )


# --------------------------------------------------
# 2. FILL ATTENDANCE IN ADSE
# --------------------------------------------------

def fill_attendance():
    print("\n" + LINE)
    print("2. FILL ATTENDANCE IN ADSE")
    print(LINE)
    print(SAVE_NOTICE)

    if not attendance_semesters():
        print("\nNo extracted attendance found. Run option 1 first.")
        return

    if not require_chrome():
        return

    subprocess.run(
        [sys.executable, str(AUTOMATION / "fill_adse_attendance.py")],
        cwd=str(ROOT),
    )


# --------------------------------------------------
# 3. EXTRACT ACADEMIC MARKS AND CIA FROM KNOWLEDGEPRO
# --------------------------------------------------

def extract_academics():
    print("\n" + LINE)
    print("3. EXTRACT ACADEMIC MARKS AND CIA DATA FROM KNOWLEDGEPRO")
    print(LINE)

    if not require_chrome():
        return

    from playwright.sync_api import sync_playwright

    sys.path.insert(0, str(ROOT))
    from automation.collect_markcards import collect as collect_markcards
    from automation.collect_cia import collect as collect_cia

    with sync_playwright() as playwright:
        try:
            context = playwright.chromium.launch_persistent_context(
                user_data_dir=str(PROFILE_DIR),
                channel="chrome",
                headless=False,
                accept_downloads=True,
                viewport={"width": 1440, "height": 950},
            )
        except Exception as error:
            print("\nChrome could not be started:", str(error).splitlines()[0])
            print("Close any Chrome window opened by this tool and try again.")
            return

        try:
            page = context.pages[0] if context.pages else context.new_page()

            print("\nOpening KnowledgePro...")
            page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)

            input(
                "\nLog in to KnowledgePro in Chrome (complete any CAPTCHA).\n"
                "Once the dashboard is open, press ENTER here..."
            )

            try:
                collect_markcards(page)
            except Exception as error:
                print("\nMark Card collection failed:", error)

            try:
                collect_cia(page)
            except Exception as error:
                print("\nCIA collection failed:", error)

        except KeyboardInterrupt:
            print("\nStopped.")

        finally:
            context.close()

    print("\n" + LINE)
    print("EXTRACTION SUMMARY")
    print(LINE)
    print("Marks :", describe(markcard_semesters()))
    print("CIA   :", describe(cia_semesters()))
    print("Saved in:", RAW)

    if markcard_semesters():
        print("\nNext: choose option 4 to fill ADSE.")


# --------------------------------------------------
# 4. FILL ACADEMIC MARKS IN ADSE
# --------------------------------------------------

def fill_academics():
    print("\n" + LINE)
    print("4. FILL ACADEMIC MARKS IN ADSE")
    print(LINE)
    print(SAVE_NOTICE)

    if not markcard_semesters():
        print("\nNo extracted marks found. Run option 3 first.")
        return

    if not require_chrome():
        return

    subprocess.run(
        [sys.executable, str(AUTOMATION / "fill_adse_existing.py")],
        cwd=str(ROOT),
    )


# --------------------------------------------------
# MENU
# --------------------------------------------------

ACTIONS = {
    "1": extract_attendance,
    "2": fill_attendance,
    "3": extract_academics,
    "4": fill_academics,
}


def main():
    ensure_dependencies()

    while True:
        print("\n" + LINE)
        print("UNIVERSITY AUTOMATION")
        print(LINE)
        print("1. Extract attendance from screenshots")
        print("2. Fill attendance in ADSE")
        print("3. Extract academic marks and CIA data from KnowledgePro")
        print("4. Fill academic marks in ADSE")
        print("0. Exit")

        show_status()
        print("\n" + SAVE_NOTICE)

        try:
            choice = input("\nChoose an option: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            return

        if choice == "0":
            print("\nGoodbye!")
            return

        action = ACTIONS.get(choice)

        if action is None:
            print("Invalid choice. Enter 1, 2, 3, 4 or 0.")
            continue

        try:
            action()
        except KeyboardInterrupt:
            print("\nStopped. Back to the menu.")
        except Exception as error:
            print(f"\nERROR: {error}")


if __name__ == "__main__":
    main()