import os
from datetime import datetime
from collections import defaultdict

from flask import (
    Flask, render_template,
    request, redirect, session,
    jsonify, flash, send_file
)

from flask_wtf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from flask_socketio import SocketIO, emit, join_room

from app.database import init_db, get_connection
from app.prediction_engine import (
    predict_heart,
    predict_diabetes,
    heart_features,
    diabetes_features
)

from functools import wraps

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            return redirect("/login")
        return f(*args, **kwargs)
    return decorated_function


def role_required(role):
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if session.get("role") != role:
                flash("Unauthorized access", "danger")
                return redirect("/login")
            return f(*args, **kwargs)
        return wrapped
    return decorator

from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch


# =============================
# OPTIONAL AI SERVICE
# =============================
try:
    from app.services.chatgpt_service import ask_health_ai
except:
    ask_health_ai = None


# =============================
# APP CONFIG
# =============================

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPORTS_DIR = os.path.join(BASE_DIR, "reports")
os.makedirs(REPORTS_DIR, exist_ok=True)

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "templates"),
    static_folder=os.path.join(BASE_DIR, "static")
)

app.secret_key = os.environ.get("SECRET_KEY", "super-secret-key")

csrf = CSRFProtect(app)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

init_db()


# =============================
# ROLE CHECK
# =============================

def require_role(role):
    return session.get("role") == role


# =============================
# HELPER FUNCTIONS
# =============================

def collect_form_data(features):
    data = {}
    for f in features:
        value = request.form.get(f)
        if not value:
            return None, f"Missing value for {f}"
        data[f] = value
    return data, None


def save_prediction(result):
    if not result or "error" in result:
        return None

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO predictions
        (user_id, disease, probability, risk, health_index, confidence)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        session["user_id"],
        result["disease"],
        result["probability_percent"],
        result["risk"],
        result["health_index"],
        result["confidence"]
    ))

    prediction_id = cursor.lastrowid
    conn.commit()
    conn.close()

    return prediction_id


def auto_assign_doctor(prediction_id, specialization):
    conn = get_connection()
    cursor = conn.cursor()

    # Select doctor with lowest active cases
    cursor.execute("""
        SELECT u.id,
               COUNT(p.id) as case_count
        FROM users u
        LEFT JOIN predictions p
        ON u.id = p.doctor_assigned
        AND p.status IN ('Assigned', 'In Progress')
        WHERE u.role='doctor'
        AND u.specialization=?
        GROUP BY u.id
        ORDER BY case_count ASC
        LIMIT 1
    """, (specialization,))

    doctor = cursor.fetchone()

    if doctor:
        cursor.execute("""
            UPDATE predictions
            SET doctor_assigned=?, status='Assigned'
            WHERE id=?
        """, (doctor["id"], prediction_id))

        conn.commit()

    conn.close()


# =============================
# HOME
# =============================

@app.route("/")
def home():
    return render_template("landing.html")


# =============================
# AUTH
# =============================

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        conn = get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("""
                INSERT INTO users (name, email, password, role)
                VALUES (?, ?, ?, 'patient')
            """, (
                request.form["name"],
                request.form["email"],
                generate_password_hash(request.form["password"])
            ))
            conn.commit()
        except:
            flash("User already exists", "danger")
            conn.close()
            return render_template("register.html")

        conn.close()
        flash("Registration successful", "success")
        return redirect("/login")

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE email=?", (request.form["email"],))
        user = cursor.fetchone()
        conn.close()

        if user and check_password_hash(user["password"], request.form["password"]):
            session["user_id"] = user["id"]
            session["role"] = user["role"]
            session["name"] = user["name"]
            return redirect(f"/{user['role']}")

        flash("Invalid credentials", "danger")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# =============================
# PATIENT DASHBOARD
# =============================

