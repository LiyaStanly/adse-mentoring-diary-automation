import json
import re
from pathlib import Path

from PIL import Image, ImageOps, ImageStat
import pytesseract


import os
import shutil

# --------------------------------------------------
# PATHS AND CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_ROOT = BASE_DIR / "uploads"
OUTPUT_FILE = BASE_DIR / "attendance_extracted.json"


tesseract_path = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")

if not tesseract_path:
    possible_paths = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]

    tesseract_path = next(
        (path for path in possible_paths if Path(path).exists()),
        None
    )

if not tesseract_path:
    raise FileNotFoundError(
        "Tesseract OCR is not installed or could not be found. "
        "Install Tesseract OCR and add it to PATH."
    )

pytesseract.pytesseract.tesseract_cmd = tesseract_path

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}

RATIO_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)"
)

OLD_RATIO_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s+of\s+(\d+(?:\.\d+)?)",
    re.I
)

CATEGORY_PATTERN = re.compile(r"\b(theory|practical)\b", re.I)
NA_CATEGORY_PATTERN = re.compile(
    r"\b(?:N\s*/\s*A|N\s*A|NOT\s+APPLICABLE)\b",
    re.I
)
# The "VIEW" button is the anchor for every subject. OCR sometimes misreads
# it (VIEN, VIFW, V1EW ...), so accept the common misreadings.
VIEW_PATTERN = re.compile(
    r"\b(?:V{1,2}[I1l|!]{1,2}E[WNV]|V{1,2}EW|VIFW)\b", re.I
)

# Words a subject name cannot end with - the name continues on the next line.
CONNECTOR_WORDS = {
    "AND", "OF", "FOR", "TO", "IN", "ON", "WITH", "THE", "OR", "&", "-", "A", "AN",
}

OCR_NOISE_TOKENS = {"if", "f", "i", "l", "j", "|", "~", "i]", "[", "]", "t", "wa]"}

# Subjects that were seen but could not be read (reported to the user).
SKIPPED_SUBJECTS = []


# --------------------------------------------------
# COMMON HELPERS
# --------------------------------------------------

def number(value):
    value = float(value)
    return int(value) if value.is_integer() else value


def valid_counts(attended, held):
    # Accept normal attendance and explicitly recorded 0/0 attendance.
    return (
        (held == 0 and attended == 0)
        or (held > 0 and 0 <= attended <= held)
    )


def make_record(
    semester,
    subject,
    category,
    attended,
    held,
    source
):
    if not subject or not valid_counts(attended, held):
        return None

    percentage = round(attended / held * 100, 2) if held > 0 else 0.0

    return {
        "semester": semester,
        "subject": subject,
        "category": category,
        "classes_held": number(held),
        "classes_attended": number(attended),
        "attendance_percentage": percentage,
        "source_screenshot": source,
        "needs_review": category == "Unspecified"
    }

def clean_subject(text):
    text = VIEW_PATTERN.sub("", text)
    text = strip_trailing_noise(text)
    text = re.sub(r"\b(theory|practical)\b", "", text, flags=re.I)
    text = re.sub(r"\s+", " ", text)
    text = text.strip(" |:-_~*'\"[]{}")

    # Remove trailing attendance numbers and percentages.
    text = re.sub(
        r"\s+\d+(?:\.\d+)?(?:\s+.*)?$",
        "",
        text
    ).strip()

    text = text.strip(" |:-_~*'\"[]{}")

    # Remove common OCR artifacts at the end of subject names.
    text = re.sub(
        r"(?:\s+(?:if|f|i|i\]|~))+$",
        "",
        text,
        flags=re.I
    )

    # Remove OCR artifacts such as 5A and 4g at the end.
    text = re.sub(r"\s+\d+[A-Za-z]$", "", text)

    # Remove trailing OCR artifacts and stray quotation marks.
    text = re.sub(
        r"\s+(?:if|f|i|i\]|~)\s*[\)\]\|~'\"‘’]*$",
        "",
        text,
        flags=re.I
    )

    text = text.strip(" ‘’'\"")

    return text


def strip_trailing_noise(text):
    tokens = text.split()

    while tokens and (
        tokens[-1].lower() in OCR_NOISE_TOKENS
        or not re.search(r"[A-Za-z0-9]", tokens[-1])
    ):
        tokens.pop()

    return " ".join(tokens)


