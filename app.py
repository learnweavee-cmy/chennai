import csv
import io
import os
import re
import secrets
import smtplib
from datetime import date, datetime
from email.message import EmailMessage
from functools import wraps
from pathlib import Path
#from dotenv import load_dotenv

#load_dotenv()

import psycopg
from flask import (Flask, abort, flash, make_response, redirect, render_template,
                   request,  session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DATABASE_URL = os.environ.get("DATABASE_URL", "")
SCHEMA_PATH = BASE_DIR / "supabase_schema.sql"

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "change-this-development-secret-before-deployment"),
    MAX_CONTENT_LENGTH=1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
)

BATCHES = [
    ("AI", "Artificial Intelligence (AI)", "Explore AI concepts and practical generative AI tools."),
    ("ML", "Machine Learning (ML)", "Build foundations in the machine learning pathway."),
]
ELIGIBILITY = "B.Tech or B.Sc qualification; no prior coding experience required."
STATUSES = ["New", "Shortlisted", "Rejected", "Contacted"]
COUNSELLING = ["Completed", "Not Completed"]
GENDERS = ["Female", "Male", "Non-binary", "Prefer not to say"]
QUALIFICATIONS = ["B.Tech", "B.Sc"]
DATE_FORMAT = "%d/%b/%Y"  # 01/Jun/2026
STUDENT_FIELDS = ["center_name", "grow_batch_no", "aspirant_id", "full_name", "counselling_status",
                  "mobile", "skillfy_mobile", "email", "date_of_birth", "batch_start_date",
                  "gender", "qualification", "college_name"]

# Column headings exactly as in the CFRSI tracking sheet. The qualification heading appears twice there.
QUALIFICATION_HEADER = "Higher Qualification based on the pass certificate available at the time of the Batch Start Date"
CSV_HEADERS = [
    "Sl.No", "Center Name", "Batch No. As per the GROW Portal", "Aspirant ID", "Aspirant Name",
    "Counselling Completed/ Not Completed", "Aspirant Mobile Number",
    "Mobile number registered on the Skillfy App.", "Aspirant E-mail ID",
    "Please enter the Date of Birth exactly as mentioned in the aspirant's 10th Class Certificate. "
    "Before updating, verify the details against the certificate to ensure accuracy.\n\n"
    "The date format should be DD/MMM/YYYY (e.g., 01/Jun/2026).",
    "Age (Do not enter age here; age will be calculated automatically based on the Batch Start Date)",
    "Gender", QUALIFICATION_HEADER, QUALIFICATION_HEADER, "College Name",
]

class Row(dict):
    """Result row readable by column name or position."""
    def __getitem__(self, key):
        return list(self.values())[key] if isinstance(key, int) else super().__getitem__(key)

def row_factory(cursor):
    names = [c.name for c in cursor.description or []]
    return lambda values: Row(zip(names, values))

class Database:
    """One Postgres transaction: commits on success, rolls back on error, then closes."""
    def __enter__(self):
        if not DATABASE_URL:
            raise RuntimeError("Set DATABASE_URL to your Supabase connection string (see README).")
        # prepare_threshold=None keeps this compatible with the Supabase connection pooler.
        self.conn = psycopg.connect(DATABASE_URL, row_factory=row_factory, prepare_threshold=None)
        return self

    def __exit__(self, *exc):
        return self.conn.__exit__(*exc)

    def execute(self, sql, params=None):
        if params is not None:
            sql = sql.replace("?", "%s")
        return self.conn.execute(sql, params)

def db():
    return Database()