@app.route("/patient")
@login_required
@role_required("patient")
def patient_dashboard():

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT * FROM predictions
        WHERE user_id=?
        ORDER BY created_at DESC
    """, (session["user_id"],))
    history = cursor.fetchall()

    temp_result = history[0] if history else None

    assigned_doctor = None
    appointment_status = "none"

    if temp_result and temp_result["doctor_assigned"]:

        cursor.execute("""
            SELECT * FROM users WHERE id=?
        """, (temp_result["doctor_assigned"],))
        assigned_doctor = cursor.fetchone()

        cursor.execute("""
            SELECT * FROM appointments
            WHERE patient_id=? AND doctor_id=?
            ORDER BY created_at DESC
            LIMIT 1
        """, (session["user_id"], assigned_doctor["id"]))

        appt = cursor.fetchone()

        if appt:
            appointment_status = appt["status"].lower()

    conn.close()

    return render_template(
        "patient_dashboard.html",
        name=session["name"],
        temp_result=temp_result,
        history=history,
        assigned_doctor=assigned_doctor,
        appointment_status=appointment_status
    )

@app.route("/patient-history-data")
def patient_history_data():
    if not require_role("patient"):
        return jsonify([])

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT probability, created_at
        FROM predictions
        WHERE user_id=?
        ORDER BY created_at ASC
    """, (session["user_id"],))

    rows = cursor.fetchall()
    conn.close()

    data = [
        {
            "probability": float(row["probability"]),
            "date": row["created_at"]
        }
        for row in rows
    ]

    return jsonify(data)


# =============================
# DOCTOR DASHBOARD + ANALYTICS
# =============================

@app.route("/doctor")
@login_required
@role_required("doctor")
def doctor_dashboard():

    conn = get_connection()
    cursor = conn.cursor()

    # 🔥 Fetch FULL doctor data from DB
    cursor.execute("SELECT * FROM users WHERE id=?", (session["user_id"],))
    doctor = cursor.fetchone()

    # Assigned cases
    cursor.execute("""
        SELECT users.name, predictions.*
        FROM predictions
        JOIN users ON predictions.user_id = users.id
        WHERE doctor_assigned=?
    """, (session["user_id"],))
    assigned_cases = cursor.fetchall()

    high = sum(1 for c in assigned_cases if c["risk"] == "High")
    moderate = sum(1 for c in assigned_cases if c["risk"] == "Moderate")
    low = sum(1 for c in assigned_cases if c["risk"] == "Low")

    monthly = defaultdict(int)
    for case in assigned_cases:
        monthly[case["created_at"][:7]] += 1

    cursor.execute("""
        SELECT COUNT(*) as count
        FROM messages
        WHERE receiver_id=? AND is_read=0
    """, (session["user_id"],))
    unread = cursor.fetchone()["count"]

    cursor.execute("""
        SELECT appointments.*, users.name as patient_name
        FROM appointments
        JOIN users ON appointments.patient_id = users.id
        WHERE doctor_id=?
    """, (session["user_id"],))
    appointments = cursor.fetchall()

    conn.close()

    return render_template(
        "doctor_dashboard.html",
        doctor=doctor,  # 🔥 NOW FULL DATA IS PASSED
        assigned_cases=assigned_cases,
        high_count=high,
        moderate_count=moderate,
        low_count=low,
        appointments=appointments,
        unread_messages=unread,
        months=list(monthly.keys()),
        counts=list(monthly.values())
    )

@app.route("/doctor/appointment/<int:appointment_id>/<action>")
@login_required
@role_required("doctor")
def handle_appointment(appointment_id, action):

    if action not in ["approve", "reject", "complete"]:
        return redirect("/doctor")

    status_map = {
        "approve": "Approved",
        "reject": "Rejected",
        "complete": "Completed"
    }

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE appointments
        SET status=?
        WHERE id=? AND doctor_id=?
    """, (
        status_map[action],
        appointment_id,
        session["user_id"]
    ))

    conn.commit()
    conn.close()

    return redirect("/doctor")

@app.route("/request-appointment/<int:doctor_id>", methods=["POST"])
@login_required
@role_required("patient")
def request_appointment(doctor_id):

    appointment_datetime = request.form.get("appointment_datetime")

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO appointments
        (patient_id, doctor_id, appointment_date, status, created_at)
        VALUES (?, ?, ?, 'Pending', ?)
    """, (
        session["user_id"],
        doctor_id,
        appointment_datetime,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))

    appointment_id = cursor.lastrowid
    conn.commit()
    conn.close()

    # 🔥 REAL-TIME NOTIFY DOCTOR
    socketio.emit("new_appointment", {
        "appointment_id": appointment_id,
        "patient_name": session["name"],
        "appointment_date": appointment_datetime
    }, room=str(doctor_id))

    return jsonify({"success": True})

# =============================
# DOCTOR EDIT PROFILE
# =============================

