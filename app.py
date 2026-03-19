import os
import re
import requests
import tempfile
import subprocess
import sys
from functools import wraps
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, jsonify
)
import openpyxl
from models import db, Member, DOMAINS, DAYS, TIME_SLOTS, default_timetable
from ocr_parser import parse_timetable

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)
app.secret_key = "mdc_leisure_secret_2024"

app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{os.path.join(BASE_DIR, 'site.db')}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

ADMIN_USERNAME = "nitish"
ADMIN_PASSWORD = "boss"

db.init_app(app)


# ─── Helpers ─────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("admin_logged_in"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def download_drive_image(link):
    match = re.search(r"/file/d/([a-zA-Z0-9_-]+)", link)
    if not match:
        return None

    file_id = match.group(1)
    url = f"https://drive.google.com/uc?export=download&id={file_id}"

    try:
        res = requests.get(url)
        fd, path = tempfile.mkstemp(suffix=".png")
        with os.fdopen(fd, "wb") as f:
            f.write(res.content)
        return path
    except:
        return None


# ─── Auth ─────────────────────────────────────────
@app.route("/")
def index():
    return redirect(url_for("dashboard") if session.get("admin_logged_in") else "login")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_logged_in"):
        return redirect(url_for("dashboard"))

    error = None
    if request.method == "POST":
        if request.form["username"] == ADMIN_USERNAME and request.form["password"] == ADMIN_PASSWORD:
            session["admin_logged_in"] = True
            return redirect(url_for("dashboard"))
        error = "Invalid credentials."

    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ─── Dashboard ─────────────────────────────────────────
@app.route("/dashboard")
@login_required
def dashboard():
    total = Member.query.count()

    domain_stats = {}
    domain_members = {}

    for domain in DOMAINS:
        members = Member.query.filter_by(domain=domain).order_by(Member.name).all()
        domain_stats[domain] = len(members)
        domain_members[domain] = [
            {"name": m.name, "position": m.position}
            for m in members
        ]

    all_members = Member.query.order_by(Member.domain, Member.name).all()

    return render_template(
        "dashboard.html",
        total=total,
        domain_stats=domain_stats,
        domain_members=domain_members,
        domains=DOMAINS,
        members=all_members
    )


# ─── Members ─────────────────────────────────────────
@app.route("/members")
@login_required
def members():
    members = Member.query.all()
    return render_template("members.html", members=members, domains=DOMAINS)


@app.route("/member/<int:member_id>/edit", methods=["GET", "POST"])
@login_required
def edit_member(member_id):
    member = Member.query.get_or_404(member_id)

    if request.method == "POST":
        member.name = request.form.get("name")
        member.reg_no = request.form.get("reg_no")
        member.email = request.form.get("email")
        member.phone = request.form.get("phone")
        member.domain = request.form.get("domain")
        member.position = request.form.get("position")

        db.session.commit()
        flash("Updated successfully!", "success")
        return redirect(url_for("members"))

    return render_template("edit_member.html", member=member, domains=DOMAINS)
@login_required
def add_member():
    if request.method == "POST":
        member = Member(
            name=request.form["name"],
            reg_no=request.form["reg_no"],
            email=request.form["email"],
            phone=request.form["phone"],
            domain=request.form["domain"],
            position=request.form["position"],
        )
        member.timetable = default_timetable()

        db.session.add(member)
        db.session.commit()

        flash("Member added!", "success")
        return redirect(url_for("members"))

    return render_template("add_member.html", domains=DOMAINS)


@app.route("/member/<int:member_id>/delete", methods=["POST"])
@login_required
def delete_member(member_id):
    member = Member.query.get_or_404(member_id)
    db.session.delete(member)
    db.session.commit()
    flash("Member deleted!", "success")
    return redirect(url_for("members"))


# ─── Excel + OCR ─────────────────────────────────────────
EXCEL_FILE = os.path.join(BASE_DIR, "members.xlsx")


@app.before_request
def sync_excel():
    if not os.path.exists(EXCEL_FILE):
        return

    wb = openpyxl.load_workbook(EXCEL_FILE)
    ws = wb.active

    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or not row[1]:
            continue

        reg_no = str(row[1])
        exists = Member.query.filter_by(reg_no=reg_no).first()
        if exists:
            continue

        drive_link = row[6] if len(row) > 6 else None

        member = Member(
            name=row[0],
            reg_no=reg_no,
            email=row[2],
            phone=row[3],
            domain=row[4],
            position=row[5],
            timetable_drive_link=drive_link
        )

        member.timetable = default_timetable()

        member.timetable["Monday"][TIME_SLOTS[0]] = "Occupied"
        member.timetable["Monday"][TIME_SLOTS[1]] = "Free"
        member.timetable["Monday"][TIME_SLOTS[2]] = "Free"

        if drive_link:
            path = download_drive_image(drive_link)
            if path:
                member.timetable = parse_timetable(path)
                os.remove(path)

        db.session.add(member)

    db.session.commit()


# ─── Finder ─────────────────────────────────────────
@app.route("/finder")
@login_required
def finder():
    return render_template("finder.html", domains=DOMAINS, days=DAYS)


@app.route("/api/find_slots", methods=["POST"])
@login_required
def find_slots():
    data = request.get_json()
    group = data.get("group", "all")
    day = data.get("day", "Monday")

    if group == "all":
        members = Member.query.all()
    else:
        members = Member.query.filter_by(domain=group).all()

    if not members:
        return jsonify({"message": "No members found"})

    total = len(members)
    slot_map = {}

    for slot in TIME_SLOTS:
        free_members = []

        for m in members:
            timetable = m.timetable or {}
            status = timetable.get(day, {}).get(slot, "Free")

            if status == "Free":
                free_members.append(m.name)

        slot_map[slot] = free_members

    # 🔥 Find best slot
    best_slot = max(slot_map, key=lambda s: len(slot_map[s]))
    best_count = len(slot_map[best_slot])

    return jsonify({
        "total_members": total,
        "best_slot": best_slot,
        "best_count": best_count,
        "free_members": slot_map[best_slot],
        "all_slots": slot_map
    })
    data = request.get_json()
    day = data.get("day", "Monday")

    members = Member.query.all()

    result = {}
    for slot in TIME_SLOTS:
        free = []
        for m in members:
            if m.timetable.get(day, {}).get(slot, "Free") == "Free":
                free.append(m.name)
        result[slot] = free

    return jsonify(result)

@app.route("/open_excel")
@login_required
def open_excel():
    if not os.path.exists(EXCEL_FILE):
        flash("Excel file not found.", "error")
        return redirect(url_for("members"))

    try:
        if sys.platform == "win32":
            os.startfile(EXCEL_FILE)
        elif sys.platform == "darwin":
            subprocess.call(["open", EXCEL_FILE])
        else:
            subprocess.call(["xdg-open", EXCEL_FILE])
    except Exception as e:
        flash(str(e), "error")

    return redirect(url_for("members"))

@app.route("/member/<int:member_id>/timetable")
@login_required
def member_timetable(member_id):
    member = Member.query.get_or_404(member_id)

    return render_template(
        "edit_timetable.html",
        member=member,
        timetable=member.timetable,
        days=DAYS,
        slots=TIME_SLOTS
    )


@app.route("/member/<int:member_id>/save_timetable", methods=["POST"])
@login_required
def save_timetable(member_id):
    member = Member.query.get_or_404(member_id)

    data = request.get_json()
    if not data or "timetable" not in data:
        return jsonify({"success": False})

    member.timetable = data["timetable"]
    db.session.commit()

    return jsonify({"success": True})


# ─── Run ─────────────────────────────────────────
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)