def init_db():
    with db() as con:
        con.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
        for code, name, description in BATCHES:
            con.execute("""INSERT INTO course_batches
                (code,name,description,eligibility) VALUES (?,?,?,?) ON CONFLICT (code) DO NOTHING""",
                (code, name, description, ELIGIBILITY))
        starter_books = [('Python Programming', 'Programming'), ('Introduction to Artificial Intelligence', 'AI'), ('Machine Learning with Python', 'Machine Learning'), ('Deep Learning Fundamentals', 'AI'), ('Data Science Handbook', 'Data Science'), ('Practical Statistics for Data Scientists', 'Data Science'), ('Hands-On Machine Learning', 'Machine Learning'), ('Natural Language Processing', 'AI'), ('Computer Vision Basics', 'AI'), ('Generative AI Fundamentals', 'AI'), ('Prompt Engineering Guide', 'Generative AI'), ('Large Language Models', 'Generative AI'), ('Python Crash Course', 'Programming'), ('Automate the Boring Stuff with Python', 'Programming'), ('Learning SQL', 'Database'), ('Database System Concepts', 'Database'), ('Flask Web Development', 'Web Development'), ('HTML and CSS: Design and Build Websites', 'Web Development'), ('JavaScript: The Definitive Guide', 'Web Development'), ('Bootstrap Web Design', 'Web Development'), ('Git and GitHub Essentials', 'Software Development'), ('Clean Code', 'Software Development'), ('The Pragmatic Programmer', 'Software Development'), ('Computer Networking: A Top-Down Approach', 'Networking'), ('Operating System Concepts', 'Computer Science'), ('Computer Organization and Design', 'Computer Science'), ('Algorithms Unlocked', 'Computer Science'), ('Introduction to Algorithms', 'Computer Science'), ('Data Structures and Algorithms in Python', 'Computer Science'), ('Cloud Computing Basics', 'Cloud'), ('AWS Cloud Practitioner Essentials', 'Cloud'), ('DevOps Handbook', 'DevOps'), ('Cybersecurity Essentials', 'Cybersecurity'), ('Web Application Security', 'Cybersecurity'), ('Internet of Things Fundamentals', 'Technology'), ('Robotics: A Very Short Introduction', 'Technology'), ('Mathematics for Machine Learning', 'Mathematics'), ('Linear Algebra and Learning from Data', 'Mathematics'), ('Calculus for Beginners', 'Mathematics'), ('Business Analytics', 'Business'), ('Design Thinking', 'Professional Skills'), ('Communication Skills for Engineers', 'Professional Skills'), ('Project Management Fundamentals', 'Professional Skills'), ('Agile Practice Guide', 'Professional Skills'), ('Critical Thinking', 'Professional Skills'), ('Entrepreneurship Essentials', 'Business'), ('Digital Marketing Fundamentals', 'Business'), ('Excel for Data Analysis', 'Data Science'), ('Power BI for Beginners', 'Data Science'), ('Ethics of Artificial Intelligence', 'AI Ethics')]
        if con.execute("SELECT COUNT(*) FROM books").fetchone()[0] == 0:
            now = datetime.now().isoformat(timespec="seconds")
            for index, (title, category) in enumerate(starter_books, 1):
                con.execute("""INSERT INTO books(book_code,title,category,total_copies,description,created_at)
                    VALUES(?,?,?,?,?,?)""",
                    (f"LIB-{index:03d}", title, category, 1,
                     "Starter catalogue entry. Administrators can edit title, author and copy count.", now))

        admin_user = os.environ.get("CFRSI_ADMIN_USER", "admin")
        admin_pass = os.environ.get("CFRSI_ADMIN_PASSWORD", "ChangeMe!2026")
        if not con.execute("SELECT 1 FROM admins WHERE username=?", (admin_user,)).fetchone():
            con.execute("INSERT INTO admins(username,password_hash,created_at) VALUES(?,?,?)",
                        (admin_user, generate_password_hash(admin_pass), datetime.now().isoformat(timespec="seconds")))

def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]

@app.context_processor
def inject_globals():
    return {"csrf_token": csrf_token, "current_year": datetime.now().year}

@app.before_request
def protect_posts():
    if request.method == "POST":
        token = request.form.get("_csrf", "")
        if not token or not secrets.compare_digest(token, session.get("_csrf", "")):
            abort(400, "Security token missing or invalid. Please refresh and try again.")

def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("admin_id"):
            flash("Please sign in as an administrator.", "warning")
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapped

def student_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("student_id"):
            flash("Please sign in to view your student dashboard.", "warning")
            return redirect(url_for("student_login"))
        return fn(*args, **kwargs)
    return wrapped

