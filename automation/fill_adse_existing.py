
from pathlib import Path
import json
import os
import re

from playwright.sync_api import sync_playwright


# =========================================================
# CONFIGURATION
# =========================================================

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "browser_profile"

MARKCARD_FILE = ROOT / "collected_data" / "raw" / "markcards_all_semesters.json"
CIA_FILE = ROOT / "collected_data" / "raw" / "cia_all_semesters.json"

# Set ADSE_DEBUG=1 to print every table cell of every ADSE row.
DEBUG = os.environ.get("ADSE_DEBUG") == "1"

LOGIN_URL = "https://adse-mentoring.com/login"
ACADEMICS_URL = "https://adse-mentoring.com/student/academics"

TIMEOUT = 60000

SEMESTER_NAMES = {
    1: "I",
    2: "II",
    3: "III",
    4: "IV",
    5: "V",
    6: "VI",
    7: "VII",
    8: "VIII",
}

GRADE_POINTS = {
    "O": 4.0,
    "A+": 3.6,
    "A": 3.2,
    "B+": 2.8,
    "B": 2.4,
    "C": 2.0,
    "P": 1.6,
    "F": 0.0,
}


# =========================================================
# BASIC HELPERS
# =========================================================

def normalize(value):
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


def clean_value(value):
    if value is None:
        return None

    value = str(value).strip()

    if value in ("", "-", "null", "None"):
        return None

    return value


def number(value):
    try:
        return float(str(value).strip())
    except (ValueError, TypeError):
        return None


def extract_awarded_mark(value):
    value = clean_value(value)

    if value is None:
        return None

    awarded = value.split("/")[0].strip()

    if awarded in ("", "-", "null", "None"):
        return None

    return awarded if number(awarded) is not None else None


# =========================================================
# LOAD SOURCE DATA
# =========================================================

def load_json(path):
    if not path.exists():
        raise FileNotFoundError(f"File not found:\n{path}")

    return json.loads(path.read_text(encoding="utf-8"))


def get_markcard_record(data, semester):
    for record in data.get("mark_cards", []):
        if str(record.get("semester")) == str(semester):
            return record

    raise ValueError(f"Mark Card for Semester {semester} not found.")


def get_cia_record(data, semester):
    return data.get("semesters", {}).get(str(semester), {})


# =========================================================
# MARK CARD PARSER
# =========================================================


def extract_markcard_subjects(semester_record):
    """
    Extracts valid subject rows from all Mark Card tables,
    regardless of component type.

    Preserves the existing preference:
    Theory > Practical > blank component.
    Unknown component types are also accepted.
    """

    rows = []

    for table in semester_record.get("tables", []):
        for row in table.get("rows", []):

            if not isinstance(row, list) or len(row) < 16:
                continue

            serial = str(row[0]).strip()
            name = str(row[1]).strip()
            component = str(row[2]).strip().lower()

            if not serial.isdigit() or not name:
                continue

            rows.append(row)

    if not rows:
        raise ValueError("No structured Mark Card subject rows found.")

    subjects = {}

    priority = {
        "": 1,
        "practical": 2,
        "theory": 3,
    }

    for row in rows:
        name = str(row[1]).strip()
        key = normalize(name)
        component = str(row[2]).strip().lower()

        record = {
            "subject_name": name,
            "component": component,
            "ese_max": clean_value(row[8]),
            "ese_awarded": clean_value(row[10]),
            "total_max": clean_value(row[11]),
            "total_awarded": clean_value(row[13]),
            "credits": clean_value(row[14]),
            "grade": clean_value(row[15]),
        }

        previous = subjects.get(key)

        if previous is None:
            subjects[key] = record
        else:
            old_priority = priority.get(previous["component"], 0)
            new_priority = priority.get(component, 0)

            if new_priority > old_priority:
                subjects[key] = record

    return subjects


def normalize_ese(subject):
    awarded = number(subject.get("ese_awarded"))
    maximum = number(subject.get("ese_max"))

    if awarded is None or maximum is None or maximum == 0:
        return None

    if maximum in (30, 50):
        result = awarded / maximum * 100
    elif maximum == 25:
        result = awarded / maximum * 50
    else:
        return None

    return str(round(result, 2))




