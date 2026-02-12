#!/usr/bin/env python3
"""
JobOps Gmail Email Classifier

Classifies incoming emails into categories and matches them to applications.
"""

import json
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(SCRIPT_DIR, "..", "db", "jobops.sqlite")


@dataclass
class EmailMessage:
    """Represents a parsed email message."""

    message_id: str
    from_address: str
    from_name: str
    subject: str
    body: str
    date: str
    thread_id: Optional[str] = None
    labels: Optional[list[str]] = None


@dataclass
class ClassificationResult:
    """Result of email classification."""

    category: str
    confidence: float
    application_id: Optional[int]
    details: str


# Classification patterns: (category, [(pattern, weight)])
CLASSIFICATION_RULES = {
    "interview_invite": [
        (r"\binterview\b", 0.4),
        (r"\bschedule\b", 0.2),
        (r"\bmeet the team\b", 0.3),
        (r"\bnext steps?\b", 0.2),
        (r"\bavailability\b", 0.2),
        (r"\bcalendar invite\b", 0.3),
        (r"\bphone screen\b", 0.4),
        (r"\btechnical assessment\b", 0.3),
        (r"\bonsite\b", 0.3),
        (r"\bvirtual interview\b", 0.4),
        (r"\bcoding challenge\b", 0.3),
        (r"\btake-home\b", 0.3),
    ],
    "document_request": [
        (r"\badditional documents?\b", 0.4),
        (r"\bplease provide\b", 0.2),
        (r"\breferences?\b", 0.3),
        (r"\bportfolio\b", 0.3),
        (r"\bwork samples?\b", 0.3),
        (r"\bbackground check\b", 0.4),
        (r"\bverification\b", 0.2),
        (r"\btranscript\b", 0.3),
    ],
    "reply_needed": [
        (r"\bcould you confirm\b", 0.3),
        (r"\bsalary expectations?\b", 0.4),
        (r"\bstart date\b", 0.2),
        (r"\bplease (let us know|respond|reply)\b", 0.3),
        (r"\bquestions?\s+(for you|about)\b", 0.3),
        (r"\bwhat (are|is) your\b", 0.2),
    ],
    "rejection": [
        (r"\bunfortunately\b", 0.3),
        (r"\bmov(e|ing) forward with other\b", 0.5),
        (r"\bnot (be )?mov(e|ing) forward\b", 0.5),
        (r"\bposition has been filled\b", 0.5),
        (r"\bwe regret\b", 0.4),
        (r"\bat this time\b", 0.2),
        (r"\bdecided not to proceed\b", 0.5),
        (r"\bwish you.+best\b", 0.2),
    ],
    "offer": [
        (r"\bpleased to offer\b", 0.5),
        (r"\boffer letter\b", 0.5),
        (r"\bcompensation package\b", 0.4),
        (r"\bcongratulations\b", 0.3),
        (r"\bwelcome to the team\b", 0.5),
        (r"\bextend.+offer\b", 0.4),
    ],
    "confirmation": [
        (r"\bapplication received\b", 0.5),
        (r"\bthank you for applying\b", 0.5),
        (r"\bwe have received\b", 0.3),
        (r"\bapplication confirmation\b", 0.5),
        (r"\bsuccessfully submitted\b", 0.4),
    ],
}

# Status mapping
CATEGORY_TO_STATUS = {
    "interview_invite": "NEED_ACTION_SCHEDULE",
    "document_request": "NEED_ACTION_DOCS",
    "reply_needed": "NEED_ACTION_REPLY",
    "rejection": "REJECTED",
    "offer": "OFFER",
    "confirmation": "AWAITING_REPLY",
}


def classify_email(email: EmailMessage) -> ClassificationResult:
    """
    Classify an email into a category using pattern matching.

    Returns the best matching category with confidence score.
    """
    text = f"{email.subject} {email.body}".lower()
    scores: dict[str, float] = {}

    for category, patterns in CLASSIFICATION_RULES.items():
        score = 0.0
        for pattern, weight in patterns:
            if re.search(pattern, text, re.IGNORECASE):
                score += weight
        # Normalize to 0-1 range (cap at 1.0)
        scores[category] = min(score, 1.0)

    if not scores or max(scores.values()) == 0:
        return ClassificationResult(
            category="irrelevant",
            confidence=0.0,
            application_id=None,
            details="No matching patterns found",
        )

    best_category = max(scores, key=scores.get)  # type: ignore[arg-type]
    confidence = scores[best_category]

    return ClassificationResult(
        category=best_category,
        confidence=confidence,
        application_id=None,  # Set by match_to_application
        details=json.dumps(scores),
    )


