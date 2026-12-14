import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright


BASE_DIR = Path(__file__).resolve().parents[1]

ATTENDANCE_FILE = (
    BASE_DIR
    / "attendance_upload_frontend"
    / "attendance_extracted.json"
)

PROFILE_DIR = BASE_DIR / "browser_profile"

ATTENDANCE_URL = "https://adse-mentoring.com/student/attendance"
CDP_PORT = int(os.environ.get("CDP_PORT", "9222"))
CDP_URL = f"http://127.0.0.1:{CDP_PORT}"


# --------------------------------------------------
# CHROME CONNECTION
# --------------------------------------------------

def cdp_ready():
    try:
        with urllib.request.urlopen(CDP_URL + "/json/version", timeout=1.5):
            return True
    except Exception:
        return False


def find_chrome():
    found = os.environ.get("CHROME_PATH") or shutil.which("chrome") \
        or shutil.which("google-chrome") or shutil.which("chrome.exe")

    if found:
        return found

    candidates = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
    ]

    return next((c for c in candidates if c and Path(c).exists()), None)


def start_chrome():
    """Open Chrome with remote debugging so this script can control it."""

    chrome = find_chrome()

    if not chrome:
        raise RuntimeError(
            "Google Chrome was not found. Install Chrome, or start it "
            f"yourself with --remote-debugging-port={CDP_PORT}."
        )

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    print("\nStarting Chrome...")

    process = subprocess.Popen([
        chrome,
        f"--remote-debugging-port={CDP_PORT}",
        f"--user-data-dir={PROFILE_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
        "about:blank",
    ])

    for _ in range(60):
        if cdp_ready():
            return process
        time.sleep(0.5)

    process.terminate()
    raise RuntimeError(
        "Chrome started but did not accept the connection on port "
        f"{CDP_PORT}. Close all Chrome windows that use this tool's "
        "profile and try again."
    )


def close_started_chrome(browser, process):
    """Close the Chrome window this script opened (not the user's own)."""

    if process is None:
        return

    try:
        browser.new_browser_cdp_session().send("Browser.close")
        process.wait(timeout=10)
    except Exception:
        try:
            process.terminate()
        except Exception:
            pass


# --------------------------------------------------
# SEMESTER SELECTION
# --------------------------------------------------

def ask_semester(available):
    names = ", ".join(str(s) for s in available)

    while True:
        value = input(
            f"\nSemesters with extracted attendance: {names}\n"
            "Which semester do you want to fill? (0 = back to menu): "
        ).strip()

        if value == "0":
            return None

        if value.isdigit() and int(value) in available:
            return int(value)

        print(f"Invalid choice. Enter one of: {names} (or 0).")


def select_semester(page, semester):
    roman = {
        1: "I", 2: "II", 3: "III", 4: "IV",
        5: "V", 6: "VI", 7: "VII", 8: "VIII"
    }[semester]

    dropdowns = page.locator("select")
    for i in range(dropdowns.count()):
        dropdown = dropdowns.nth(i)
        options = dropdown.locator("option").all_text_contents()

        if any(f"Semester {roman}".lower() in option.lower() for option in options):
            dropdown.select_option(str(semester))
            page.wait_for_timeout(1000)
            print(f"Selected Semester {roman}")
            return

    raise RuntimeError("Could not find the semester dropdown.")


def get_subject_card(subject_input):
    current = subject_input

    for _ in range(12):
        current = current.locator("xpath=..")

        has_category = (
            current.locator('option[value="THEORY"]').count() > 0
            and current.locator('option[value="PRACTICAL"]').count() > 0
        )
        number_fields = current.locator('input[type="number"]')

        if has_category and number_fields.count() >= 3:
            return current

    raise RuntimeError("Could not identify the subject form.")


def fill_number_field(fields, index, value, subject, label):
    if value is None:
        return

    if fields.count() <= index:
        raise RuntimeError(
            f"{subject}: {label} field was not found after selecting "
            "the Practical category. No attendance was saved."
        )

    fields.nth(index).fill(str(value))