@app.route("/doctor/edit-profile", methods=["GET", "POST"])
@login_required
@role_required("doctor")
def edit_doctor_profile():

    conn = get_connection()
    cursor = conn.cursor()

    if request.method == "POST":

        cursor.execute("""
            UPDATE users
            SET name=?,
                email=?,
                specialization=?,
                qualification=?,
                experience=?,
                certifications=?,
                availability=?,
                bio=?
            WHERE id=? AND role='doctor'
        """, (
            request.form["name"],
            request.form["email"],
            request.form["specialization"],
            request.form["qualification"],
            request.form["experience"],
            request.form["certifications"],
            request.form["availability"],
            request.form["bio"],
            session["user_id"]
        ))

        conn.commit()
        conn.close()

        flash("Profile updated successfully", "success")
        return redirect("/doctor")

    # GET request → load doctor data
    cursor.execute("SELECT * FROM users WHERE id=?", (session["user_id"],))
    doctor = cursor.fetchone()
    conn.close()

    return render_template("edit_doctor_profile.html", doctor=doctor)

# =============================
# ADMIN DASHBOARD + ADD DOCTOR
# =============================

@app.route("/admin")
def admin_dashboard():
    if not require_role("admin"):
        return redirect("/login")

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) as count FROM users WHERE role='doctor'")
    total_doctors = cursor.fetchone()["count"]

    cursor.execute("SELECT COUNT(*) as count FROM users WHERE role='patient'")
    total_patients = cursor.fetchone()["count"]

    cursor.execute("SELECT COUNT(*) as count FROM predictions")
    total_predictions = cursor.fetchone()["count"]

    cursor.execute("SELECT COUNT(*) as count FROM appointments")
    total_appointments = cursor.fetchone()["count"]

    # 🔥 ADD THIS PART (Risk Distribution)
    cursor.execute("SELECT risk, COUNT(*) as count FROM predictions GROUP BY risk")
    risk_data = cursor.fetchall()

    high_count = 0
    moderate_count = 0
    low_count = 0

    for row in risk_data:
        if row["risk"] == "High":
            high_count = row["count"]
        elif row["risk"] == "Moderate":
            moderate_count = row["count"]
        elif row["risk"] == "Low":
            low_count = row["count"]

    cursor.execute("""
        SELECT id, name, email, specialization, created_at
        FROM users WHERE role='doctor'
    """)
    doctors = cursor.fetchall()

    conn.close()

    return render_template(
        "admin_dashboard.html",
        total_doctors=total_doctors,
        total_patients=total_patients,
        total_predictions=total_predictions,
        total_appointments=total_appointments,
        doctors=doctors,
        high_count=high_count,
        moderate_count=moderate_count,
        low_count=low_count
    )

@app.route("/admin/add-doctor", methods=["POST"])
@csrf.exempt
def add_doctor():
    if not require_role("admin"):
        return redirect("/login")

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO users (name, email, password, role, specialization)
        VALUES (?, ?, ?, 'doctor', ?)
    """, (
        request.form["name"],
        request.form["email"],
        generate_password_hash(request.form["password"]),
        request.form["specialization"]
    ))

    conn.commit()
    conn.close()

    flash("Doctor added successfully", "success")
    return redirect("/admin")


# =============================
# PREDICTIONS
# =============================

@app.route("/predict/heart", methods=["POST"])
def heart_prediction():
    data, error = collect_form_data(heart_features)
    if error:
        flash(error, "danger")
        return redirect("/patient")

    result = predict_heart(data)
    pid = save_prediction(result)

    if result["risk"] in ["Moderate", "High"]:
        auto_assign_doctor(pid, "Cardiologist")

    flash("Heart assessment completed", "success")
    return redirect("/patient")


@app.route("/predict/diabetes", methods=["POST"])
def diabetes_prediction():
    data, error = collect_form_data(diabetes_features)
    if error:
        flash(error, "danger")
        return redirect("/patient")

    result = predict_diabetes(data)
    pid = save_prediction(result)

    if result["risk"] in ["Moderate", "High"]:
        auto_assign_doctor(pid, "Endocrinologist")

    flash("Diabetes assessment completed", "success")
    return redirect("/patient")

# =============================
# CHAT PAGE
# =============================

@app.route("/chat/<int:receiver_id>")
def chat_page(receiver_id):
    if "user_id" not in session:
        return redirect("/login")

    conn = get_connection()
    cursor = conn.cursor()

    # Load previous messages
    cursor.execute("""
        SELECT sender_id, receiver_id, message, created_at
        FROM messages
        WHERE (sender_id=? AND receiver_id=?)
        OR (sender_id=? AND receiver_id=?)
        ORDER BY created_at ASC
    """, (
        session["user_id"], receiver_id,
        receiver_id, session["user_id"]
    ))

    messages = cursor.fetchall()

    # Get receiver info
    cursor.execute("SELECT name FROM users WHERE id=?", (receiver_id,))
    receiver = cursor.fetchone()

    conn.close()

    return render_template(
        "chat.html",
        receiver=receiver,
        receiver_id=receiver_id,
        messages=messages,
        current_user_id=session["user_id"]
    )

@app.route("/update-case-status/<int:case_id>", methods=["POST"])
def update_case_status(case_id):
    if not require_role("doctor"):
        return redirect("/login")

    new_status = request.form.get("status")

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE predictions
        SET status=?
        WHERE id=? AND doctor_assigned=?
    """, (new_status, case_id, session["user_id"]))

    conn.commit()
    conn.close()

    return redirect("/doctor")