def continues_on_next_line(previous, current):
    """
    True when `previous` is the first half of a subject name that wrapped
    onto the line `current` (for example "... (NODE.JS AND" + "EXPRESS.JS)").
    """
    previous = strip_trailing_noise(previous)

    if not previous:
        return False

    # Lines that belong to the attendance details, not to a name.
    if (
        find_ratio(previous)
        or "%" in previous
        or VIEW_PATTERN.search(previous)
        or CATEGORY_PATTERN.search(previous)
        or re.search(r"\b(details|n/a|multiple types|co-?curricular)\b",
                     previous, re.I)
    ):
        return False

    # "EXPRESS.JS)" has a closing bracket that was never opened.
    if current.count(")") > current.count("("):
        return True

    # "(NODE.JS AND" has a bracket that was never closed.
    if previous.count("(") > previous.count(")"):
        return True

    last_word = previous.split()[-1].upper().strip("(),.")

    return last_word in CONNECTOR_WORDS


def find_ratio(text, old_layout=False):
    pattern = OLD_RATIO_PATTERN if old_layout else RATIO_PATTERN
    match = pattern.search(text)

    if not match:
        return None

    attended = float(match.group(1))
    held = float(match.group(2))

    if not valid_counts(attended, held):
        return None

    return attended, held


# --------------------------------------------------
# OLD ESPro LAYOUT
# Example:
# Theory
# 44.50 of 45.50 (97.8%)
#
# Practical
# 30.00 of 30.00 (100%)
# --------------------------------------------------

def parse_old_layout(text, semester, source):

    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    records = []

    headers = [
        i for i, line in enumerate(lines)
        if re.search(
            r"\btotal\b.*\bpresent\b.*\babsent\b",
            line,
            re.I
        )
    ]

    for position, header_index in enumerate(headers):

        end_index = (
            headers[position + 1]
            if position + 1 < len(headers)
            else len(lines)
        )

        block = lines[header_index + 1:end_index]

        if not block:
            continue

        subject = clean_subject(block[0])

        if not subject:
            continue

        category_found = False

        for i, line in enumerate(block):

            category_match = CATEGORY_PATTERN.search(line)

            if not category_match:
                continue

            category = category_match.group(1).title()

            # Search the category line and nearby lines
            # for the "attended of held" values.
            ratio = None

            for nearby in block[i:i + 4]:
                ratio = find_ratio(nearby, old_layout=True)
                if ratio:
                    break

            if ratio:
                attended, held = ratio

                record = make_record(
                    semester,
                    subject,
                    category,
                    attended,
                    held,
                    source
                )

                if record:
                    records.append(record)
                    category_found = True

        # If no category details were detected, use the
        # overall attendance but explicitly flag it.
        # Never pretend this is Theory or Practical.
        if not category_found:

            numbers = re.findall(
                r"\d+(?:\.\d+)?",
                block[0]
            )

            if len(numbers) >= 3:

                held = float(numbers[0])
                attended = float(numbers[1])

                record = make_record(
                    semester,
                    subject,
                    "Unspecified",
                    attended,
                    held,
                    source
                )

                if record:
                    records.append(record)

    return records


# --------------------------------------------------
# NEW ESPro LAYOUT
# Example:
# CLOUD COMPUTING
# VIEW
# CSES32P 65/67 ...
# Multiple Types
# Practical 27/29
# Theory 38/38
# --------------------------------------------------
def has_explicit_zero_held(block):
    text = " ".join(block)

    patterns = [
        r"\b0\s*/\s*0\b",
        r"\b0(?:\.0+)?\s+of\s+0(?:\.0+)?\b",
        r"\b0\s+classes?\s+held\b",
        r"\bheld\s*[:=]?\s*0\b",
    ]

    return any(
        re.search(pattern, text, re.I)
        for pattern in patterns
    )