def send_confirmation(email, name, reg_id, batch):
    host = os.environ.get("SMTP_HOST")
    if not host:
        return False
    msg = EmailMessage()
    msg["Subject"] = f"CFRSI registration confirmation – {reg_id}"
    msg["From"] = os.environ.get("SMTP_FROM", "noreply@localhost")
    msg["To"] = email
    msg.set_content(
        f"Hello {name},\n\nYour CFRSI {batch} registration has been received.\n"
        f"Registration ID: {reg_id}\nApplication status: New\n\n"
        "This is an automated confirmation. CFRSI – Centre for Future Ready Skilling and Innovation."
    )
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587")), timeout=15) as server:
        server.starttls()
        user = os.environ.get("SMTP_USER")
        password = os.environ.get("SMTP_PASSWORD")
        if user:
            server.login(user, password or "")
        server.send_message(msg)
    return True

@app.route("/")
def home():
    return render_template("home.html", batches=BATCHES)

@app.route("/programs")
def programs():
    return render_template("programs.html", batches=BATCHES)

@app.route("/program/<code>")
def program_detail(code):
    batch = next((b for b in BATCHES if b[0] == code.upper()), None)
    if not batch:
        abort(404)
    return render_template("program_detail.html", batch=batch)

def parse_dob(text):
    try:
        return datetime.strptime(text, DATE_FORMAT).date()
    except ValueError:
        return None

def clean_mobile(text):
    """Return a 10-digit Indian mobile number, or None."""
    match = re.fullmatch(r"(?:\+?91|0)?([6-9][0-9]{9})", re.sub(r"[\s-]+", "", text))
    return match.group(1) if match else None

def age_on(born, day):
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def read_student(form):
    """Validate the registration fields."""
    data = {k: form.get(k, "").strip() for k in STUDENT_FIELDS}

    # These three fields have been removed from the registration form.
    removed_fields = ["center_name", "grow_batch_no", "aspirant_id"]

    # Keep the fields available for existing database columns,
    # but do not require them from the applicant.
    for field in removed_fields:
        data[field] = None

    required_fields = [
        field for field in STUDENT_FIELDS
        if field not in removed_fields
    ]

    if not all(data[field] for field in required_fields):
        return data, "Please complete all required fields."

    data["email"] = data["email"].lower()

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", data["email"]):
        return data, "Enter a valid email address."

    for key in ("mobile", "skillfy_mobile"):
        number = clean_mobile(data[key])
        if not number:
            return data, "Enter valid 10-digit mobile numbers."
        data[key] = number

    born = parse_dob(data["date_of_birth"])
    if not born:
        return data, "Enter the date of birth as DD/MMM/YYYY, for example 01/Jun/2004."

    try:
        start = date.fromisoformat(data["batch_start_date"])
    except ValueError:
        return data, "Choose a valid batch start date."

    if born >= date.today() or not 14 <= age_on(born, start) <= 80:
        return data, "Check the date of birth and batch start date."

    if (data["counselling_status"] not in COUNSELLING
            or data["gender"] not in GENDERS
            or data["qualification"] not in QUALIFICATIONS):
        return data, "Choose a valid option in each list."

    data["date_of_birth"], data["batch_start_date"] = born, start
    return data, None

@app.template_filter("dmy")
def dmy(value):
    return value.strftime(DATE_FORMAT) if value else ""

@app.template_filter("string_dates")
def string_dates(row):
    """Format stored dates the way the edit form inputs expect them."""
    return {**row, "date_of_birth": dmy(row["date_of_birth"]),
            "batch_start_date": row["batch_start_date"].isoformat()}