@app.route("/generate-ai-summary/<int:prediction_id>")
def generate_ai_summary(prediction_id):

    if not require_role("doctor"):
        return redirect("/login")

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT * FROM predictions
        WHERE id=? AND doctor_assigned=?
    """, (prediction_id, session["user_id"]))

    case = cursor.fetchone()

    if not case:
        conn.close()
        return redirect("/doctor")

    # Simple AI summary (demo)
    summary = f"""
    Patient diagnosed with {case['disease']}.
    Risk level: {case['risk']}.
    Probability: {case['probability']}%.
    Recommended further clinical evaluation.
    """

    cursor.execute("""
        UPDATE predictions
        SET ai_summary=?
        WHERE id=?
    """, (summary, prediction_id))

    conn.commit()
    conn.close()

    flash("AI Summary generated successfully", "success")
    return redirect("/doctor")
# =============================
# REAL-TIME SOCKET CHAT
# =============================

@socketio.on("connect")
def handle_connect():
    if "user_id" in session:
        user_id = str(session["user_id"])
        join_room(user_id)
        print("User joined room:", user_id)


@socketio.on("private_message")
def handle_private_message(data):

    if "user_id" not in session:
        return

    sender = int(session["user_id"])
    receiver = int(data.get("receiver_id"))
    message = data.get("message")
    image = data.get("image")

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO messages (sender_id, receiver_id, message, created_at)
        VALUES (?, ?, ?, ?)
    """, (
        sender,
        receiver,
        message if message else "[Image]",
        timestamp
    ))

    conn.commit()
    conn.close()

    payload = {
        "sender_id": sender,
        "receiver_id": receiver,
        "message": message,
        "image": image,
        "timestamp": timestamp
    }

    # 🔥 Emit to BOTH users' rooms
    socketio.emit("receive_message", payload, room=str(sender))
    socketio.emit("receive_message", payload, room=str(receiver))

# =============================
# APPOINTMENTS
# =============================

@app.route("/update-appointment/<int:appointment_id>", methods=["POST"])
@login_required
@role_required("doctor")
def update_appointment(appointment_id):

    new_status = request.form.get("status")

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE appointments
        SET status=?
        WHERE id=? AND doctor_id=?
    """, (new_status, appointment_id, session["user_id"]))

    # 🔥 Get patient ID
    cursor.execute("SELECT patient_id FROM appointments WHERE id=?", (appointment_id,))
    patient_id = cursor.fetchone()["patient_id"]

    conn.commit()
    conn.close()

    # 🔥 REAL-TIME NOTIFY PATIENT
    socketio.emit("appointment_status_update", {
        "appointment_id": appointment_id,
        "status": new_status
    }, room=str(patient_id))

    return jsonify({"success": True})


# =============================
# AI CHATBOT
# =============================

@app.route("/chatbot", methods=["POST"])
@csrf.exempt
def chatbot():
    message = request.json.get("message")

    if not message:
        return jsonify({"reply": "How can I assist you today?"})

    if ask_health_ai:
        try:
            reply = ask_health_ai(message)
        except:
            reply = "AI service temporarily unavailable."
    else:
        reply = "AI assistant running in demo mode."

    return jsonify({"reply": reply})


# =============================
# RUN
# =============================

if __name__ == "__main__":
    socketio.run(app, debug=True)