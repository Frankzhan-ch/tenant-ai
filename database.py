import json
import sqlite3

from config import TENANCY_DB_PATH


def init_tenancy_db():
    conn = sqlite3.connect(TENANCY_DB_PATH, check_same_thread=False)
    c = conn.cursor()
    c.execute(
        """CREATE TABLE IF NOT EXISTS viewing_requests (
        id TEXT PRIMARY KEY,
        username TEXT NOT NULL,
        data_json TEXT NOT NULL
    )"""
    )
    c.execute(
        """CREATE TABLE IF NOT EXISTS maintenance_requests (
        id TEXT PRIMARY KEY,
        username TEXT NOT NULL,
        data_json TEXT NOT NULL
    )"""
    )
    c.execute(
        """CREATE TABLE IF NOT EXISTS rent_reminders (
        id TEXT PRIMARY KEY,
        username TEXT NOT NULL,
        data_json TEXT NOT NULL
    )"""
    )
    c.execute(
        """CREATE TABLE IF NOT EXISTS favorites (
        username TEXT NOT NULL,
        property_id TEXT NOT NULL,
        PRIMARY KEY (username, property_id)
    )"""
    )
    conn.commit()
    conn.close()


def _tdb():
    return sqlite3.connect(TENANCY_DB_PATH, check_same_thread=False)


def load_user_viewing_requests(username: str) -> list:
    with _tdb() as conn:
        rows = conn.execute(
            "SELECT data_json FROM viewing_requests WHERE username=? ORDER BY rowid",
            (username,),
        ).fetchall()
    return [json.loads(r[0]) for r in rows]


def save_viewing_request(username: str, req: dict):
    with _tdb() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO viewing_requests (id, username, data_json) VALUES (?,?,?)",
            (req["id"], username, json.dumps(req)),
        )


def delete_viewing_request(req_id: str):
    with _tdb() as conn:
        conn.execute("DELETE FROM viewing_requests WHERE id=?", (req_id,))


def update_viewing_request(req: dict):
    with _tdb() as conn:
        conn.execute(
            "UPDATE viewing_requests SET data_json=? WHERE id=?",
            (json.dumps(req), req["id"]),
        )


def load_user_maintenance_requests(username: str) -> list:
    with _tdb() as conn:
        rows = conn.execute(
            "SELECT data_json FROM maintenance_requests WHERE username=? ORDER BY rowid",
            (username,),
        ).fetchall()
    return [json.loads(r[0]) for r in rows]


def save_maintenance_request(username: str, req: dict):
    with _tdb() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO maintenance_requests (id, username, data_json) VALUES (?,?,?)",
            (req["id"], username, json.dumps(req)),
        )


def delete_maintenance_request(req_id: str):
    with _tdb() as conn:
        conn.execute("DELETE FROM maintenance_requests WHERE id=?", (req_id,))


def update_maintenance_request(req: dict):
    with _tdb() as conn:
        conn.execute(
            "UPDATE maintenance_requests SET data_json=? WHERE id=?",
            (json.dumps(req), req["id"]),
        )


def load_user_rent_reminders(username: str) -> list:
    with _tdb() as conn:
        rows = conn.execute(
            "SELECT data_json FROM rent_reminders WHERE username=? ORDER BY rowid",
            (username,),
        ).fetchall()
    return [json.loads(r[0]) for r in rows]


def save_rent_reminder(username: str, reminder: dict):
    with _tdb() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO rent_reminders (id, username, data_json) VALUES (?,?,?)",
            (reminder["id"], username, json.dumps(reminder)),
        )


def delete_rent_reminder(reminder_id: str):
    with _tdb() as conn:
        conn.execute("DELETE FROM rent_reminders WHERE id=?", (reminder_id,))


def update_rent_reminder(reminder: dict):
    with _tdb() as conn:
        conn.execute(
            "UPDATE rent_reminders SET data_json=? WHERE id=?",
            (json.dumps(reminder), reminder["id"]),
        )


def load_user_favorites(username: str) -> list:
    with _tdb() as conn:
        rows = conn.execute(
            "SELECT property_id FROM favorites WHERE username=?",
            (username,),
        ).fetchall()
    return [r[0] for r in rows]


def add_favorite(username: str, property_id: str):
    with _tdb() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO favorites (username, property_id) VALUES (?,?)",
            (username, property_id),
        )


def remove_favorite(username: str, property_id: str):
    with _tdb() as conn:
        conn.execute(
            "DELETE FROM favorites WHERE username=? AND property_id=?",
            (username, property_id),
        )
