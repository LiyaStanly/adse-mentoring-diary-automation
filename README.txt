# University Automation

An automation tool for filling your ADSE Mentoring Portal with attendance, academic marks, and CIA data from ESPro screenshots and KnowledgePro.

Supports **any number of semesters (1–8)**. Available semesters are detected automatically.

## Run the Project

You only need to run one command from the project root directory:

```bash
python main.py
```

The main menu provides:

1. Extract attendance from screenshots
2. Fill attendance in ADSE
3. Extract academic marks and CIA data from KnowledgePro
4. Fill academic marks in ADSE
0. Exit

**Final save is always yours:** The tool fills the forms but never clicks Save or Submit. Review the values in Chrome and save them yourself.

## One-Time Setup

### 1. Install Python

Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/).

Tick **Add python.exe to PATH** during installation.

### 2. Install Google Chrome

Download and install [Google Chrome](https://www.google.com/chrome).

### 3. Install Tesseract OCR

Required only for option 1 (reading attendance screenshots).

Open Windows PowerShell and run:

```powershell
winget install --id UB-Mannheim.TesseractOCR
```

Alternatively, download it from the [Tesseract OCR Windows installer page](https://github.com/UB-Mannheim/tesseract/wiki).

Open a new terminal after installation.

### 4. Run the Project

Open a terminal in the project folder and execute:

```bash
python main.py
```

If required Python packages are missing, `main.py` offers to install them automatically.

Manual installation:

```bash
python -m pip install -r requirements.txt
```

## How to Use

### Attendance (Options 1 and 2)

**Option 1 – Extract attendance**

1. Choose option 1. A page opens in your browser.
2. In ESPro, open Attendance for a semester.
3. Expand every subject and take screenshots.
4. Upload the screenshots under the corresponding semester.
5. Repeat for every semester you have.
6. Click **Finish & Submit**.

**Option 2 – Fill attendance in ADSE**

1. Choose option 2. Chrome opens ADSE.
2. Log in and press ENTER in the terminal.
3. Select a semester from the menu.
4. The attendance form is filled.
5. Review the values and click Save in ADSE yourself.
6. Press ENTER and select the next semester.

### Academic Marks and CIA (Options 3 and 4)

**Option 3 – Extract marks and CIA**

1. Choose option 3. Chrome opens KnowledgePro.
2. Log in yourself, including CAPTCHA verification if required.
3. Press ENTER in the terminal.
4. Marks cards and CIA marks for all available semesters are collected automatically.

**Option 4 – Fill academic marks in ADSE**

1. Choose option 4. Chrome opens ADSE.
2. Log in and press ENTER.
3. Enter a semester number (e.g. `3`), multiple semesters (e.g. `3,4`), or `A` for all.
4. Review the filled values.
5. Click **Save Changes** in ADSE yourself.
6. Press ENTER to continue to the next semester.

### Subject Matching

Subjects are matched by name against the subjects already listed in ADSE.

Anything that cannot be read or matched is left unchanged. Please review the entries and manually fill any missing values.

## Privacy

- You log in yourself. Your password is never stored or requested by the tool.
- Your data stays on your computer.
- The following folders and files may contain private data:

```text
browser_profile/
collected_data/
attendance_upload_frontend/uploads/
attendance_extracted.json
```

**Do not share or upload these folders or files.** Delete them when you are done if you no longer need the stored data.

## Troubleshooting

| Problem | Solution |
|---|---|
| Tesseract not installed | Complete setup step 3 and open a new terminal. |
| Chrome could not be started | Close Chrome windows opened by this tool and try again. |
| Port 5000 busy | Set `ATTENDANCE_PORT=5001` and run `python main.py` again. |
| A subject is not filled | Its name may differ between KnowledgePro and ADSE. Fill that subject manually. |

## Tech Stack

- Python
- Playwright
- JSON
- Tesseract OCR