# =========================================================
# CIA PARSER
# =========================================================

def extract_cia_subjects(semester_record):
    """
    Supports the two CIA row layouts currently identified
    in the university's KnowledgePro data.

    Standard layout (9 or more columns):
        Subject = column 1
        CIA1    = column 2
        CIA2    = column 5
        CIA3    = column 8

    Compact layout (8 columns):
        Subject = column 1
        CIA1    = unavailable
        CIA2    = column 2
        CIA3    = column 5

    Missing or blank marks are returned as None.
    Duplicate columns are ignored.
    No semester number is hardcoded.
    """

    candidates = []

    for table in semester_record.get("tables", []):
        subject_rows = []

        for row in table.get("rows", []):
            if not isinstance(row, list) or len(row) < 8:
                continue

            serial = str(row[0]).strip()
            name = str(row[1]).strip()

            # Ignore headers, section labels and unrelated rows.
            if not serial.isdigit() or not name:
                continue

            subject_rows.append(row)

        if subject_rows:
            candidates.append(subject_rows)

    if not candidates:
        return {}

    # Select the table containing the most subject rows.
    rows = max(candidates, key=len)

    subjects = {}

    for row in rows:
        name = str(row[1]).strip()
        key = normalize(name)

        if len(row) == 8:
            # Compact layout: two available CIA components.
            cia1 = None
            cia2 = extract_awarded_mark(row[2])
            cia3 = extract_awarded_mark(row[5])

        elif len(row) >= 9:
            # Standard layout: three CIA components.
            cia1 = extract_awarded_mark(row[2])
            cia2 = extract_awarded_mark(row[5])
            cia3 = extract_awarded_mark(row[8])

        else:
            continue

        subjects[key] = {
            "CIA1": cia1,
            "CIA2": cia2,
            "CIA3": cia3,
        }

    return subjects


# =========================================================
# WEBSITE NAVIGATION
# =========================================================

def open_semester(page, semester):
    print(f"\nOpening Semester {SEMESTER_NAMES[semester]}...")

    # Direct navigation preserves the existing login session.
    page.goto(
        ACADEMICS_URL,
        wait_until="domcontentloaded"
    )

    button = page.get_by_role(
        "button",
        name=f"Semester {SEMESTER_NAMES[semester]}",
        exact=True
    )

    button.wait_for(state="visible", timeout=20000)
    button.scroll_into_view_if_needed()
    button.click()

    heading = page.get_by_role(
        "heading",
        name=re.compile(
            rf"Semester\s+{semester}\s+Details",
            re.I
        )
    )

    heading.wait_for(state="visible", timeout=20000)

    print(f"Semester {semester} selected.")

    edit_button = page.get_by_role(
        "button",
        name="Edit Semester",
        exact=True
    )

    edit_button.wait_for(state="visible", timeout=20000)
    edit_button.click()

    page.wait_for_timeout(1200)

    print("Edit Semester page opened.")


# =========================================================
# GET EXISTING ADSE SUBJECT ROWS
# =========================================================

def get_live_subject_rows(page):
    rows = page.locator("tr")
    subjects = []

    for index in range(rows.count()):
        row = rows.nth(index)
        cells = row.locator("td")

        if DEBUG and cells.count() >= 12:
            print("\n--- ROW INSPECTION ---")
            for i in range(cells.count()):
                cell = cells.nth(i)
                print(
                    i,
                    "TEXT:", cell.inner_text().strip(),
                    "SELECTS:", cell.locator("select").count(),
                    "INPUTS:", cell.locator("input").count()
                )
                
        if cells.count() < 12:
            continue

        serial = cells.nth(0).inner_text().strip()
        name = cells.nth(1).inner_text().strip()

        if not serial.isdigit() or not name:
            continue

        subjects.append({
            "name": name,
            "row": row,
        })

    return subjects


# =========================================================
# FILL ADSE INPUT FIELDS
# =========================================================