def register_page(status=200):
    return render_template("register.html", batches=BATCHES, form=request.form,
                           counselling=COUNSELLING, genders=GENDERS,
                           qualifications=QUALIFICATIONS), status

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return register_page()
    data, error = read_student(request.form)
    password = request.form.get("password", "")
    program = request.form.get("batch", "")
    if not error and len(password) < 8:
        error = "Dashboard password must be at least 8 characters."
    if not error and request.form.get("consent") != "on":
        error = "Please confirm the consent statement before submitting."
    if not error and program not in ["AI", "ML"]:
        error = "Choose a program."
    if error:
        flash(error, "danger")
        return register_page(400)
    reg_id = "CFRSI-" + datetime.now().strftime("%y%m") + "-" + secrets.token_hex(3).upper()
    now = datetime.now().isoformat(timespec="seconds")
    columns = STUDENT_FIELDS + ["password_hash", "created_at"]
    try:
        with db() as con:
            batch_id = con.execute("SELECT id FROM course_batches WHERE code=?", (program,)).fetchone()["id"]
            student_id = con.execute(
                f"INSERT INTO students ({','.join(columns)}) VALUES ({','.join('?' * len(columns))}) RETURNING id",
                [data[k] for k in STUDENT_FIELDS] + [generate_password_hash(password), now]).fetchone()["id"]
            registration_pk = con.execute("""INSERT INTO registrations
                (registration_id,student_id,batch_id,status,registered_at) VALUES(?,?,?,?,?) RETURNING id""",
                (reg_id, student_id, batch_id, "New", now)).fetchone()["id"]
            con.execute("INSERT INTO application_status(registration_id,status,changed_by,note,changed_at) VALUES(?,?,?,?,?)",
                        (registration_pk, "New", "System", "Registration submitted", now))
    except psycopg.IntegrityError:
        app.logger.exception("Registration database error")
        flash("Registration could not be completed. Please check your details or contact the administrator.", "danger")
        return register_page(409)
    try:
        email_sent = send_confirmation(data["email"], data["full_name"], reg_id, program)
    except Exception:
        email_sent = False
        app.logger.exception("Registration email could not be sent")
    return render_template("registration_success.html", reg_id=reg_id, email=data["email"], email_sent=email_sent)

@app.route("/student/login", methods=["GET","POST"])
def student_login():
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        password = request.form.get("password","")
        with db() as con:
            row = con.execute("SELECT * FROM students WHERE email=?", (email,)).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            session.clear()
            session["student_id"] = row["id"]
            return redirect(url_for("student_dashboard"))
        flash("Email or password is incorrect.", "danger")
    return render_template("student_login.html")

@app.route("/student/logout")
def student_logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("home"))

@app.route("/student")
@student_required
def student_dashboard():
    with db() as con:
        student = con.execute("""SELECT s.*,r.registration_id,r.status,r.registered_at,
            b.code batch_code,b.name batch_name FROM students s JOIN registrations r ON r.student_id=s.id
            JOIN course_batches b ON b.id=r.batch_id WHERE s.id=?""", (session["student_id"],)).fetchone()
        announcements = con.execute("""SELECT * FROM announcements WHERE audience IN ('all',?)
            ORDER BY id DESC LIMIT 10""", (student["batch_code"],)).fetchall()
    return render_template("student_dashboard.html", student=student, announcements=announcements)

