#!/usr/bin/env python3
"""
JobOps Application State Machine

Enforces valid state transitions for job applications.
All state changes go through this module to ensure consistency.
"""

import json
import os
import sqlite3
from datetime import datetime
from typing import Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(SCRIPT_DIR, "..", "db", "jobops.sqlite")

# Valid state transitions: {current_state: [allowed_next_states]}
# Note: BOSS直聘 applications can go directly from NEW to APPLIED (via chat greeting)
VALID_TRANSITIONS = {
    "NEW": ["READY_TO_APPLY", "APPLIED"],  # APPLIED directly for chat-based platforms
    "READY_TO_APPLY": ["APPLIED"],
    "APPLIED": ["AWAITING_REPLY", "REJECTED"],
    "AWAITING_REPLY": [
        "NEED_ACTION_REPLY",
        "NEED_ACTION_SCHEDULE",
        "NEED_ACTION_DOCS",
        "REJECTED",
        "OFFER",
    ],
    "NEED_ACTION_REPLY": ["AWAITING_REPLY", "REJECTED", "OFFER"],
    "NEED_ACTION_SCHEDULE": ["AWAITING_REPLY", "REJECTED", "OFFER"],
    "NEED_ACTION_DOCS": ["AWAITING_REPLY", "REJECTED", "OFFER"],
    "REJECTED": [],  # Terminal state
    "OFFER": [],  # Terminal goal state
}

ALL_STATES = list(VALID_TRANSITIONS.keys())


class InvalidTransitionError(Exception):
    """Raised when an invalid state transition is attempted."""

    pass


class ApplicationNotFoundError(Exception):
    """Raised when an application ID is not found."""

    pass


def get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    """Get a database connection with row factory."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def get_current_status(conn: sqlite3.Connection, application_id: int) -> str:
    """Get the current status of an application."""
    row = conn.execute(
        "SELECT status FROM applications WHERE id = ?", (application_id,)
    ).fetchone()
    if row is None:
        raise ApplicationNotFoundError(f"Application {application_id} not found")
    return row["status"]


def validate_transition(current_status: str, new_status: str) -> bool:
    """Check if a state transition is valid."""
    if current_status not in VALID_TRANSITIONS:
        return False
    return new_status in VALID_TRANSITIONS[current_status]


def transition(
    application_id: int,
    new_status: str,
    details: Optional[str] = None,
    agent: str = "system",
    db_path: str = DB_PATH,
) -> dict:
    """
    Execute a state transition for an application.

    Returns a dict with the transition details.
    Raises InvalidTransitionError if the transition is not allowed.
    """
    conn = get_connection(db_path)
    try:
        current_status = get_current_status(conn, application_id)

        if not validate_transition(current_status, new_status):
            raise InvalidTransitionError(
                f"Cannot transition application {application_id} "
                f"from {current_status} to {new_status}. "
                f"Allowed transitions from {current_status}: "
                f"{VALID_TRANSITIONS.get(current_status, [])}"
            )

        now = datetime.utcnow().isoformat()

        # Update application status
        conn.execute(
            """
            UPDATE applications
            SET status = ?, last_activity = ?
            WHERE id = ?
            """,
            (new_status, now, application_id),
        )

        # Log the event
        event_details = json.dumps(
            {
                "agent": agent,
                "details": details,
                "timestamp": now,
            }
        )

        conn.execute(
            """
            INSERT INTO events (application_id, event_type, old_status, new_status, details)
            VALUES (?, 'status_change', ?, ?, ?)
            """,
            (application_id, current_status, new_status, event_details),
        )

        conn.commit()

        result = {
            "application_id": application_id,
            "old_status": current_status,
            "new_status": new_status,
            "agent": agent,
            "timestamp": now,
        }
        return result

    finally:
        conn.close()


def bulk_transition(
    application_ids: list[int],
    new_status: str,
    details: Optional[str] = None,
    agent: str = "system",
    db_path: str = DB_PATH,
) -> dict:
    """
    Transition multiple applications to the same status.
    Returns a summary of successes and failures.
    """
    results = {"success": [], "failed": []}

    for app_id in application_ids:
        try:
            result = transition(app_id, new_status, details, agent, db_path)
            results["success"].append(result)
        except (InvalidTransitionError, ApplicationNotFoundError) as e:
            results["failed"].append({"application_id": app_id, "error": str(e)})

    return results


def get_applications_by_status(
    status: str, db_path: str = DB_PATH
) -> list[dict]:
    """Get all applications in a given status."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM applications WHERE status = ? ORDER BY last_activity ASC",
            (status,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_overdue_followups(
    days: int = 7, db_path: str = DB_PATH
) -> list[dict]:
    """Get applications awaiting reply for more than `days` days."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT *, CAST(julianday('now') - julianday(last_activity) AS INTEGER) as days_waiting
            FROM applications
            WHERE status = 'AWAITING_REPLY'
                AND julianday('now') - julianday(last_activity) >= ?
            ORDER BY last_activity ASC
            """,
            (days,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_pipeline_summary(db_path: str = DB_PATH) -> list[dict]:
    """Get a summary of the current pipeline."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT * FROM v_pipeline_summary").fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


if __name__ == "__main__":
    # Quick self-test: print valid transitions
    print("JobOps State Machine — Valid Transitions")
    print("=" * 50)
    for state, targets in VALID_TRANSITIONS.items():
        if targets:
            print(f"  {state} → {', '.join(targets)}")
        else:
            print(f"  {state} → (terminal)")