def parse_new_layout(text, semester, source):

    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    records = []

    view_positions = [
        i for i, line in enumerate(lines)
        if VIEW_PATTERN.search(line)
    ]

    for position, view_index in enumerate(view_positions):

        # Identify the course heading.
        heading = VIEW_PATTERN.sub("", lines[view_index]).strip()
        name_index = view_index

        # If VIEW is on its own line, use the previous line.
        if not heading and view_index > 0:
            name_index = view_index - 1
            heading = lines[name_index]

        # Handle wrapped course names.
        wraps = 0

        while (
            heading
            and name_index > 0
            and wraps < 2
            and continues_on_next_line(
                lines[name_index - 1],
                heading
            )
        ):
            name_index -= 1
            heading = (
                strip_trailing_noise(lines[name_index])
                + " "
                + heading
            )
            wraps += 1

        subject = clean_subject(heading)

        if not subject:
            continue

        end_index = (
            view_positions[position + 1]
            if position + 1 < len(view_positions)
            else len(lines)
        )

        block = lines[view_index + 1:end_index]

        category_records = []

        # --------------------------------------------------
        # 1. Extract Theory, Practical and N/A attendance.
        # N/A is mapped to Theory because ADSE only offers
        # Theory and Practical.
        # --------------------------------------------------

        for i, line in enumerate(block):

            category_match = CATEGORY_PATTERN.search(line)
            na_match = NA_CATEGORY_PATTERN.search(line)

            if category_match:
                category = category_match.group(1).title()

            elif na_match:
                category = "Theory"

            else:
                continue

            ratio = find_ratio(line)

            if not ratio:
                for nearby in block[i + 1:i + 3]:
                    ratio = find_ratio(nearby)
                    if ratio:
                        break

            if ratio:
                attended, held = ratio

                record = make_record(
                    semester,
                    subject,
                    category,
                    attended,
                    held,
                    source
                )

                if record:
                    category_records.append(record)

        if category_records:
            records.extend(category_records)
            continue

        # --------------------------------------------------
        # 2. No category-specific ratio found.
        # Look for a summary ratio anywhere in the subject.
        # --------------------------------------------------

        summary_ratio = None

        for line in block:
            summary_ratio = find_ratio(line)

            if summary_ratio:
                break

        # Determine the category for the summary.
        # N/A must be entered as Theory.
        category = "Theory"

        for line in block:

            if NA_CATEGORY_PATTERN.search(line):
                category = "Theory"
                break

            category_match = CATEGORY_PATTERN.search(line)

            if category_match:
                category = category_match.group(1).title()
                break

        if summary_ratio:

            attended, held = summary_ratio

            record = make_record(
                semester,
                subject,
                category,
                attended,
                held,
                source
            )

            if record:
                records.append(record)

            continue

        # --------------------------------------------------
        # 3. Explicit zero classes held.
        # Save the subject as 0 attended / 0 held.
        # --------------------------------------------------

        if has_explicit_zero_held(block):

            record = make_record(
                semester,
                subject,
                category,
                0,
                0,
                source
            )

            if record:
                records.append(record)

            continue

        # --------------------------------------------------
        # 4. Keep track of subjects that OCR could not read.
        # Do not silently discard them.
        # --------------------------------------------------

        SKIPPED_SUBJECTS.append((
            semester,
            subject,
            "Attendance values could not be detected; check screenshot manually"
        ))

    return records


# --------------------------------------------------
# GROUP THEORY + PRACTICAL UNDER ONE SUBJECT
# --------------------------------------------------

def group_subject_records(records):
    grouped = {}

    for record in records:
        subject = re.sub(r"\s+", " ", record["subject"]).strip()
        key = subject.casefold()

        if key not in grouped:
            grouped[key] = {
                "semester": record["semester"],
                "subject": subject,
                "category": "Theory",
                "theory": None,
                "practical": None,
                "source_screenshots": [],
                "needs_review": False,
            }

        item = grouped[key]
        category = record["category"].strip().lower()

        if record.get("source_screenshot"):
            if record["source_screenshot"] not in item["source_screenshots"]:
                item["source_screenshots"].append(record["source_screenshot"])

        if category in {"theory", "practical"}:
            section = {
                "classes_held": record["classes_held"],
                "classes_attended": record["classes_attended"],
                "attendance_percentage": record["attendance_percentage"],
            }

            existing = item[category]
            if existing is None:
                item[category] = section
            elif existing != section:
                # Conflicting OCR values must be checked manually.
                item["needs_review"] = True
        else:
            item["needs_review"] = True

    output = []
    for item in grouped.values():
        # ADSE's Practical category opens both Theory and Practical sections.
        item["category"] = (
            "Practical" if item["practical"] is not None else "Theory"
        )
        if item["theory"] is None and item["practical"] is None:
            item["needs_review"] = True
        output.append(item)

    return output