@app.route("/student/profile", methods=["POST"])
@student_required
def student_profile():
    mobile = clean_mobile(request.form.get("mobile", ""))
    if not mobile:
        flash("Enter a valid 10-digit mobile number.", "danger")
        return redirect(url_for("student_dashboard"))
    try:
        with db() as con:
            con.execute("UPDATE students SET mobile=? WHERE id=?", (mobile, session["student_id"]))
        flash("Your mobile number was updated.", "success")
    except psycopg.IntegrityError:
        flash("That mobile number is already registered.", "danger")
    return redirect(url_for("student_dashboard"))

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username","").strip()
        password = request.form.get("password","")
        with db() as con:
            admin = con.execute("SELECT * FROM admins WHERE username=?", (username,)).fetchone()
        if admin and check_password_hash(admin["password_hash"],password):
            session.clear()
            session["admin_id"] = admin["id"]
            session["admin_username"] = admin["username"]
            return redirect(url_for("admin_dashboard"))
        flash("Invalid administrator credentials.", "danger")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.clear()
    flash("Administrator signed out.", "success")
    return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def admin_dashboard():
    search = request.args.get("q","").strip()
    batch = request.args.get("batch","")
    status = request.args.get("status","")
    where, params = [], []
    if search:
        where.append("(s.full_name ILIKE ? OR s.email ILIKE ? OR s.mobile ILIKE ? OR r.registration_id ILIKE ? OR s.aspirant_id ILIKE ?)")
        params += [f"%{search}%"]*5
    if batch in ["AI","ML"]:
        where.append("b.code=?"); params.append(batch)
    if status in STATUSES:
        where.append("r.status=?"); params.append(status)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    with db() as con:
        stats = {
            "total": con.execute("SELECT COUNT(*) FROM registrations").fetchone()[0],
            "AI": con.execute("SELECT COUNT(*) FROM registrations r JOIN course_batches b ON b.id=r.batch_id WHERE b.code='AI'").fetchone()[0],
            "ML": con.execute("SELECT COUNT(*) FROM registrations r JOIN course_batches b ON b.id=r.batch_id WHERE b.code='ML'").fetchone()[0],
            "New": con.execute("SELECT COUNT(*) FROM registrations WHERE status='New'").fetchone()[0],
            "Shortlisted": con.execute("SELECT COUNT(*) FROM registrations WHERE status='Shortlisted'").fetchone()[0],
            "Rejected": con.execute("SELECT COUNT(*) FROM registrations WHERE status='Rejected'").fetchone()[0],
            "Contacted": con.execute("SELECT COUNT(*) FROM registrations WHERE status='Contacted'").fetchone()[0],
        }
        rows = con.execute("""SELECT r.id,r.registration_id,r.status,r.registered_at,s.full_name,s.email,s.mobile,
            s.qualification,s.college_name,s.aspirant_id,b.code batch_code FROM registrations r JOIN students s ON s.id=r.student_id
            JOIN course_batches b ON b.id=r.batch_id""" + clause + " ORDER BY r.id DESC", params).fetchall()
    return render_template("admin_dashboard.html", stats=stats, rows=rows, q=search, selected_batch=batch, selected_status=status, statuses=STATUSES)

@app.route("/admin/student/<int:registration_pk>")
@admin_required
def admin_student_detail(registration_pk):
    with db() as con:
        student = con.execute("""SELECT s.*,r.id registration_pk,r.registration_id,r.status,r.registered_at,
            b.code batch_code,b.name batch_name FROM registrations r
            JOIN students s ON s.id=r.student_id JOIN course_batches b ON b.id=r.batch_id WHERE r.id=?""",
            (registration_pk,)).fetchone()
        history = con.execute("SELECT * FROM application_status WHERE registration_id=? ORDER BY id DESC",
                              (registration_pk,)).fetchall()
    if not student: abort(404)
    return render_template("admin_student_detail.html", student=student, history=history, statuses=STATUSES,
                           counselling=COUNSELLING, genders=GENDERS, qualifications=QUALIFICATIONS,
                           age=age_on(student["date_of_birth"], student["batch_start_date"]))

@app.route("/admin/student/<int:registration_pk>/update", methods=["POST"])
@admin_required
def admin_student_update(registration_pk):
    status = request.form.get("status","")
    if status not in STATUSES: abort(400)
    data, error = read_student(request.form)
    if error:
        flash(error, "danger")
        return redirect(url_for("admin_student_detail", registration_pk=registration_pk))
    try:
        with db() as con:
            row = con.execute("SELECT student_id,status FROM registrations WHERE id=?",(registration_pk,)).fetchone()
            if not row: abort(404)
            con.execute(f"UPDATE students SET {','.join(k + '=?' for k in STUDENT_FIELDS)} WHERE id=?",
                        [data[k] for k in STUDENT_FIELDS] + [row["student_id"]])
            con.execute("UPDATE registrations SET status=? WHERE id=?",(status,registration_pk))
            if status != row["status"]:
                con.execute("""INSERT INTO application_status(registration_id,status,changed_by,note,changed_at)
                    VALUES(?,?,?,?,?)""",(registration_pk,status,session["admin_username"],"Updated by administrator",datetime.now().isoformat(timespec="seconds")))
        flash("Student record updated.", "success")
    except psycopg.IntegrityError:
        flash("Aspirant ID, email or mobile number is already used by another student.", "danger")
    return redirect(url_for("admin_student_detail", registration_pk=registration_pk))

