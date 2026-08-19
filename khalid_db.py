"""
khalid_db.py — Khalid's order storage.
Keeps every sale: who bought, what plan, how they paid, proof, status.
"""
import sqlite3
import datetime
from khalid_config import KHALID_DB_PATH


def khalid_connect():
    conn = sqlite3.connect(KHALID_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def khalid_init_db():
    with khalid_connect() as c:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS khalid_orders (
                order_id TEXT PRIMARY KEY,
                user_id INTEGER,
                username TEXT,
                plan_id TEXT,
                plan_name TEXT,
                amount INTEGER,
                currency TEXT,
                method TEXT,
                paystack_ref TEXT,
                proof_file_id TEXT,
                status TEXT,
                server_id INTEGER,
                server_pass TEXT,
                duration_days INTEGER DEFAULT 30,
                expires_at TEXT,
                created_at TEXT,
                updated_at TEXT
            )
            """
        )
        # migrate older DBs that lack the new columns
        cols = [r[1] for r in c.execute("PRAGMA table_info(khalid_orders)").fetchall()]
        for col, ddl in [("duration_days", "INTEGER DEFAULT 30"), ("expires_at", "TEXT")]:
            if col not in cols:
                c.execute(f"ALTER TABLE khalid_orders ADD COLUMN {col} {ddl}")
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS khalid_users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                joined_at TEXT
            )
            """
        )


def khalid_save_order(order):
    # ensure every column has a value (new columns may be absent on older callers)
    now = datetime.datetime.now().isoformat()
    defaults = {
        "order_id": "", "user_id": 0, "username": "", "plan_id": "",
        "plan_name": "", "amount": 0, "currency": "NGN", "method": "",
        "paystack_ref": "", "proof_file_id": "", "status": "awaiting_payment",
        "server_id": 0, "server_pass": "", "duration_days": 30,
        "expires_at": None, "created_at": now, "updated_at": now,
    }
    defaults.update(order)
    with khalid_connect() as c:
        c.execute(
            """
            INSERT OR REPLACE INTO khalid_orders
            (order_id, user_id, username, plan_id, plan_name, amount, currency,
             method, paystack_ref, proof_file_id, status, server_id, server_pass,
             duration_days, expires_at, created_at, updated_at)
            VALUES (:order_id, :user_id, :username, :plan_id, :plan_name, :amount,
                    :currency, :method, :paystack_ref, :proof_file_id, :status,
                    :server_id, :server_pass, :duration_days, :expires_at,
                    :created_at, :updated_at)
            """,
            defaults,
        )


def khalid_get_order(order_id):
    with khalid_connect() as c:
        row = c.execute("SELECT * FROM khalid_orders WHERE order_id=?", (order_id,)).fetchone()
    return dict(row) if row else None


def khalid_update_order(order_id, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [order_id]
    with khalid_connect() as c:
        c.execute(f"UPDATE khalid_orders SET {cols}, updated_at=datetime('now') WHERE order_id=?", vals)


def khalid_update_order_by_server(server_id, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [server_id]
    with khalid_connect() as c:
        c.execute(f"UPDATE khalid_orders SET {cols}, updated_at=datetime('now') WHERE server_id=?", vals)


def khalid_list_orders(status=None):
    with khalid_connect() as c:
        if status:
            rows = c.execute("SELECT * FROM khalid_orders WHERE status=? ORDER BY created_at DESC", (status,)).fetchall()
        else:
            rows = c.execute("SELECT * FROM khalid_orders ORDER BY created_at DESC LIMIT 100").fetchall()
    return [dict(r) for r in rows]


def khalid_save_user(user_id, username):
    with khalid_connect() as c:
        c.execute(
            "INSERT OR IGNORE INTO khalid_users (user_id, username, joined_at) VALUES (?, ?, datetime('now'))",
            (user_id, username),
        )


def khalid_list_active():
    with khalid_connect() as c:
        rows = c.execute(
            "SELECT * FROM khalid_orders WHERE status='active' ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]


def khalid_expired():
    """Active orders whose expires_at has passed."""
    with khalid_connect() as c:
        rows = c.execute(
            "SELECT * FROM khalid_orders WHERE status='active' AND expires_at IS NOT NULL "
            "AND datetime(expires_at) < datetime('now')").fetchall()
    return [dict(r) for r in rows]
