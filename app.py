
from flask import Flask, render_template, request, redirect, url_for, flash
import sqlite3
import datetime
import face_recognition
import cv2
import os
import numpy as np
from PIL import Image

app = Flask(__name__)
app.secret_key = "secret123"

DB = "attendance.db"
KNOWN_FACES_DIR = "known_faces"

# ---------------- DATABASE INIT ----------------
def init_db():
    conn = sqlite3.connect("attendance.db")
    c = conn.cursor()

    # Students
    c.execute("""CREATE TABLE IF NOT EXISTS students(
                    reg_no TEXT PRIMARY KEY,
                    name TEXT,
                    dob TEXT
                )""")

    # Staff
    c.execute("""CREATE TABLE IF NOT EXISTS staff(
                    staff_no TEXT PRIMARY KEY,
                    name TEXT,
                    password TEXT
                )""")

    # NEXT LEVEL TABLE 🔥
    c.execute("""CREATE TABLE IF NOT EXISTS attendance_logs(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    reg_no TEXT,
                    name TEXT,
                    date TEXT
                )""")

    # Sessions table — tracks every day attendance was TAKEN by staff
    # This is the real "total working days" denominator for percentage
    c.execute("""CREATE TABLE IF NOT EXISTS attendance_sessions(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT UNIQUE
                )""")

    conn.commit()
    conn.close()

init_db()

@app.route("/")
def home():
    return render_template("index.html")


# ================= STUDENT =================
@app.route("/student_register", methods=["GET", "POST"])
def student_register():
    if request.method == "POST":
        reg_no = request.form["reg_no"]
        name = request.form["name"]
        dob = request.form["dob"]

        conn = sqlite3.connect("attendance.db")
        c = conn.cursor()
        try:
            c.execute(
                "INSERT INTO students (reg_no, name, dob) VALUES (?, ?, ?)",
                (reg_no, name, dob)
            )
            conn.commit()
            flash("Student Registered Successfully!", "success")
            return redirect(url_for("student_login"))
        except:
            flash("Register Number already exists", "error")
            return redirect(url_for("student_register"))
        finally:
            conn.close()
    return render_template("student_register.html")


@app.route("/student_login", methods=["GET", "POST"])
def student_login():
    if request.method == "POST":
        reg_no = request.form["reg_no"]
        dob = request.form["dob"]
        conn = sqlite3.connect("attendance.db")
        c = conn.cursor()
        c.execute(
            "SELECT * FROM students WHERE reg_no=? AND dob=?",
            (reg_no, dob)
        )
        student = c.fetchone()
        conn.close()
        if student:
            return redirect(url_for("student_dashboard", reg_no=reg_no))
        else:
            flash("Incorrect login", "error")
            return redirect(url_for("student_login"))
    return render_template("student_login.html")


@app.route("/student_dashboard/<reg_no>")
def student_dashboard(reg_no):

    conn = sqlite3.connect("attendance.db")
    c = conn.cursor()

    # attendance percentage
    # present = days this specific student attended
    c.execute("SELECT COUNT(*) FROM attendance_logs WHERE reg_no=?", (reg_no,))
    present = c.fetchone()[0]

    # total_days = how many days staff actually TOOK attendance (real working days)
    # Using attendance_sessions table — recorded each time staff clicks "Start Attendance"
    c.execute("SELECT COUNT(*) FROM attendance_sessions")
    total_days = c.fetchone()[0]

    # Fallback: if no sessions recorded yet, use distinct dates from logs
    if total_days == 0:
        c.execute("SELECT COUNT(DISTINCT date) FROM attendance_logs")
        total_days = c.fetchone()[0]

    percentage = round((present / total_days) * 100, 2) if total_days > 0 else 0
    percentage = min(percentage, 100.0)  # safety cap

    c.execute("SELECT name FROM students WHERE reg_no=?", (reg_no,))
    name = c.fetchone()[0]

    conn.close()

    return render_template(
        "student_dashboard.html",
        name=name,
        reg_no=reg_no,
        percentage=percentage,
        attendance=f"{percentage}%"
    )


# ================= STAFF =================
@app.route("/staff_login", methods=["GET", "POST"])
def staff_login():
    if request.method == "POST":
        staff_no = request.form["staff_no"]
        password = request.form["password"]
        conn = sqlite3.connect("attendance.db")
        c = conn.cursor()
        c.execute(
            "SELECT * FROM staff WHERE staff_no=? AND password=?",
            (staff_no, password)
        )
        staff = c.fetchone()
        conn.close()
        if staff:
            return redirect(url_for("staff_dashboard", staff_no=staff_no))
        else:
            flash("Incorrect login", "error")
            return redirect(url_for("staff_login"))
    return render_template("staff_login.html")


@app.route("/staff_dashboard/<staff_no>")
def staff_dashboard(staff_no):
    return render_template("staff_dashboard.html", staff_no=staff_no)