@app.route("/admin/student/<int:registration_pk>/delete", methods=["POST"])
@admin_required
def admin_student_delete(registration_pk):
    with db() as con:
        row = con.execute("SELECT student_id FROM registrations WHERE id=?",(registration_pk,)).fetchone()
        if not row: abort(404)
        # Removes the student too (registration and history cascade), so the details can be re-entered.
        con.execute("DELETE FROM students WHERE id=?",(row["student_id"],))
    flash("Registration deleted.", "success")
    return redirect(url_for("admin_dashboard"))

def csv_response(headers, rows, filename):
    def safe(value):  # stop spreadsheet apps running typed text as a formula
        return "'" + value if isinstance(value, str) and value.startswith(("=", "+", "-", "@")) else value
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(headers)
    writer.writerows([safe(v) for v in row] for row in rows)
    response = make_response("\ufeff" + out.getvalue())
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = f"attachment; filename={filename}"
    return response

@app.route("/admin/export.csv")
@admin_required
def admin_export():
    with db() as con:
        students = con.execute("""SELECT s.* FROM students s JOIN registrations r ON r.student_id=s.id
            ORDER BY r.id""").fetchall()
    rows = [[number, s["center_name"], s["grow_batch_no"], s["aspirant_id"], s["full_name"],
             s["counselling_status"], s["mobile"], s["skillfy_mobile"], s["email"],
             dmy(s["date_of_birth"]), age_on(s["date_of_birth"], s["batch_start_date"]), s["gender"],
             s["qualification"], s["qualification"], s["college_name"]]
            for number, s in enumerate(students, 1)]
    return csv_response(CSV_HEADERS, rows, "cfrsi-registrations.csv")

@app.route("/admin/announcements", methods=["GET","POST"])
@admin_required
def admin_announcements():
    if request.method == "POST":
        title = request.form.get("title","").strip()
        body = request.form.get("body","").strip()
        audience = request.form.get("audience","all")
        if title and body and audience in ["all","AI","ML"]:
            with db() as con:
                con.execute("INSERT INTO announcements(title,body,audience,created_at,created_by) VALUES(?,?,?,?,?)",
                            (title,body,audience,datetime.now().isoformat(timespec="seconds"),session["admin_username"]))
            flash("Announcement published.", "success")
        else:
            flash("Enter a title, message and valid audience.", "danger")
        return redirect(url_for("admin_announcements"))
    with db() as con:
        items = con.execute("SELECT * FROM announcements ORDER BY id DESC").fetchall()
    return render_template("admin_announcements.html", announcements=items)

@app.route("/admin/announcements/<int:item_id>/delete", methods=["POST"])
@admin_required
def delete_announcement(item_id):
    with db() as con: con.execute("DELETE FROM announcements WHERE id=?",(item_id,))
    flash("Announcement deleted.", "success")
    return redirect(url_for("admin_announcements"))


@app.route("/student/library")
@student_required
def student_library():
    query = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    where = ["b.active=1"]
    params = []
    if query:
        where.append("(b.title ILIKE ? OR b.author ILIKE ? OR b.book_code ILIKE ? OR b.category ILIKE ?)")
        params.extend([f"%{query}%"] * 4)
    if category:
        where.append("b.category=?")
        params.append(category)
    with db() as con:
        books = con.execute("""SELECT b.*,
            (b.total_copies - COALESCE((SELECT COUNT(*) FROM book_requests br
                WHERE br.book_id=b.id AND br.status='Issued'),0)) AS available_copies,
            EXISTS(SELECT 1 FROM book_requests mine WHERE mine.book_id=b.id
                AND mine.student_id=? AND mine.status IN ('Pending','Approved','Issued')) AS my_active_request
            FROM books b WHERE """ + " AND ".join(where) + " ORDER BY b.title", [session["student_id"], *params]).fetchall()
        categories = con.execute("SELECT DISTINCT category FROM books WHERE active=1 ORDER BY category").fetchall()
        mine = con.execute("""SELECT br.id,br.status,br.requested_at,br.reviewed_at,br.admin_note,
            b.book_code,b.title FROM book_requests br JOIN books b ON b.id=br.book_id
            WHERE br.student_id=? ORDER BY br.id DESC LIMIT 30""", (session["student_id"],)).fetchall()
    return render_template("student_library.html", books=books, requests=mine,
                           categories=categories, q=query, selected_category=category)