def fill_attendance_form(page, records):
    valid_records = []

    for record in records:
        if record.get("needs_review"):
            print(
                "MANUAL REVIEW - skipped:",
                record.get("subject"),
                "(OCR conflict or unspecified category)"
            )
            continue

        theory = record.get("theory")
        practical = record.get("practical")

        if not theory and not practical:
            print("MANUAL REVIEW - skipped:", record.get("subject"))
            continue

        # ADSE Practical means the form displays BOTH Theory and Practical.
        category = "PRACTICAL" if practical else "THEORY"
        valid_records.append((record, category))

    if not valid_records:
        print("No verified attendance records to enter.")
        return

    subject_selector = 'input[placeholder="e.g. Deep Learning"]'
    subject_inputs = page.locator(subject_selector)

    if subject_inputs.count() == 0:
        raise RuntimeError("The attendance subject form is not open.")

    # One card per subject, not one card per attendance category.
    for _ in range(len(valid_records) - subject_inputs.count()):
        page.get_by_role("button", name="Add Subject", exact=True).click()
        page.wait_for_timeout(300)

    subject_inputs = page.locator(subject_selector)
    filled = 0

    for index, (record, category) in enumerate(valid_records):
        subject = record["subject"]
        subject_input = subject_inputs.nth(index)
        card = get_subject_card(subject_input)

        subject_input.fill(subject)

        category_select = card.locator(
            'select:has(option[value="THEORY"])'
        )
        if category_select.count() == 0:
            raise RuntimeError(f"Category selector not found for {subject}.")

        category_select.first.select_option(category)
        page.wait_for_timeout(400)

        number_fields = card.locator('input[type="number"]')

        # Index 0 is Credits. Never fill it in Attendance.
        # Theory category: index 1 = Theory Held, index 2 = Theory Attended.
        # Practical category: index 1 = Theory Held, index 2 = Theory Attended,
        #                     index 3 = Practical Held, index 4 = Practical Attended.
        theory = record.get("theory")
        practical = record.get("practical")

        if category == "THEORY":
            if not theory:
                raise RuntimeError(
                    f"{subject}: Theory category selected but Theory data is missing."
                )
            if number_fields.count() < 3:
                raise RuntimeError(
                    f"{subject}: expected Credits + 2 Theory fields; "
                    f"found {number_fields.count()} number fields."
                )

            fill_number_field(
                number_fields, 1, theory["classes_held"], subject, "Theory Classes Held"
            )
            fill_number_field(
                number_fields, 2, theory["classes_attended"], subject, "Theory Classes Attended"
            )

        else:
            if number_fields.count() < 5:
                raise RuntimeError(
                    f"{subject}: Practical selection should display Credits "
                    "+ Theory Held/Attended + Practical Held/Attended. "
                    f"Found only {number_fields.count()} number fields. "
                    "Stopped without saving; inspect the form structure."
                )

            if theory:
                fill_number_field(
                    number_fields, 1, theory["classes_held"], subject, "Theory Classes Held"
                )
                fill_number_field(
                    number_fields, 2, theory["classes_attended"], subject, "Theory Classes Attended"
                )

            if practical:
                fill_number_field(
                    number_fields, 3, practical["classes_held"], subject, "Practical Classes Held"
                )
                fill_number_field(
                    number_fields, 4, practical["classes_attended"], subject, "Practical Classes Attended"
                )

        filled += 1
        print(f"{filled}. {subject} | ADSE category: {category.title()}")

        if theory:
            print(
                f"   Theory: {theory['classes_attended']}/"
                f"{theory['classes_held']}"
            )
        if practical:
            print(
                f"   Practical: {practical['classes_attended']}/"
                f"{practical['classes_held']}"
            )

    print("\nUnique subject cards filled:", filled)
    print("Course Code and Credits were left blank.")
    print("ADSE attendance has NOT been saved.")


def main():
    if not ATTENDANCE_FILE.exists():
        raise FileNotFoundError(
            "No extracted attendance found. "
            "Run option 1 (Extract attendance from screenshots) first."
        )

    data = json.loads(ATTENDANCE_FILE.read_text(encoding="utf-8"))

    available = sorted(
        int(semester)
        for semester, records in data.get("semesters", {}).items()
        if records
    )

    if not available:
        raise RuntimeError(
            "The extracted attendance file has no records. "
            "Run option 1 again with clear screenshots."
        )

    print("\nFINAL SAVE STAYS WITH YOU: this tool only fills the form.")
    print("It never clicks Save/Submit - you review and save in ADSE yourself.")

    chrome_process = None

    with sync_playwright() as p:
        if cdp_ready():
            print("\nUsing the Chrome window that is already open.")
        else:
            chrome_process = start_chrome()

        browser = p.chromium.connect_over_cdp(CDP_URL)

        try:
            if not browser.contexts:
                raise RuntimeError("No Chrome browser context found.")

            context = browser.contexts[0]
            page = context.new_page()
            page.set_default_timeout(15000)

            print("\nOpening ADSE Mentoring in a new tab...")
            page.goto(ATTENDANCE_URL, wait_until="domcontentloaded")

            input(
                "\nLog in if required. Make sure the ADSE Attendance page "
                "is ready, then press ENTER here..."
            )

            first_round = True

            while True:
                semester = ask_semester(available)

                if semester is None:
                    break

                records = data.get("semesters", {}).get(str(semester), [])

                print(f"\nGrouped subjects for Semester {semester}: {len(records)}")

                if not first_round:
                    page.goto(ATTENDANCE_URL, wait_until="domcontentloaded")

                first_round = False

                try:
                    select_semester(page, semester)

                    page.get_by_text(
                        "Enter Attendance", exact=False
                    ).wait_for(state="visible")

                    fill_attendance_form(page, records)

                except Exception as error:
                    print(f"\nERROR in Semester {semester}: {error}")
                    print("Nothing was saved. You can pick another semester.")
                    continue

                print("\n================================")
                print("ATTENDANCE FILLING COMPLETED")
                print("================================")
                print("Review all entries in the Chrome tab.")
                print("Click Add/Save Attendance manually.")
                print("The script will NOT save the form - the final save is yours.")

                input(
                    "\nPress ENTER after you have reviewed and saved "
                    "this semester in ADSE..."
                )

        finally:
            close_started_chrome(browser, chrome_process)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\nERROR: {error}")

    input("\nPress ENTER to go back...")
