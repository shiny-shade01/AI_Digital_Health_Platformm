import os
import sqlite3
from werkzeug.security import generate_password_hash

# =====================================================
# DATABASE PATH
# =====================================================

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DB_NAME = os.path.join(BASE_DIR, "health_platform.db")


# =====================================================
# CONNECTION
# =====================================================

def get_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# =====================================================
# SAFE COLUMN MIGRATION
# =====================================================

def add_column_if_not_exists(cursor, table, column_def):
    column_name = column_def.split()[0]

    cursor.execute(f"PRAGMA table_info({table})")
    columns = [col["name"] for col in cursor.fetchall()]

    if column_name not in columns:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column_def}")


# =====================================================
# INITIALIZE DATABASE
# =====================================================

def init_db():

    conn = get_connection()
    cursor = conn.cursor()

    # =====================================================
    # USERS TABLE
    # =====================================================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT CHECK(role IN ('patient','doctor','admin')) NOT NULL,
        specialization TEXT,
        is_active INTEGER DEFAULT 1,
        is_verified INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # Safe migrations (Doctor profile extensions)
    add_column_if_not_exists(cursor, "users", "is_online INTEGER DEFAULT 0")
    add_column_if_not_exists(cursor, "users", "qualification TEXT")
    add_column_if_not_exists(cursor, "users", "experience INTEGER DEFAULT 0")
    add_column_if_not_exists(cursor, "users", "certifications TEXT")
    add_column_if_not_exists(cursor, "users", "availability TEXT")
    add_column_if_not_exists(cursor, "users", "bio TEXT")
    add_column_if_not_exists(cursor, "users", "rating REAL DEFAULT 4.5")
    add_column_if_not_exists(cursor, "users", "profile_image TEXT")

    # =====================================================
    # PREDICTIONS TABLE
    # =====================================================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS predictions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        disease TEXT NOT NULL,
        probability REAL NOT NULL,
        risk TEXT NOT NULL,
        doctor_assigned INTEGER,
        status TEXT DEFAULT 'Pending',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(doctor_assigned) REFERENCES users(id)
    )
    """)

    add_column_if_not_exists(cursor, "predictions", "health_index REAL DEFAULT 0")
    add_column_if_not_exists(cursor, "predictions", "confidence REAL DEFAULT 0")
    add_column_if_not_exists(cursor, "predictions", "ai_summary TEXT")

    # =====================================================
    # APPOINTMENTS TABLE
    # =====================================================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS appointments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id INTEGER NOT NULL,
        doctor_id INTEGER NOT NULL,
        appointment_date TEXT,
        status TEXT DEFAULT 'Pending',
        doctor_notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(patient_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(doctor_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """)

    add_column_if_not_exists(cursor, "appointments", "prediction_id INTEGER")

    # =====================================================
    # MESSAGES TABLE (FIXED HERE)
    # =====================================================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_id INTEGER NOT NULL,
        receiver_id INTEGER NOT NULL,
        message TEXT NOT NULL,
        is_read INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(sender_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(receiver_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """)

    # If old DB had "timestamp" column, add created_at safely
    add_column_if_not_exists(cursor, "messages", "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
    add_column_if_not_exists(cursor, "messages", "prediction_id INTEGER")

    # =====================================================
    # AUDIT LOGS TABLE
    # =====================================================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        action TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )
    """)

    # =====================================================
    # PERFORMANCE INDEXES
    # =====================================================

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_role ON users(role)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_email ON users(email)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_predictions_user ON predictions(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_predictions_doctor ON predictions(doctor_assigned)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_receiver ON messages(receiver_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_appointments_patient ON appointments(patient_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_appointments_doctor ON appointments(doctor_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_prediction ON messages(prediction_id)")

    # =====================================================
    # DEFAULT ADMIN
    # =====================================================

    cursor.execute("SELECT id FROM users WHERE role='admin'")
    admin_exists = cursor.fetchone()

    if not admin_exists:
        default_password = os.environ.get("DEFAULT_ADMIN_PASS", "admin123")

        cursor.execute("""
        INSERT INTO users (name, email, password, role, is_verified)
        VALUES (?, ?, ?, ?, ?)
        """, (
            "System Admin",
            "admin@healthplatform.com",
            generate_password_hash(default_password),
            "admin",
            1
        ))

    conn.commit()
    conn.close()