@app.route("/student/library/request/<int:book_id>", methods=["POST"])
@student_required
def student_book_request(book_id):
    note = request.form.get("request_note", "").strip()[:500]
    with db() as con:
        book = con.execute("SELECT id,title,active FROM books WHERE id=?", (book_id,)).fetchone()
        if not book or not book["active"]:
            abort(404)
        issued = con.execute("SELECT COUNT(*) FROM book_requests WHERE book_id=? AND status='Issued'",
                             (book_id,)).fetchone()[0]
        total = con.execute("SELECT total_copies FROM books WHERE id=?", (book_id,)).fetchone()[0]
        if issued >= total:
            flash("This book is currently unavailable. Please check the catalogue again later.", "warning")
            return redirect(url_for("student_library"))
        existing = con.execute("""SELECT id FROM book_requests WHERE student_id=? AND book_id=?
            AND status IN ('Pending','Approved','Issued')""", (session["student_id"], book_id)).fetchone()
        if existing:
            flash("You already have an active request for this book.", "info")
        else:
            con.execute("""INSERT INTO book_requests(student_id,book_id,request_note,status,requested_at)
                VALUES(?,?,?,'Pending',?)""",
                (session["student_id"], book_id, note, datetime.now().isoformat(timespec="seconds")))
            flash("Your request has been recorded. CFRSI staff will review it.", "success")
    return redirect(url_for("student_library"))

@app.route("/admin/library")
@admin_required
def admin_library():
    query = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    where, params = [], []
    if query:
        where.append("(b.title ILIKE ? OR b.book_code ILIKE ? OR s.full_name ILIKE ? OR s.email ILIKE ?)")
        params.extend([f"%{query}%"] * 4)
    if status in ["Pending","Approved","Rejected","Issued","Returned"]:
        where.append("br.status=?"); params.append(status)
    with db() as con:
        stats = {
            "titles": con.execute("SELECT COUNT(*) FROM books WHERE active=1").fetchone()[0],
            "copies": con.execute("SELECT COALESCE(SUM(total_copies),0) FROM books WHERE active=1").fetchone()[0],
            "issued": con.execute("SELECT COUNT(*) FROM book_requests WHERE status='Issued'").fetchone()[0],
            "pending": con.execute("SELECT COUNT(*) FROM book_requests WHERE status='Pending'").fetchone()[0],
        }
        books = con.execute("""SELECT b.*,
            (b.total_copies-COALESCE((SELECT COUNT(*) FROM book_requests x
                WHERE x.book_id=b.id AND x.status='Issued'),0)) available_copies
            FROM books b WHERE b.active=1 ORDER BY b.book_code""").fetchall()
        requests = con.execute("""SELECT br.*,b.book_code,b.title,s.full_name,s.email,s.mobile,
            r.registration_id FROM book_requests br JOIN books b ON b.id=br.book_id
            JOIN students s ON s.id=br.student_id LEFT JOIN registrations r ON r.student_id=s.id
            """ + ((" WHERE " + " AND ".join(where)) if where else "") + " ORDER BY br.id DESC", params).fetchall()
    return render_template("admin_library.html", stats=stats, books=books, requests=requests,
                           q=query, selected_status=status)

@app.route("/admin/library/book", methods=["POST"])
@admin_required
def admin_library_add_book():
    title = request.form.get("title", "").strip()
    author = request.form.get("author", "").strip()
    category = request.form.get("category", "General").strip() or "General"
    try:
        copies = int(request.form.get("total_copies", "1"))
        if not title or copies < 0 or copies > 10000:
            raise ValueError()
    except ValueError:
        flash("Enter a book title and a valid non-negative copy count.", "danger")
        return redirect(url_for("admin_library"))
    with db() as con:
        next_id = con.execute("SELECT COALESCE(MAX(id),0)+1 FROM books").fetchone()[0]
        code = f"LIB-{next_id:03d}"
        con.execute("""INSERT INTO books(book_code,title,author,category,total_copies,description,created_at)
            VALUES(?,?,?,?,?,?,?)""", (code,title,author,category,copies,
            request.form.get("description","").strip()[:1000],datetime.now().isoformat(timespec="seconds")))
    flash(f"Book added with catalogue code {code}.", "success")
    return redirect(url_for("admin_library"))