def fill_cell(row, column, value, description):
    value = clean_value(value)

    if value is None:
        print(f"    {description}: unavailable; unchanged")
        return False

    cells = row.locator("td")

    if cells.count() <= column:
        print(f"    {description}: column missing")
        return False

    control = cells.nth(column).locator("input, textarea").first

    if control.count() == 0:
        print(f"    {description}: no editable input")
        return False

    if not control.is_enabled():
        print(f"    {description}: disabled")
        return False

    if control.get_attribute("readonly") is not None:
        print(f"    {description}: read-only")
        return False

    old_value = control.input_value().strip()
    new_value = str(value).strip()

    if old_value == new_value:
        print(f"    {description}: already {new_value}")
        return False

    control.fill(new_value)

    print(f"    {description}: {old_value} -> {new_value}")
    return True


def fill_subject(live_subject, markcard_subjects, cia_subjects, index, total):
    name = live_subject["name"]
    row = live_subject["row"]
    key = normalize(name)

    print(f"\n{index}/{total}: {name}")

    markcard = markcard_subjects.get(key)
    cia = cia_subjects.get(key)

    if not markcard:
        print("    Mark Card match not found.")
    else:
        print(f"    Matched Mark Card: {markcard['subject_name']}")

    if not cia:
        print("    CIA match not found; CIA fields unchanged.")

    changed = False

    if markcard:
        changed |= fill_cell(row, 2, markcard["credits"], "Credits")
        changed |= fill_cell(row, 6, normalize_ese(markcard), "ESE")
        changed |= fill_cell(row, 7, markcard["total_awarded"], "Total Marks Obtained")
        changed |= fill_cell(row, 8, markcard["total_max"], "Maximum Marks")
        changed |= fill_cell(row, 9, markcard["grade"], "Grade")

        grade = clean_value(markcard["grade"])

        if grade:
            point = GRADE_POINTS.get(grade.upper())

            if point is not None:
                changed |= fill_cell(row, 10, point, "Grade Point")

    if cia:
        changed |= fill_cell(row, 3, cia["CIA1"], "CIA 1")
        changed |= fill_cell(row, 4, cia["CIA2"], "MSE / CIA 2")
        changed |= fill_cell(row, 5, cia["CIA3"], "CIA 3")

    # Column 11: Attendance -- NEVER MODIFY.
    # Subject Type -- NEVER MODIFY.

    return changed


# =========================================================
# FILL ONE SEMESTER
# =========================================================

def fill_semester(page, semester, markcard_data, cia_data):
    print("\n" + "=" * 60)
    print(f"PROCESSING SEMESTER {semester}")
    print("=" * 60)

    markcard_record = get_markcard_record(
        markcard_data,
        semester
    )

    markcard_subjects = extract_markcard_subjects(
        markcard_record
    )

    cia_record = get_cia_record(
        cia_data,
        semester
    )

    cia_subjects = extract_cia_subjects(
        cia_record
    )

    print("Mark Card subjects:", len(markcard_subjects))
    print("CIA subjects:", len(cia_subjects))

    if not cia_subjects:
        print(
            "WARNING: CIA subject rows unavailable. "
            "CIA fields will be left unchanged."
        )

    open_semester(page, semester)

    live_subjects = get_live_subject_rows(page)

    if not live_subjects:
        raise RuntimeError(
            "No existing subject rows found. "
            "Nothing was filled."
        )

    print("\nExisting ADSE subjects:", len(live_subjects))

    changed_count = 0

    for index, subject in enumerate(live_subjects, start=1):
        if fill_subject(
            subject,
            markcard_subjects,
            cia_subjects,
            index,
            len(live_subjects)
        ):
            changed_count += 1

    print("\n" + "=" * 60)
    print(f"SEMESTER {semester} ENTRY COMPLETED")
    print("=" * 60)

    print("Existing subject rows:", len(live_subjects))
    print("Rows with changed values:", changed_count)
    print("Attendance: untouched")
    print("Subject Type: untouched")
    print("Missing source values: left unchanged")

    if not cia_subjects:
        print("CIA fields: unchanged because source rows were unavailable")

    screenshot = ROOT / f"semester_{semester}_before_save.png"

    page.screenshot(
        path=str(screenshot),
        full_page=True
    )

    print(f"Review screenshot: {screenshot}")

    print(
        "\nNOW REVIEW THE FILLED VALUES IN CHROME."
    )
    print(
        "Click Save Changes yourself in the browser."
    )


# =========================================================
# SEMESTER CHOICE
# =========================================================

