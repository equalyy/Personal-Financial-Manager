import calendar
import json
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import current_app, g

ROOT = Path(__file__).resolve().parents[1]
ACTIVITY = """
    SELECT account_id, CASE WHEN kind = 'income' THEN amount ELSE -amount END AS change
    FROM operations
    UNION ALL SELECT recipient_id, amount FROM operations WHERE recipient_id IS NOT NULL
"""
OPERATION_DETAILS = """
    SELECT o.*, a.name AS account, c.name AS category, r.name AS recipient
    FROM operations o
    JOIN accounts a ON a.id = o.account_id
    LEFT JOIN categories c ON c.id = o.category_id
    LEFT JOIN accounts r ON r.id = o.recipient_id
"""


def today():
    return datetime.now(ZoneInfo("Europe/Moscow")).date()


def connect():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def initialize():
    connect().executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))


def load_examples(*, fresh_only=False, reference=None):
    """Add the example set once, with its own references, in a single transaction."""
    connection = connect()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM settings WHERE key = 'examples_loaded'").fetchone():
            return False
        if fresh_only and connection.execute("""
            SELECT EXISTS(SELECT 1 FROM accounts) OR EXISTS(SELECT 1 FROM categories)
                OR EXISTS(SELECT 1 FROM operations) OR EXISTS(SELECT 1 FROM goals)
        """).fetchone()[0]:
            return False

        data = json.loads((ROOT / "examples" / "finance.json").read_text(encoding="utf-8"))
        accounts, categories = {}, {}
        for key, name, opening in data["accounts"]:
            accounts[key] = connection.execute(
                "INSERT INTO accounts (name, opening) VALUES (?, ?)", (name, opening)
            ).lastrowid
        for key, name, kind in data["categories"]:
            categories[key] = connection.execute(
                "INSERT INTO categories (name, kind) VALUES (?, ?)", (name, kind)
            ).lastrowid

        reference = reference or today()
        previous = reference.replace(day=1) - timedelta(days=1)
        for month, day, kind, amount, account, category, recipient, comment in data["operations"]:
            base = reference if month == 0 else previous
            operation_day = base.replace(day=min(day, base.day))
            connection.execute("""
                INSERT INTO operations (day, kind, amount, account_id, category_id, recipient_id, comment)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (operation_day.isoformat(), kind, amount, accounts[account],
                  categories.get(category), accounts.get(recipient), comment))
        for name, target, saved, days_until in data["goals"]:
            deadline = reference + timedelta(days=days_until)
            connection.execute("""
                INSERT INTO goals (name, target, saved, deadline) VALUES (?, ?, ?, ?)
            """, (name, target, saved, deadline.isoformat()))
        connection.execute("INSERT INTO settings (key) VALUES ('examples_loaded')")
    return True


def accounts_with_balances():
    return connect().execute(f"""
        WITH activity AS ({ACTIVITY}), totals AS (
            SELECT account_id, SUM(change) AS total FROM activity GROUP BY account_id
        )
        SELECT a.*, a.opening + COALESCE(t.total, 0) AS balance
        FROM accounts a LEFT JOIN totals t ON a.id = t.account_id
        ORDER BY a.active DESC, a.id
    """).fetchall()


def operation_list(filters=None, limit=None):
    filters = filters or {}
    clauses, values = [], []
    for field, clause in (
        ("start", "o.day >= ?"),
        ("end", "o.day <= ?"),
        ("category_id", "o.category_id = ?"),
    ):
        if filters.get(field):
            clauses.append(clause)
            values.append(filters[field])
    if filters.get("account_id"):
        clauses.append("(o.account_id = ? OR o.recipient_id = ?)")
        values.extend([filters["account_id"]] * 2)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    tail = " ORDER BY o.day DESC, o.id DESC"
    if limit is not None:
        tail += " LIMIT ?"
        values.append(limit)
    return connect().execute(OPERATION_DETAILS + where + tail, values).fetchall()


def month_report(reference):
    start = reference.replace(day=1)
    end = reference.replace(day=calendar.monthrange(reference.year, reference.month)[1])
    rows = connect().execute("""
        SELECT o.day, o.kind, c.name, c.id, SUM(o.amount) AS amount
        FROM operations o JOIN categories c ON c.id = o.category_id
        WHERE o.day BETWEEN ? AND ? AND o.kind IN ('income', 'expense')
        GROUP BY o.day, o.kind, c.id ORDER BY o.day, c.id
    """, (start.isoformat(), end.isoformat())).fetchall()
    daily = {kind: [0] * end.day for kind in ("income", "expense")}
    spending = {}
    for row in rows:
        day = date.fromisoformat(row["day"]).day
        daily[row["kind"]][day - 1] += row["amount"]
        if row["kind"] == "expense":
            name, amount = spending.get(row["id"], (row["name"], 0))
            spending[row["id"]] = (name, amount + row["amount"])
    return daily, sorted(spending.values(), key=lambda category: category[1], reverse=True)
