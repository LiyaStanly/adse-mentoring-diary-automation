<div align="center">

# University Automation

### Your ADSE Mentoring Diary, simplified.

Automate attendance, academic marks and CIA data entry using Python, Playwright and OCR.

<br>

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-Automation-2EAD33?style=for-the-badge&logo=playwright&logoColor=white)
![OCR](https://img.shields.io/badge/Tesseract-OCR-orange?style=for-the-badge)
![Platform](https://img.shields.io/badge/Platform-Windows-blue?style=for-the-badge&logo=windows)

**One application. Four automated steps. Multiple semesters.**

</div>

---

## About the Project

University Automation is designed to reduce repetitive academic data entry in the ADSE Mentoring Portal.

It extracts information from:

- **ESPro screenshots** – Attendance records.
- **KnowledgePro** – Academic marks and CIA records.

Supports **1–8 semesters**, automatically detecting the available semesters.

## Quick Start

Run the entire application using a single command:

```bash
python main.py
```

### Application Menu

| Option | Action |
|:---:|---|
| `1` | Extract attendance from screenshots |
| `2` | Fill attendance in ADSE |
| `3` | Extract academic marks and CIA from KnowledgePro |
| `4` | Fill academic marks in ADSE |
| `0` | Exit |

<div align="center">

**Your data. Your review. Your final save.**

The automation fills the forms but never clicks Save or Submit.

</div>

---

## Installation

### Requirements

- Python 3.10 or newer
- Google Chrome
- Tesseract OCR (required only for attendance screenshot extraction)

### Step 1 — Install Python

Download [Python](https://www.python.org/downloads/).

Enable **Add python.exe to PATH** during installation.

### Step 2 — Install Chrome

Download [Google Chrome](https://www.google.com/chrome).

### Step 3 — Install Tesseract OCR

Open PowerShell:

```powershell
winget install --id UB-Mannheim.TesseractOCR
```

Alternatively, use the [Tesseract Windows installer](https://github.com/UB-Mannheim/tesseract/wiki).

Open a new terminal after installation.

### Step 4 — Install Dependencies

Open a terminal in the project directory:

```bash
python -m pip install -r requirements.txt
```

Missing dependencies can also be installed through the application's startup process.

### Step 5 — Run

```bash
python main.py
```

---

## Workflows

### 1. Attendance Automation

**Extract attendance — Option 1**

1. Select option `1`.
2. Open Attendance in ESPro.
3. Expand every subject and take screenshots.
4. Upload screenshots under the corresponding semester.
5. Repeat for all available semesters.
6. Click **Finish & Submit**.

**Fill attendance — Option 2**

1. Select option `2`.
2. Log in to ADSE in Chrome.
3. Press `ENTER` in the terminal.
4. Select a semester.
5. Review the automatically filled attendance.
6. Save it yourself in ADSE.
7. Continue with the next semester.

### 2. Academic Marks and CIA Automation

**Extract academic data — Option 3**

1. Select option `3`.
2. Log in to KnowledgePro, including CAPTCHA verification if required.
3. Press `ENTER` in the terminal.
4. Marks cards and CIA data for available semesters are collected automatically.

**Fill academic data — Option 4**

1. Select option `4`.
2. Log in to ADSE.
3. Press `ENTER` in the terminal.
4. Select the semesters:
   - `3` – Single semester
   - `3,4` – Multiple semesters
   - `A` – All available semesters
5. Review the filled values.
6. Click **Save Changes** yourself.
7. Press `ENTER` to continue.

### Subject Matching

- Subjects are matched by name against the existing ADSE subject list.
- Unreadable or unmatched subjects are left unchanged.
- Review the entries and manually fill anything missing.

---

## Technology Stack

| Technology | Usage |
|:---:|---|
| Python | Core application |
| Playwright | Browser automation |
| JSON | Data storage |
| Tesseract OCR | Screenshot text extraction |

---

## Privacy

Your credentials and academic data stay under your control.

- You log in manually.
- Passwords are never stored or requested by the tool.
- Data is stored locally on your computer.

**The following files and folders may contain private data:**

```text
browser_profile/
collected_data/
attendance_upload_frontend/uploads/
attendance_extracted.json
```

**Never upload or share these files and folders publicly.**

Delete them when you no longer need the stored data.

---

## Troubleshooting

| Issue | Solution |
|---|---|
| Tesseract not installed | Complete installation step 3 and reopen the terminal. |
| Chrome could not be started | Close Chrome windows opened by the tool. |
| Port 5000 busy | Set `ATTENDANCE_PORT=5001` and rerun `python main.py`. |
| Subject not filled | Check whether its name differs between KnowledgePro and ADSE. Fill it manually. |

---

<div align="center">

## Built to Make Student Life Easier

Less repetitive data entry. More time for learning, projects and things that matter.

**Feedback and contributions are welcome!**

</div>