def available_semesters(markcard_data):
    found = set()

    for record in markcard_data.get("mark_cards", []):
        try:
            found.add(int(record.get("semester")))
        except (TypeError, ValueError):
            continue

    return sorted(s for s in found if s in SEMESTER_NAMES)


def parse_choice(text, available):
    """
    Returns a list of semesters to fill, [] for "nothing / try again",
    or None for "exit".
    """
    text = text.strip().lower()

    if text == "0":
        return None

    if text in ("a", "all"):
        return list(available)

    parts = [p for p in re.split(r"[\s,]+", text) if p]

    if not parts or not all(p.isdigit() for p in parts):
        print("Invalid choice. Enter semester number(s), A for all, or 0.")
        return []

    chosen = []

    for part in parts:
        number_ = int(part)

        if number_ not in SEMESTER_NAMES:
            print(f"Semester {number_} is not valid (use 1-8).")
        elif number_ not in available:
            print(
                f"No marks were extracted for Semester {number_}. "
                "Run option 3 again if it should be there."
            )
        elif number_ not in chosen:
            chosen.append(number_)

    return chosen


# =========================================================
# MAIN PROGRAM
# =========================================================

def main():
    print("=" * 60)
    print("ADSE AUTOMATIC ENTRY")
    print("=" * 60)

    print("\nFINAL SAVE STAYS WITH YOU: this tool only fills the forms.")
    print("It never clicks Save Changes - you review and save in ADSE yourself.")

    print("\nLoading source files...")

    markcard_data = load_json(MARKCARD_FILE)

    if CIA_FILE.exists():
        cia_data = load_json(CIA_FILE)
        print("Mark Card data loaded.")
        print("CIA data loaded.")
    else:
        cia_data = {}
        print("Mark Card data loaded.")
        print("CIA data not found; CIA fields will be left unchanged.")

    available = available_semesters(markcard_data)

    if not available:
        raise RuntimeError(
            "No Mark Card data found. "
            "Run option 3 (Extract academic marks and CIA) first."
        )

    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            channel="chrome",
            headless=False,
            accept_downloads=True,
            no_viewport=True,
            args=["--start-maximized"],
        )

        page = (
            context.pages[0]
            if context.pages
            else context.new_page()
        )

        page.set_default_timeout(TIMEOUT)
        page.set_default_navigation_timeout(TIMEOUT)

        try:
            # LOGIN ONLY ONCE
            page.goto(
                LOGIN_URL,
                wait_until="domcontentloaded"
            )

            input(
                "\nLog in to ADSE in Chrome. "
                "After logging in, press ENTER here once..."
            )

            print("\nLogin step completed.")

            names = ", ".join(str(s) for s in available)

            # SEMESTER LOOP
            while True:
                choice = input(
                    f"\nSemesters with extracted marks: {names}\n"
                    "Enter semester number(s) to fill (e.g. 3 or 3,4), "
                    "A for all of them,\nor 0 to EXIT and close the browser: "
                )

                chosen = parse_choice(choice, available)

                if chosen is None:
                    print("\nClosing browser. Goodbye!")
                    break

                for position, semester in enumerate(chosen):
                    try:
                        fill_semester(
                            page,
                            semester,
                            markcard_data,
                            cia_data
                        )

                    except Exception as error:
                        print("\nERROR while processing this semester:")
                        print(error)
                        print(
                            "\nCheck Chrome and the terminal output. "
                            "Nothing was saved."
                        )

                    if position < len(chosen) - 1:
                        input(
                            f"\nReview Semester {semester} in Chrome and "
                            "click Save Changes yourself.\n"
                            "Press ENTER here to continue to the next "
                            "semester (unsaved changes are lost)..."
                        )

                if not chosen:
                    continue

                print("\n" + "-" * 60)
                print("YOUR NEXT ACTION:")
                print("1. Review the entries in Chrome.")
                print("2. Click Save Changes in Chrome - the final save is yours.")
                print("3. Return to this terminal.")
                print("4. Enter another semester, or 0 to exit.")
                print("-" * 60)

                # The next loop iteration waits for the next choice.
                # It does NOT click Save Changes automatically.

        finally:
            print("\nClosing Chrome...")
            context.close()
            print("Browser closed.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\nERROR: {error}")
        input("\nPress ENTER to go back...")