def extract_domain(email_address: str) -> str:
    """Extract domain from an email address."""
    match = re.search(r"@([\w.-]+)", email_address)
    return match.group(1).lower() if match else ""


def match_to_application(
    email: EmailMessage, db_path: str = DB_PATH
) -> Optional[int]:
    """
    Match an email to an existing application.

    Priority: sender domain → subject keywords → body keywords.
    Returns the application ID or None.
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    try:
        domain = extract_domain(email.from_address)

        if domain:
            # Strip common email service domains
            skip_domains = {
                "gmail.com", "yahoo.com", "outlook.com", "hotmail.com",
                "icloud.com", "mail.com", "protonmail.com",
            }
            if domain not in skip_domains:
                # Match by sender domain against company name or URL
                rows = conn.execute(
                    """
                    SELECT id, company, url FROM applications
                    WHERE status NOT IN ('REJECTED', 'OFFER')
                    AND (LOWER(url) LIKE ? OR LOWER(company) LIKE ?)
                    ORDER BY last_activity DESC
                    LIMIT 5
                    """,
                    (f"%{domain}%", f"%{domain.split('.')[0]}%"),
                ).fetchall()

                if len(rows) == 1:
                    return rows[0]["id"]
                elif len(rows) > 1:
                    # Try to narrow down by subject keywords
                    for row in rows:
                        if row["company"].lower() in email.subject.lower():
                            return row["id"]
                    # Return the most recent one
                    return rows[0]["id"]

        # Match by company name in subject or body
        text = f"{email.subject} {email.body}".lower()
        rows = conn.execute(
            """
            SELECT id, company, title FROM applications
            WHERE status NOT IN ('REJECTED', 'OFFER')
            ORDER BY last_activity DESC
            """,
        ).fetchall()

        for row in rows:
            company_lower = row["company"].lower()
            if company_lower in text:
                return row["id"]

        return None

    finally:
        conn.close()


def process_email(
    email: EmailMessage, db_path: str = DB_PATH
) -> Optional[ClassificationResult]:
    """
    Full pipeline: classify email, match to application, update database.

    Returns the classification result, or None if the email is irrelevant or
    already processed.
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    try:
        # Dedup check
        existing = conn.execute(
            "SELECT id FROM events WHERE email_message_id = ?",
            (email.message_id,),
        ).fetchone()
        if existing:
            return None  # Already processed

        # Classify
        result = classify_email(email)

        if result.category == "irrelevant":
            return result

        # Match to application
        app_id = match_to_application(email, db_path)
        result.application_id = app_id

        # If confidence is too low, flag for manual review
        if result.confidence < 0.3:
            result.details = json.dumps({
                "original_scores": json.loads(result.details),
                "flag": "low_confidence_manual_review",
            })

        # Log the event
        new_status = CATEGORY_TO_STATUS.get(result.category)
        conn.execute(
            """
            INSERT INTO events (
                application_id, event_type, new_status,
                email_subject, email_from, email_message_id, details
            ) VALUES (?, 'email_received', ?, ?, ?, ?, ?)
            """,
            (
                app_id,
                new_status,
                email.subject,
                email.from_address,
                email.message_id,
                result.details,
            ),
        )

        # Update application status if we have a match and sufficient confidence
        if app_id and new_status and result.confidence >= 0.3:
            conn.execute(
                """
                UPDATE applications
                SET status = ?, last_activity = ?
                WHERE id = ?
                """,
                (new_status, datetime.utcnow().isoformat(), app_id),
            )

        conn.commit()
        return result

    finally:
        conn.close()


if __name__ == "__main__":
    # Quick test with a sample email
    test_email = EmailMessage(
        message_id="test-123",
        from_address="hr@acme.com",
        from_name="HR Team",
        subject="Interview Invitation - ML Engineer Position",
        body="We would like to schedule an interview with you for the ML Engineer role. Please let us know your availability.",
        date="2026-02-11",
    )

    result = classify_email(test_email)
    print(f"Category: {result.category}")
    print(f"Confidence: {result.confidence:.2f}")
    print(f"Details: {result.details}")