# --------------------------------------------------
# LAYOUT DETECTION
# --------------------------------------------------

def parse_attendance(text, semester, source):

    if "total present absent percent" in text.lower():
        return parse_old_layout(text, semester, source)

    if VIEW_PATTERN.search(text):
        return parse_new_layout(text, semester, source)

    return []


# --------------------------------------------------
# OCR (with clean-up for dark-theme screenshots)
# --------------------------------------------------

def prepare_image(image):
    """Greyscale, make the background light, boost contrast, enlarge."""

    gray = ImageOps.grayscale(image.convert("RGB"))

    if ImageStat.Stat(gray).mean[0] < 128:
        gray = ImageOps.invert(gray)

    gray = ImageOps.autocontrast(gray)

    if gray.width < 2000:
        gray = gray.resize(
            (gray.width * 2, gray.height * 2), Image.LANCZOS
        )

    return gray


def read_image(image_path, semester):
    """
    OCR a screenshot twice (cleaned-up and original) and keep whichever
    reading yields more attendance records. Returns (text, records).
    """

    image = Image.open(image_path).convert("RGB")

    best_text, best_records = "", []

    for candidate in (prepare_image(image), image):
        text = pytesseract.image_to_string(candidate, config="--psm 6")
        records = parse_attendance(text, semester, image_path.name)

        if not best_text or len(records) > len(best_records):
            best_text, best_records = text, records

    return best_text, best_records


# --------------------------------------------------
# PROCESS ALL LATEST UPLOADS
# --------------------------------------------------

def extract_all_attendance():

    result = {
        "semesters": {},
        "ocr_text": {},
        "extraction_note": (
            "Theory and Practical remain separate. "
            "Unspecified records require manual verification. "
            "Check all values before ADSE entry."
        )
    }

    del SKIPPED_SUBJECTS[:]
    result["skipped_subjects"] = {}

    for semester in range(1, 9):

        folder = UPLOAD_ROOT / f"semester_{semester}"

        if not folder.exists():
            continue

        semester_records = []
        semester_ocr = {}

        images = sorted(
            path for path in folder.iterdir()
            if path.is_file()
            and path.suffix.lower() in IMAGE_EXTENSIONS
        )

        for image_path in images:

            try:
                raw_text, records = read_image(image_path, semester)

                semester_ocr[image_path.name] = raw_text

                semester_records.extend(records)

            except Exception as error:

                semester_ocr[image_path.name] = (
                    f"OCR ERROR: {error}"
                )

        # Remove exact duplicate records.
        unique_records = []
        seen = set()

        for record in semester_records:

            key = (
                record["subject"].lower(),
                record["category"],
                record["classes_held"],
                record["classes_attended"]
            )

            if key not in seen:
                seen.add(key)
                unique_records.append(record)

        # Combine Theory and Practical rows for the same subject.
        grouped_records = group_subject_records(unique_records)

        result["semesters"][str(semester)] = grouped_records
        found = {r["subject"].casefold() for r in grouped_records}
        skipped_here = {}

        for sem, name, reason in SKIPPED_SUBJECTS:
            if sem == semester and name.casefold() not in found:
                skipped_here[name] = reason

        result["skipped_subjects"][str(semester)] = [
            {"subject": name, "reason": reason}
            for name, reason in sorted(skipped_here.items())
        ]
        result["ocr_text"][str(semester)] = semester_ocr

    OUTPUT_FILE.write_text(
        json.dumps(result, indent=4, ensure_ascii=False),
        encoding="utf-8"
    )

    return OUTPUT_FILE


if __name__ == "__main__":

    output = extract_all_attendance()

    print("Attendance extraction completed.")
    print(f"Output: {output}")

    with output.open("r", encoding="utf-8") as file:
        data = json.load(file)

    for semester, records in data["semesters"].items():

        print(f"\nSemester {semester}: {len(records)} records")

        for record in records:
            print(f'  {record["subject"]} | ADSE category: {record["category"]}')
            if record["theory"]:
                print(
                    "    Theory:",
                    record["theory"]["classes_attended"],
                    "/",
                    record["theory"]["classes_held"]
                )
            if record["practical"]:
                print(
                    "    Practical:",
                    record["practical"]["classes_attended"],
                    "/",
                    record["practical"]["classes_held"]
                )
            if record["needs_review"]:
                print("    MANUAL REVIEW: conflicting or unspecified data")