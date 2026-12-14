
from pathlib import Path
from datetime import datetime
import subprocess
import sys
import os
import shutil

from flask import (
    Flask, render_template, request,
    redirect, url_for, flash, abort
)
from werkzeug.utils import secure_filename

from extract_attendance import extract_all_attendance


app = Flask(__name__)
app.secret_key = "attendance-upload-local-key"

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent

UPLOAD_ROOT = BASE_DIR / "uploads"

# Start every application run with a clean upload session.
if UPLOAD_ROOT.exists():
    shutil.rmtree(UPLOAD_ROOT)

UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)

# Remove previous extracted attendance data.
EXTRACTED_FILE = BASE_DIR / "attendance_extracted.json"

if EXTRACTED_FILE.exists():
    EXTRACTED_FILE.unlink()

ATTENDANCE_SCRIPT = (
    PROJECT_ROOT / "automation" / "fill_adse_attendance.py"
)

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
VALID_SEMESTERS = {str(i) for i in range(1, 9)}

# Keep track of the running attendance automation.
attendance_process = None

# When started from the main menu (main.py), extraction and ADSE filling are
# separate menu options, so the filler is NOT started automatically.
# Running this file on its own keeps the original behaviour.
AUTO_FILL = os.environ.get("ATTENDANCE_AUTO_FILL", "1") != "0"
PORT = int(os.environ.get("ATTENDANCE_PORT", "5000"))


def allowed_file(filename):
    return Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


def start_attendance_automation():
    global attendance_process

    if not ATTENDANCE_SCRIPT.exists():
        raise FileNotFoundError(
            f"Attendance script not found: {ATTENDANCE_SCRIPT}"
        )

    if (
        attendance_process is not None
        and attendance_process.poll() is None
    ):
        print("Attendance automation is already running.")
        return

    print("\nStarting ADSE attendance automation...")

    # Inherit the terminal input/output so the script can
    # ask the user which semester to fill.
    attendance_process = subprocess.Popen(
        [sys.executable, str(ATTENDANCE_SCRIPT)],
        cwd=str(PROJECT_ROOT)
    )

    print("Attendance automation started.")


@app.route("/", methods=["GET", "POST"])
def upload_attendance():

    if request.method == "POST":

        semester = request.form.get("semester", "").strip()
        confirmation = request.form.get(
            "semester_confirmation", ""
        ).strip()

        if semester not in VALID_SEMESTERS:
            flash("Please select a semester.")
            return redirect(url_for("upload_attendance"))

        if confirmation != semester:
            flash("Semester confirmation does not match.")
            return redirect(url_for("upload_attendance"))

        files = [
            f for f in request.files.getlist("screenshots")
            if f and f.filename and allowed_file(f.filename)
        ]

        if not files:
            flash("Please select supported image files.")
            return redirect(url_for("upload_attendance"))

        destination = UPLOAD_ROOT / f"semester_{semester}"
        destination.mkdir(parents=True, exist_ok=True)

        # Replace previous screenshots for this semester only.
        for old_file in destination.iterdir():
            if old_file.is_file() and allowed_file(old_file.name):
                old_file.unlink()

        batch = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        saved_count = 0

        for index, file in enumerate(files, start=1):
            original_name = secure_filename(file.filename)
            filename = f"{batch}_{index}_{original_name}"
            file.save(destination / filename)
            saved_count += 1

        try:
            # Extract attendance from uploaded screenshots.
            extract_all_attendance()

            flash(
                f"{saved_count} screenshot(s) uploaded and "
                f"attendance extracted for Semester {semester}."
            )

            if AUTO_FILL:
                # Automatically open ADSE and ask for semester
                # through the terminal.
                start_attendance_automation()
            else:
                flash(
                    "Upload more semesters if needed. When you are done, "
                    "click Finish, then choose option 2 in the terminal menu "
                    "to fill ADSE."
                )

        except Exception as error:
            flash(f"Upload or automation failed: {error}")
            print(f"\nERROR: {error}")

        return redirect(
            url_for("upload_attendance", semester=semester)
        )

    selected_semester = request.args.get("semester", "")

    if selected_semester not in VALID_SEMESTERS:
        selected_semester = ""

    uploaded_files = {}

    for semester in range(1, 9):
        folder = UPLOAD_ROOT / f"semester_{semester}"

        if not folder.exists():
            continue

        files = []

        for path in sorted(folder.iterdir()):
            if path.is_file() and allowed_file(path.name):
                files.append({
                    "name": path.name,
                    "size": round(path.stat().st_size / 1024, 1)
                })

        if files:
            uploaded_files[str(semester)] = files

    return render_template(
        "index.html",
        selected_semester=selected_semester,
        uploaded_files=uploaded_files,
        auto_fill=AUTO_FILL
    )


@app.route("/delete", methods=["POST"])
def delete_screenshot():

    semester = request.form.get("semester", "").strip()
    filename = request.form.get("filename", "").strip()

    if semester not in VALID_SEMESTERS:
        abort(400)

    if Path(filename).name != filename or not filename:
        abort(400)

    target = UPLOAD_ROOT / f"semester_{semester}" / filename

    if not target.is_file() or not allowed_file(filename):
        abort(404)

    target.unlink()

    flash(f"Deleted screenshot: {filename}")

    return redirect(
        url_for("upload_attendance", semester=semester)
    )


@app.route("/finish", methods=["POST"])
def finish_upload():

    response = app.make_response("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Upload Completed</title>
        <style>
            body {
                font-family: Arial;
                text-align: center;
                padding: 80px 20px;
                background: #f3f5f9;
            }
            .card {
                background: white;
                padding: 35px;
                border-radius: 12px;
                max-width: 450px;
                margin: auto;
            }
        </style>
    </head>
    <body>
        <div class="card">
            <h2>Attendance Upload Completed!</h2>
            <p>Your screenshots have been saved successfully.</p>
            <p>You can close this browser window and return to the terminal.</p>
        </div>
        <script>
            setTimeout(() => window.close(), 1500);
        </script>
    </body>
    </html>
    """)

    import threading
    threading.Timer(2.5, lambda: os._exit(0)).start()

    return response


if __name__ == "__main__":
    app.run(
        debug=False,
        use_reloader=False,
        port=PORT
    )