@app.route("/admin/library/book/<int:book_id>/update", methods=["POST"])
@admin_required
def admin_library_update_book(book_id):
    title = request.form.get("title","").strip()
    author = request.form.get("author","").strip()
    category = request.form.get("category","General").strip() or "General"
    try:
        copies = int(request.form.get("total_copies",""))
        if not title or copies < 0 or copies > 10000:
            raise ValueError()
    except ValueError:
        flash("Enter a valid title and non-negative copy count.", "danger")
        return redirect(url_for("admin_library"))
    with db() as con:
        issued = con.execute("SELECT COUNT(*) FROM book_requests WHERE book_id=? AND status='Issued'",(book_id,)).fetchone()[0]
        if copies < issued:
            flash(f"Cannot set total copies below the {issued} currently issued copies.", "danger")
            return redirect(url_for("admin_library"))
        con.execute("UPDATE books SET title=?,author=?,category=?,total_copies=?,description=? WHERE id=?",
                    (title,author,category,copies,request.form.get("description","").strip()[:1000],book_id))
    flash("Book details updated.", "success")
    return redirect(url_for("admin_library"))

@app.route("/admin/library/request/<int:request_id>/status", methods=["POST"])
@admin_required
def admin_library_request_status(request_id):
    new_status = request.form.get("status","")
    if new_status not in ["Approved","Rejected","Issued","Returned"]:
        abort(400)
    with db() as con:
        req = con.execute("""SELECT br.*,b.title,b.total_copies FROM book_requests br
            JOIN books b ON b.id=br.book_id WHERE br.id=? FOR UPDATE""", (request_id,)).fetchone()
        if not req: abort(404)
        if new_status == "Issued":
            if req["status"] not in ["Pending","Approved"]:
                flash("Only pending or approved requests can be issued.", "warning")
                return redirect(url_for("admin_library"))
            issued = con.execute("SELECT COUNT(*) FROM book_requests WHERE book_id=? AND status='Issued'",
                                 (req["book_id"],)).fetchone()[0]
            if issued >= req["total_copies"]:
                flash("No copies are currently available. The request was not issued.", "danger")
                return redirect(url_for("admin_library"))
        elif new_status == "Returned" and req["status"] != "Issued":
            flash("Only an issued book can be marked as returned.", "danger")
            return redirect(url_for("admin_library"))
        elif new_status in ["Approved","Rejected"] and req["status"] != "Pending":
            flash("Only pending requests can be approved or rejected.", "warning")
            return redirect(url_for("admin_library"))
        con.execute("""UPDATE book_requests SET status=?,reviewed_at=?,reviewed_by=?,admin_note=?
            WHERE id=?""", (new_status,datetime.now().isoformat(timespec="seconds"),session["admin_id"],
            request.form.get("admin_note","").strip()[:500],request_id))
    flash(f"Book request marked {new_status.lower()}.", "success")
    return redirect(url_for("admin_library"))

@app.route("/admin/library/export.csv")
@admin_required
def admin_library_export():
    with db() as con:
        rows = con.execute("""SELECT br.id,b.book_code,b.title,s.full_name,s.email,s.mobile,
            r.registration_id,br.status,br.requested_at,br.reviewed_at,br.admin_note
            FROM book_requests br JOIN books b ON b.id=br.book_id JOIN students s ON s.id=br.student_id
            LEFT JOIN registrations r ON r.student_id=s.id ORDER BY br.id DESC""").fetchall()
    return csv_response(["Request ID","Book code","Book title","Student","Email","Mobile","Registration ID","Status","Requested at","Reviewed at","Admin note"],
                        [row.values() for row in rows], "cfrsi-library-requests.csv")


@app.errorhandler(413)
def too_large(_):
    return render_template("error.html", code=413, message="The uploaded file is too large."), 413

@app.errorhandler(400)
def bad_request(error):
    return render_template("error.html", code=400, message=getattr(error,"description","The request could not be processed.")), 400

@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="The page or record you requested could not be found."), 404

init_db()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST","127.0.0.1"), port=int(os.environ.get("PORT","5000")),
            debug=os.environ.get("FLASK_DEBUG","0") == "1")
