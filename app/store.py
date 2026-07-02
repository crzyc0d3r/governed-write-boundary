"""SQLite-backed store shared by both apps: accounts, approvals, and the audit log."""

from __future__ import annotations

import sqlite3
import time
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    account_id TEXT PRIMARY KEY,
    balance_cents INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS approvals (
    approval_id TEXT PRIMARY KEY,
    action TEXT NOT NULL,
    account_id TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    requested_by TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | approved | denied
    decided_by TEXT,
    created_at REAL NOT NULL,
    decided_at REAL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    actor TEXT NOT NULL,
    role TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL,
    outcome TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # -- accounts ----------------------------------------------------------
    def ensure_account(self, account_id: str, balance_cents: int = 0) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO accounts (account_id, balance_cents) VALUES (?, ?)",
            (account_id, balance_cents),
        )
        self.conn.commit()

    def balance(self, account_id: str) -> int:
        row = self.conn.execute(
            "SELECT balance_cents FROM accounts WHERE account_id = ?", (account_id,)
        ).fetchone()
        if row is None:
            raise KeyError(account_id)
        return row["balance_cents"]

    def apply_credit(self, account_id: str, amount_cents: int) -> int:
        """The dangerous part: an UPDATE against production rows. Real money."""
        self.ensure_account(account_id)
        self.conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents + ? WHERE account_id = ?",
            (amount_cents, account_id),
        )
        self.conn.commit()
        return self.balance(account_id)

    # -- approval gate ------------------------------------------------------
    def queue_approval(self, action: str, account_id: str, amount_cents: int,
                       requested_by: str) -> str:
        approval_id = uuid.uuid4().hex[:12]
        self.conn.execute(
            "INSERT INTO approvals (approval_id, action, account_id, amount_cents,"
            " requested_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (approval_id, action, account_id, amount_cents, requested_by, time.time()),
        )
        self.conn.commit()
        return approval_id

    def get_approval(self, approval_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
        ).fetchone()
        return dict(row) if row else None

    def list_approvals(self, status: str | None = None) -> list[dict]:
        if status:
            rows = self.conn.execute(
                "SELECT * FROM approvals WHERE status = ? ORDER BY created_at", (status,)
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM approvals ORDER BY created_at"
            ).fetchall()
        return [dict(r) for r in rows]

    def decide_approval(self, approval_id: str, decided_by: str, approve: bool) -> dict:
        approval = self.get_approval(approval_id)
        if approval is None:
            raise KeyError(approval_id)
        if approval["status"] != "pending":
            raise ValueError(f"approval {approval_id} already {approval['status']}")
        status = "approved" if approve else "denied"
        self.conn.execute(
            "UPDATE approvals SET status = ?, decided_by = ?, decided_at = ?"
            " WHERE approval_id = ?",
            (status, decided_by, time.time(), approval_id),
        )
        self.conn.commit()
        return self.get_approval(approval_id)

    # -- audit log -----------------------------------------------------------
    def audit(self, actor: str, role: str, action: str, detail: str, outcome: str) -> None:
        self.conn.execute(
            "INSERT INTO audit_log (ts, actor, role, action, detail, outcome)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (time.time(), actor, role, action, detail, outcome),
        )
        self.conn.commit()

    def audit_entries(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
        return [dict(r) for r in rows]
