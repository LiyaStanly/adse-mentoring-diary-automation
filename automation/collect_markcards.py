from pathlib import Path
import json
import re
from datetime import datetime
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

PROJECT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_DIR / "collected_data" / "raw"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_FILE = OUTPUT_DIR / "markcards_all_semesters.json"

MARKCARD_URL = (
    "https://kp.christuniversity.in/KnowledgePro/"
    "StudentLoginNewAction.do?method=initMarksCard"
)

VALID_SEMESTERS = range(1, 9)

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4,
         "V": 5, "VI": 6, "VII": 7, "VIII": 8}

# Options that are not the regular result for a semester.
EXTRA_EXAM_WORDS = re.compile(
    r"supp|arrear|re-?appear|improve|revaluat|re-?val", re.I
)


def clean_text(value):
    return re.sub(r"\s+", " ", value or "").strip()


def semester_from_option(value, text):
    """
    Work out which semester a Mark Card dropdown option belongs to.

    1. Label text such as "Sem : 3" / "Semester 3" / "Semester III".
    2. Fallback: the value format "<examId>_<semester>" (e.g. 1234_3).
    Returns an int 1-8, or None when the option is not recognised.
    """
    text = clean_text(text)

    match = re.search(r"\bsem(?:ester)?\s*[:\-.]?\s*(\d{1,2})\b", text, re.I)
    if match and int(match.group(1)) in VALID_SEMESTERS:
        return int(match.group(1))

    match = re.search(
        r"\bsem(?:ester)?\s*[:\-.]?\s*(VIII|VII|VI|IV|V|III|II|I)\b",
        text, re.I
    )
    if match:
        return ROMAN[match.group(1).upper()]

    match = re.fullmatch(r"\d+_(\d{1,2})", clean_text(value))
    if match and int(match.group(1)) in VALID_SEMESTERS:
        return int(match.group(1))

    return None


def discover_semesters(options):
    """
    options: list of {"text": ..., "value": ...} from the exam dropdown.
    Returns ({semester: (value, label)}, [notes]).
    """
    grouped = {}
    notes = []

    for option in options:
        value = clean_text(option.get("value"))
        label = clean_text(option.get("text"))

        if not value:
            continue

        semester = semester_from_option(value, label)

        if semester is None:
            notes.append(f"Ignored unrecognised option: {label!r} ({value})")
            continue

        grouped.setdefault(semester, []).append((value, label))

    found = {}

    for semester, choices in grouped.items():
        regular = [c for c in choices if not EXTRA_EXAM_WORDS.search(c[1])]
        chosen = (regular or choices)[0]
        found[semester] = chosen

        if len(choices) > 1:
            notes.append(
                f"Semester {semester} has {len(choices)} options; "
                f"using: {chosen[1]}"
            )

    return dict(sorted(found.items())), notes


def extract_tables(page):
    tables = page.locator("table").evaluate_all("""
        tables => tables.map((table, index) => ({
            index,
            rows: Array.from(table.querySelectorAll("tr")).map(row =>
                Array.from(row.querySelectorAll("th, td")).map(cell =>
                    (cell.innerText || cell.textContent || "").trim()
                )
            ).filter(row => row.some(cell => cell.trim()))
        }))
    """)

    unique_tables = []
    seen = set()

    for table in tables:
        normalized_rows = [
            [clean_text(cell) for cell in row]
            for row in table["rows"]
        ]
        signature = json.dumps(normalized_rows, ensure_ascii=False)

        if signature and signature not in seen:
            seen.add(signature)
            unique_tables.append({"rows": normalized_rows})

    return unique_tables


def open_markcard_page(page):
    page.goto(MARKCARD_URL, wait_until="domcontentloaded", timeout=60000)

    try:
        page.locator("#regularExamId").wait_for(
            state="visible", timeout=25000
        )
    except PlaywrightTimeoutError:
        raise RuntimeError(
            "The Mark Card page did not open. "
            "Please make sure you are logged in to KnowledgePro."
        )


def list_exam_options(page):
    open_markcard_page(page)

    return page.locator("#regularExamId option").evaluate_all("""
        options => options.map(option => ({
            text: option.text.trim(),
            value: option.value
        }))
    """)


def collect_markcard(page, semester, exam_value):
    print(f"\nCollecting Mark Card - Semester {semester}...")

    open_markcard_page(page)

    page.locator("#regularExamId").select_option(exam_value)
    page.locator("input[onclick*='getMarkscard']").click()

    try:
        page.get_by_text(
            "STATEMENT OF MARKS", exact=False
        ).first.wait_for(timeout=25000)
    except PlaywrightTimeoutError:
        raise RuntimeError(
            f"Semester {semester}: Mark Card did not appear."
        )

    page.wait_for_timeout(1200)
    tables = extract_tables(page)

    combined_text = " ".join(
        cell
        for table in tables
        for row in table["rows"]
        for cell in row
    ).upper()

    if "STATEMENT OF MARKS" not in combined_text or "SUBJECT" not in combined_text:
        raise RuntimeError(
            f"Semester {semester}: Expected Mark Card data was not detected."
        )

    print(f"Semester {semester}: {len(tables)} unique tables collected.")

    return {
        "semester": int(semester),
        "source": "KnowledgePro My Marks Card",
        "tables": tables,
        "table_count": len(tables),
        "collected_at": datetime.now().isoformat(timespec="seconds"),
    }


def collect(page):
    """Collect the Mark Card of every semester available to this student."""

    results = {
        "mark_cards": [],
        "collection_errors": [],
    }

    options = list_exam_options(page)
    available, notes = discover_semesters(options)

    for note in notes:
        print("  Note:", note)

    if not available:
        raise RuntimeError(
            "No Mark Card semesters were found in the KnowledgePro "
            "dropdown. Are you logged in?"
        )

    print(
        "Mark Cards available for semester(s): "
        + ", ".join(str(s) for s in available)
    )

    for semester, (exam_value, label) in available.items():
        try:
            record = collect_markcard(page, semester, exam_value)
            results["mark_cards"].append(record)

        except Exception as error:
            message = f"Semester {semester} ({label}): {error}"
            print("  WARNING:", message)
            results["collection_errors"].append(message)

    if not results["mark_cards"]:
        raise RuntimeError("No Mark Card could be collected.")

    OUTPUT_FILE.write_text(
        json.dumps(results, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print("\nMark Card collection complete.")
    print("Semesters collected:",
          ", ".join(str(r["semester"]) for r in results["mark_cards"]))
    print("Saved:", OUTPUT_FILE)

    return results
