from pathlib import Path
import json
import re
from datetime import datetime
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

PROJECT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_DIR / "collected_data" / "raw"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_FILE = OUTPUT_DIR / "cia_all_semesters.json"

CIA_URL = (
    "https://kp.christuniversity.in/KnowledgePro/"
    "studentWiseAttendanceSummary.do"
    "?method=getPreviousSemesterInternalMarkDetails"
)

VALID_SEMESTERS = range(1, 9)

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4,
         "V": 5, "VI": 6, "VII": 7, "VIII": 8}


def clean_text(value):
    return re.sub(r"\s+", " ", value or "").strip()


def semester_from_class(text):
    """
    Class names start with the semester number,
    e.g. "1ABC X", "3ABC DEF Y".
    Returns an int 1-8, or None when it cannot be determined.
    """
    text = clean_text(text)

    match = re.match(r"(\d{1,2})(?!\d)", text)
    if match and int(match.group(1)) in VALID_SEMESTERS:
        return int(match.group(1))

    match = re.search(r"\bsem(?:ester)?\s*[:\-.]?\s*(\d{1,2})\b", text, re.I)
    if match and int(match.group(1)) in VALID_SEMESTERS:
        return int(match.group(1))

    match = re.search(
        r"\bsem(?:ester)?\s*[:\-.]?\s*(VIII|VII|VI|IV|V|III|II|I)\b",
        text, re.I
    )
    if match:
        return ROMAN[match.group(1).upper()]

    return None


def discover_classes(options):
    """
    options: list of {"text": ..., "value": ...} from the class dropdown.
    Returns ({semester: (value, label)}, [notes]).
    """
    found = {}
    notes = []

    for option in options:
        value = clean_text(option.get("value"))
        label = clean_text(option.get("text"))

        if not value or not label or label.lower().startswith("select"):
            continue

        semester = semester_from_class(label)

        if semester is None:
            notes.append(f"Ignored unrecognised class: {label!r}")
            continue

        if semester in found:
            notes.append(
                f"Semester {semester} has more than one class; "
                f"keeping {found[semester][1]!r}, ignoring {label!r}"
            )
            continue

        found[semester] = (value, label)

    return dict(sorted(found.items())), notes


def extract_page_data(page, name):
    tables = page.locator("table").evaluate_all("""
        tables => tables.map((table, index) => ({
            index,
            rows: Array.from(table.querySelectorAll("tr")).map(row =>
                Array.from(row.querySelectorAll("th, td")).map(cell =>
                    cell.innerText.trim()
                )
            )
        }))
    """)

    return {
        "name": name,
        "url": page.url,
        "title": page.title(),
        "captured_at": datetime.now().isoformat(timespec="seconds"),
        "page_text": page.locator("body").inner_text(),
        "tables": tables,
    }


def open_cia_page(page):
    page.goto(CIA_URL, wait_until="domcontentloaded", timeout=60000)

    try:
        page.locator("select[name='classesId']").first.wait_for(
            state="visible", timeout=25000
        )
    except PlaywrightTimeoutError:
        raise RuntimeError(
            "The CIA page did not open. "
            "Please make sure you are logged in to KnowledgePro."
        )

    page.wait_for_timeout(800)


def collect(page):
    """Collect CIA / Mid-Sem marks of every class available to this student."""

    print("\nStarting CIA marks collection...")

    open_cia_page(page)

    options = page.locator("select[name='classesId'] option").evaluate_all("""
        options => options.map(option => ({
            text: option.text.trim(),
            value: option.value
        }))
    """)

    available, notes = discover_classes(options)

    for note in notes:
        print("  Note:", note)

    if not available:
        raise RuntimeError("No CIA classes were found in the dropdown.")

    print(
        "CIA data available for semester(s): "
        + ", ".join(str(s) for s in available)
    )

    semesters = {}
    errors = []

    for semester, (class_value, label) in available.items():
        try:
            print(f"Collecting CIA - Semester {semester} ({label})...")

            open_cia_page(page)

            page.locator("select[name='classesId']").first.select_option(
                class_value
            )

            submit = page.locator("#buttonId")

            if submit.count() == 0:
                submit = page.get_by_role(
                    "button", name=re.compile("Submit", re.IGNORECASE)
                )

            submit.first.click()

            try:
                page.wait_for_load_state("domcontentloaded", timeout=15000)
            except PlaywrightTimeoutError:
                pass

            page.wait_for_timeout(1500)

            semesters[str(semester)] = extract_page_data(
                page, f"Semester {semester} CIA Results"
            )

            print(f"Semester {semester}: collected.")

        except Exception as error:
            message = f"Semester {semester} ({label}): {error}"
            print("  WARNING:", message)
            errors.append(message)

    if not semesters:
        raise RuntimeError("No CIA data could be collected.")

    result = {
        "source": CIA_URL,
        "collected_at": datetime.now().isoformat(timespec="seconds"),
        "semesters": semesters,
        "collection_errors": errors,
    }

    OUTPUT_FILE.write_text(
        json.dumps(result, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print("\nCIA collection complete.")
    print("Semesters collected:", ", ".join(sorted(semesters)))
    print("Saved:", OUTPUT_FILE)

    return result