@app.route("/staff_register", methods=["GET","POST"])
def staff_register():

    if request.method == "POST":
        staff_no = request.form["staff_no"]
        name = request.form["name"]
        password = request.form["password"]

        conn = sqlite3.connect("attendance.db")
        c = conn.cursor()

        try:
            c.execute(
                "INSERT INTO staff (staff_no, name, password) VALUES (?, ?, ?)",
                (staff_no, name, password)
            )
            conn.commit()
            flash("Staff Registered Successfully", "success")
            return redirect(url_for("staff_login"))

        except:
            flash("Staff already exists", "error")
            return redirect(url_for("staff_register"))

        finally:
            conn.close()

    return render_template("staff_register.html")

# ================= FACE =================
def load_known_faces():
    encodings = []
    names = []

    for file in os.listdir(KNOWN_FACES_DIR):
        if file.lower().endswith((".jpg", ".jpeg", ".png")):
            path = os.path.join(KNOWN_FACES_DIR, file)
            img = Image.open(path).convert("RGB")
            img_np = np.array(img, dtype=np.uint8)
            face_encs = face_recognition.face_encodings(img_np)

            if face_encs:
                encodings.append(face_encs[0])
                names.append(os.path.splitext(file)[0])

    return encodings, names


def mark_attendance(reg_no):

    conn = sqlite3.connect("attendance.db")
    c = conn.cursor()

    today = datetime.date.today().strftime("%Y-%m-%d")

    # get student name
    c.execute("SELECT name FROM students WHERE reg_no=?", (reg_no,))
    row = c.fetchone()

    if row is None:
        print("Student not found in DB ❌")
        conn.close()
        return

    student_name = row[0]

    # prevent duplicate attendance
    c.execute(
        "SELECT * FROM attendance_logs WHERE reg_no=? AND date=?",
        (reg_no, today)
    )

    if c.fetchone() is None:
        c.execute(
            "INSERT INTO attendance_logs (reg_no, name, date) VALUES (?, ?, ?)",
            (reg_no, student_name, today)
        )
        print("Attendance Saved ✅")

    conn.commit()
    conn.close()


@app.route("/start_attendance")
def start_attendance():

    # Record today as a working day / attendance session
    conn = sqlite3.connect("attendance.db")
    c = conn.cursor()
    today = datetime.date.today().strftime("%Y-%m-%d")
    c.execute("INSERT OR IGNORE INTO attendance_sessions (date) VALUES (?)", (today,))
    conn.commit()
    conn.close()

    known_encodings, known_names = load_known_faces()
    marked = set()

    cap = cv2.VideoCapture(0)

    while True:

        ret, frame = cap.read()
        if not ret:
            break

        small_frame = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)
        rgb_small = cv2.cvtColor(small_frame, cv2.COLOR_BGR2RGB)

        face_locations = face_recognition.face_locations(rgb_small)
        face_encodings = face_recognition.face_encodings(rgb_small, face_locations)

        for (top, right, bottom, left), enc in zip(face_locations, face_encodings):

            face_distances = face_recognition.face_distance(known_encodings, enc)

            if len(face_distances) == 0:
                continue

            best_match_index = np.argmin(face_distances)

            if face_distances[best_match_index] < 0.5:

                name = known_names[best_match_index]

                # scale back
                top *= 4
                right *= 4
                bottom *= 4
                left *= 4

                # GREEN BOX 🔥
                cv2.rectangle(frame, (left, top), (right, bottom), (0,255,0), 3)
                cv2.rectangle(frame, (left, bottom-35), (right, bottom), (0,255,0), cv2.FILLED)

                cv2.putText(frame, name, (left+6, bottom-6),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255,255,255), 2)

                if name not in marked:
                    mark_attendance(name)
                    marked.add(name)

        cv2.imshow("Press Q to Exit", frame)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()

    return redirect(url_for("staff_dashboard", staff_no="STAFF01"))



# ================= REPORTS 🔥 =================

@app.route("/today_record")
def today_record():
    today = datetime.date.today().strftime("%Y-%m-%d")

    conn = sqlite3.connect("attendance.db")
    c = conn.cursor()

    c.execute("SELECT name FROM attendance_logs WHERE date=?", (today,))
    data = c.fetchall()

    conn.close()

    return render_template("today_record.html", data=data, today=today)


@app.route("/weekly_report")
def weekly_report():

    week_ago = datetime.date.today() - datetime.timedelta(days=7)

    conn = sqlite3.connect("attendance.db")
    c = conn.cursor()

    c.execute("""
        SELECT name, COUNT(date) 
        FROM attendance_logs
        WHERE date >= ?
        GROUP BY reg_no
    """, (week_ago.strftime("%Y-%m-%d"),))

    report = c.fetchall()
    conn.close()

    return render_template("weekly_report.html", report=report)


@app.route("/monthly_report")
def monthly_report():

    month_ago = datetime.date.today() - datetime.timedelta(days=30)

    conn = sqlite3.connect("attendance.db")
    c = conn.cursor()

    c.execute("""
        SELECT name, COUNT(date) 
        FROM attendance_logs
        WHERE date >= ?
        GROUP BY reg_no
    """, (month_ago.strftime("%Y-%m-%d"),))

    report = c.fetchall()
    conn.close()

    return render_template("monthly_report.html", report=report)


if __name__ == "__main__":
    app.run(debug=True)