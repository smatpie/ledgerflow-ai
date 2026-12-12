import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import InvoiceRecord

DEFAULT_DB_PATH = Path("data/invoices.db")


def get_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS invoices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vendor_name TEXT NOT NULL,
                vendor_tax_id TEXT,
                invoice_number TEXT NOT NULL,
                invoice_date TEXT NOT NULL,
                currency TEXT NOT NULL,
                subtotal REAL NOT NULL,
                tax_amount REAL NOT NULL,
                total_amount REAL NOT NULL,
                category TEXT NOT NULL,
                line_items_summary TEXT NOT NULL,
                confidence_score REAL NOT NULL,
                needs_review INTEGER NOT NULL DEFAULT 0,
                anomaly_flags TEXT NOT NULL DEFAULT '[]',
                file_path TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS invoice_line_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                invoice_id INTEGER NOT NULL,
                description TEXT NOT NULL,
                quantity REAL NOT NULL DEFAULT 1.0,
                unit_price REAL NOT NULL DEFAULT 0.0,
                tax_rate REAL NOT NULL DEFAULT 0.0,
                line_total REAL NOT NULL DEFAULT 0.0,
                FOREIGN KEY (invoice_id) REFERENCES invoices(id) ON DELETE CASCADE
            )
            """
        )
        conn.commit()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["needs_review"] = bool(d["needs_review"])
    try:
        d["anomaly_flags"] = json.loads(d.get("anomaly_flags") or "[]")
    except json.JSONDecodeError:
        d["anomaly_flags"] = []
    return d


def detect_anomalies(record: InvoiceRecord, db_path: Path = DEFAULT_DB_PATH) -> list[str]:
    flags: list[str] = []
    if abs((record.subtotal + record.tax_amount) - record.total_amount) > 0.05:
        flags.append("math_mismatch")
    with get_connection(db_path) as conn:
        dup = conn.execute(
            "SELECT 1 FROM invoices WHERE LOWER(vendor_name) = LOWER(?) AND LOWER(invoice_number) = LOWER(?) LIMIT 1",
            (record.vendor_name.strip(), record.invoice_number.strip()),
        ).fetchone()
        if dup:
            flags.append("duplicate_invoice")
    return flags


def insert_invoice(
    record: InvoiceRecord, file_path: str, db_path: Path = DEFAULT_DB_PATH
) -> dict[str, Any]:
    init_db(db_path)
    anomalies = detect_anomalies(record, db_path)
    needs_review = bool(record.needs_review or record.confidence_score < 0.85 or len(anomalies) > 0)
    now = datetime.now(timezone.utc).isoformat()

    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO invoices (
                vendor_name, vendor_tax_id, invoice_number, invoice_date, currency,
                subtotal, tax_amount, total_amount, category, line_items_summary,
                confidence_score, needs_review, anomaly_flags, file_path, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.vendor_name.strip(),
                record.vendor_tax_id,
                record.invoice_number.strip(),
                record.invoice_date,
                record.currency.upper(),
                record.subtotal,
                record.tax_amount,
                record.total_amount,
                record.category,
                record.line_items_summary,
                record.confidence_score,
                1 if needs_review else 0,
                json.dumps(anomalies),
                file_path,
                now,
            ),
        )
        inv_id = cur.lastrowid
        for item in record.line_items:
            conn.execute(
                "INSERT INTO invoice_line_items (invoice_id, description, quantity, unit_price, tax_rate, line_total) VALUES (?, ?, ?, ?, ?, ?)",
                (inv_id, item.description, item.quantity, item.unit_price, item.tax_rate, item.line_total),
            )
        conn.commit()
        return _row_to_dict(conn.execute("SELECT * FROM invoices WHERE id = ?", (inv_id,)).fetchone())


def list_invoices(db_path: Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM invoices ORDER BY id DESC").fetchall()
        return [_row_to_dict(r) for r in rows]


def get_invoice(invoice_id: int, db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
        return _row_to_dict(row) if row else None


def update_invoice(
    invoice_id: int, fields: dict[str, Any], db_path: Path = DEFAULT_DB_PATH
) -> dict[str, Any] | None:
    allowed = {"vendor_name", "invoice_number", "invoice_date", "category", "subtotal", "tax_amount", "total_amount"}
    updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
    if not updates:
        return get_invoice(invoice_id, db_path)
    updates["needs_review"] = 0
    set_sql = ", ".join(f"{k} = ?" for k in updates)
    with get_connection(db_path) as conn:
        cur = conn.execute(f"UPDATE invoices SET {set_sql} WHERE id = ?", (*updates.values(), invoice_id))
        conn.commit()
        if cur.rowcount == 0:
            return None
    return get_invoice(invoice_id, db_path)


def clear_invoices(db_path: Path = DEFAULT_DB_PATH) -> int:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM invoices")
        conn.commit()
        return cur.rowcount


def get_kpis(db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS total_count,
                   COALESCE(SUM(CASE WHEN needs_review = 0 THEN 1 ELSE 0 END), 0) AS verified_count,
                   COALESCE(SUM(CASE WHEN needs_review = 1 THEN 1 ELSE 0 END), 0) AS needs_review_count
            FROM invoices
            """
        ).fetchone()
        cur_rows = conn.execute(
            "SELECT currency, SUM(total_amount) AS total FROM invoices GROUP BY currency ORDER BY total DESC"
        ).fetchall()
        return {
            "total_count": int(row["total_count"]),
            "verified_count": int(row["verified_count"]),
            "needs_review_count": int(row["needs_review_count"]),
            "spend_by_currency": {r["currency"]: round(float(r["total"]), 2) for r in cur_rows},
        }
