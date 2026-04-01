import hashlib
import sqlite3

from config import AUTH_DB_PATH

try:
    import bcrypt
except ImportError:
    bcrypt = None


SESSION_KEYS_TO_CLEAR = [
    "authenticated",
    "username",
    "favorites",
    "viewing_requests",
    "maintenance_requests",
    "rent_reminders",
    "user_data_loaded",
    "vectorstore",
    "qa_chain",
    "doc_chunks",
    "chat_history",
    "show_maintenance_form",
    "show_reminder_form",
    "current_contract_hash",
    "current_contract_name",
]


def init_auth_db():
    conn = sqlite3.connect(AUTH_DB_PATH, check_same_thread=False)
    c = conn.cursor()
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    conn.close()


def _legacy_sha256(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def _is_bcrypt_hash(password_hash: str) -> bool:
    return password_hash.startswith("$2a$") or password_hash.startswith("$2b$") or password_hash.startswith("$2y$")


def hash_password(password: str) -> str:
    if bcrypt is None:
        raise RuntimeError("bcrypt dependency is missing. Please install requirements.txt.")
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def _upgrade_legacy_password(username: str, password: str):
    if bcrypt is None:
        return
    upgraded_hash = hash_password(password)
    conn = sqlite3.connect(AUTH_DB_PATH, check_same_thread=False)
    try:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE username = ?",
            (upgraded_hash, username),
        )
        conn.commit()
    finally:
        conn.close()


def verify_user(username: str, password: str) -> bool:
    conn = sqlite3.connect(AUTH_DB_PATH, check_same_thread=False)
    c = conn.cursor()
    c.execute("SELECT password_hash FROM users WHERE username = ?", (username,))
    result = c.fetchone()
    conn.close()

    if not result:
        return False

    stored_hash = result[0]
    if _is_bcrypt_hash(stored_hash):
        if bcrypt is None:
            raise RuntimeError("bcrypt dependency is missing. Please install requirements.txt.")
        return bcrypt.checkpw(password.encode("utf-8"), stored_hash.encode("utf-8"))

    is_legacy_match = stored_hash == _legacy_sha256(password)
    if is_legacy_match:
        _upgrade_legacy_password(username, password)
    return is_legacy_match


def register_user(username: str, email: str, password: str) -> tuple:
    if bcrypt is None:
        return False, "bcrypt dependency is missing. Please install requirements.txt."

    conn = sqlite3.connect(AUTH_DB_PATH, check_same_thread=False)
    c = conn.cursor()

    try:
        c.execute("SELECT id FROM users WHERE username = ?", (username,))
        if c.fetchone():
            conn.close()
            return False, "Username already exists"

        c.execute("SELECT id FROM users WHERE email = ?", (email,))
        if c.fetchone():
            conn.close()
            return False, "Email already registered"

        c.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            (username, email, hash_password(password)),
        )
        conn.commit()
        conn.close()
        return True, "Registration successful!"
    except Exception as e:
        conn.close()
        return False, f"Registration failed: {str(e)}"


def clear_user_session(session_state):
    for key in SESSION_KEYS_TO_CLEAR:
        session_state.pop(key, None)

    dynamic_prefixes = (
        "booking_open_",
        "show_host_",
        "show_photo_",
        "photo_",
    )
    for key in list(session_state.keys()):
        if key.startswith(dynamic_prefixes):
            session_state.pop(key, None)

    session_state.authenticated = False
    session_state.username = None
