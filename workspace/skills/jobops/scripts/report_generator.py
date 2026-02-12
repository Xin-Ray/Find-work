#!/usr/bin/env python3
"""
JobOps Report Generator

Generates daily and weekly progress reports from the application database.
"""

import os
import sqlite3
from datetime import datetime, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(SCRIPT_DIR, "..", "db", "jobops.sqlite")
LOGS_DIR = os.path.join(SCRIPT_DIR, "..", "logs")


def get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def generate_daily_report(db_path: str = DB_PATH) -> str:
    """Generate a daily progress report."""
    conn = get_connection(db_path)
    today = datetime.utcnow().strftime("%Y-%m-%d")

    try:
        # Status distribution
        pipeline = conn.execute(
            "SELECT status, COUNT(*) as count FROM applications GROUP BY status"
        ).fetchall()
        status_counts = {row["status"]: row["count"] for row in pipeline}
        total = sum(status_counts.values())

        # Today's activity
        today_applied = conn.execute(
            """
            SELECT COUNT(*) as c FROM events
            WHERE event_type = 'application_submitted'
            AND DATE(created_at) = DATE('now')
            """
        ).fetchone()["c"]

        today_emails = conn.execute(
            """
            SELECT COUNT(*) as c FROM events
            WHERE event_type = 'email_received'
            AND DATE(created_at) = DATE('now')
            """
        ).fetchone()["c"]

        today_new = conn.execute(
            """
            SELECT COUNT(*) as c FROM applications
            WHERE DATE(found_at) = DATE('now')
            """
        ).fetchone()["c"]

        # Pending tasks
        pending_tasks = conn.execute(
            """
            SELECT t.title, t.priority, t.deadline, a.company
            FROM tasks t
            LEFT JOIN applications a ON t.application_id = a.id
            WHERE t.status IN ('pending', 'pending_approval')
            ORDER BY t.priority ASC, t.deadline ASC
            LIMIT 10
            """
        ).fetchall()

        # Overdue follow-ups
        overdue = conn.execute(
            """
            SELECT company, title, status,
                CAST(julianday('now') - julianday(last_activity) AS INTEGER) as days
            FROM applications
            WHERE status = 'AWAITING_REPLY'
                AND julianday('now') - julianday(last_activity) >= 7
            ORDER BY last_activity ASC
            LIMIT 10
            """
        ).fetchall()

        # Failed applications
        failed = conn.execute(
            """
            SELECT COUNT(*) as c FROM events
            WHERE event_type = 'application_failed'
            AND DATE(created_at) = DATE('now')
            """
        ).fetchone()["c"]

        # Build report
        lines = [
            f"=== JobOps Daily Report ({today}) ===",
            "",
            f"New jobs found today:       {today_new}",
            f"Applications submitted:     {today_applied}",
            f"Emails received:            {today_emails}",
            f"Total pipeline:             {total}",
            "",
            "Status Distribution:",
        ]

        status_order = [
            "OFFER", "NEED_ACTION_SCHEDULE", "NEED_ACTION_REPLY",
            "NEED_ACTION_DOCS", "AWAITING_REPLY", "APPLIED",
            "READY_TO_APPLY", "NEW", "REJECTED",
        ]
        for s in status_order:
            count = status_counts.get(s, 0)
            label = s.replace("_", " ").title()
            lines.append(f"  {label:30s} {count}")

        if pending_tasks:
            lines.append("")
            lines.append("Priority Actions:")
            for i, task in enumerate(pending_tasks, 1):
                deadline = f" (deadline: {task['deadline']})" if task["deadline"] else ""
                company = f" - {task['company']}" if task["company"] else ""
                lines.append(f"  {i}. {task['title']}{company}{deadline}")

        if overdue:
            lines.append("")
            lines.append("Overdue Follow-Ups (>7 days):")
            for row in overdue:
                lines.append(f"  - {row['company']} - {row['title']} ({row['days']} days)")

        if failed > 0:
            lines.append("")
            lines.append("Risk Alerts:")
            lines.append(f"  - {failed} application(s) failed to submit today")

        report = "\n".join(lines)
        return report

    finally:
        conn.close()


def generate_weekly_report(db_path: str = DB_PATH) -> str:
    """Generate a weekly progress report."""
    conn = get_connection(db_path)
    today = datetime.utcnow()
    week_start = (today - timedelta(days=7)).strftime("%Y-%m-%d")

    try:
        # This week's stats
        this_week_applied = conn.execute(
            """
            SELECT COUNT(*) as c FROM events
            WHERE event_type = 'application_submitted'
            AND DATE(created_at) >= DATE('now', '-7 days')
            """
        ).fetchone()["c"]

        total_applied = conn.execute(
            "SELECT COUNT(*) as c FROM applications WHERE status != 'NEW'"
        ).fetchone()["c"]

        responses = conn.execute(
            """
            SELECT COUNT(*) as c FROM events
            WHERE event_type = 'email_received'
            AND DATE(created_at) >= DATE('now', '-7 days')
            """
        ).fetchone()["c"]

        interviews = conn.execute(
            """
            SELECT COUNT(*) as c FROM events
            WHERE new_status = 'NEED_ACTION_SCHEDULE'
            AND DATE(created_at) >= DATE('now', '-7 days')
            """
        ).fetchone()["c"]

        rejections = conn.execute(
            """
            SELECT COUNT(*) as c FROM events
            WHERE new_status = 'REJECTED'
            AND DATE(created_at) >= DATE('now', '-7 days')
            """
        ).fetchone()["c"]

        offers = conn.execute(
            """
            SELECT COUNT(*) as c FROM events
            WHERE new_status = 'OFFER'
            AND DATE(created_at) >= DATE('now', '-7 days')
            """
        ).fetchone()["c"]

        # Last week's stats for comparison
        last_week_applied = conn.execute(
            """
            SELECT COUNT(*) as c FROM events
            WHERE event_type = 'application_submitted'
            AND DATE(created_at) >= DATE('now', '-14 days')
            AND DATE(created_at) < DATE('now', '-7 days')
            """
        ).fetchone()["c"]

        # Keyword performance (by job title)
        keyword_perf = conn.execute(
            """
            SELECT
                title,
                COUNT(*) as total,
                SUM(CASE WHEN status NOT IN ('NEW', 'READY_TO_APPLY', 'APPLIED', 'AWAITING_REPLY')
                    THEN 1 ELSE 0 END) as with_response
            FROM applications
            WHERE DATE(found_at) >= DATE('now', '-7 days')
            GROUP BY title
            ORDER BY total DESC
            LIMIT 10
            """
        ).fetchall()

        # Platform performance
        platform_perf = conn.execute(
            """
            SELECT
                platform,
                COUNT(*) as total,
                SUM(CASE WHEN status NOT IN ('NEW', 'READY_TO_APPLY', 'APPLIED', 'AWAITING_REPLY')
                    THEN 1 ELSE 0 END) as with_response
            FROM applications
            WHERE DATE(found_at) >= DATE('now', '-7 days')
            GROUP BY platform
            ORDER BY total DESC
            """
        ).fetchall()

        # Stuck applications
        stuck = conn.execute(
            """
            SELECT company, title, status,
                CAST(julianday('now') - julianday(last_activity) AS INTEGER) as days
            FROM applications
            WHERE status NOT IN ('REJECTED', 'OFFER', 'NEW')
                AND julianday('now') - julianday(last_activity) >= 14
            ORDER BY last_activity ASC
            LIMIT 10
            """
        ).fetchall()

        # Build report
        response_rate = (responses / this_week_applied * 100) if this_week_applied > 0 else 0
        interview_rate = (interviews / this_week_applied * 100) if this_week_applied > 0 else 0

        week_change = this_week_applied - last_week_applied
        change_str = f"+{week_change}" if week_change >= 0 else str(week_change)

        lines = [
            f"=== JobOps Weekly Report (Week of {week_start}) ===",
            "",
            f"Applications this week:     {this_week_applied}",
            f"Total applications:         {total_applied}",
            f"Response rate:              {response_rate:.1f}% ({responses}/{this_week_applied})",
            f"Interview conversions:      {interviews} ({interview_rate:.1f}%)",
            f"Rejections this week:       {rejections}",
            f"Offers:                     {offers}",
            "",
            "Week-over-Week:",
            f"  Applications: {this_week_applied} vs {last_week_applied} ({change_str})",
        ]

        if keyword_perf:
            lines.append("")
            lines.append("Keyword Performance:")
            for row in keyword_perf:
                pct = (row["with_response"] / row["total"] * 100) if row["total"] > 0 else 0
                lines.append(
                    f"  \"{row['title']}\": {row['total']} applied, "
                    f"{row['with_response']} responses ({pct:.1f}%)"
                )

        if platform_perf:
            lines.append("")
            lines.append("Platform Performance:")
            for row in platform_perf:
                pct = (row["with_response"] / row["total"] * 100) if row["total"] > 0 else 0
                lines.append(
                    f"  {row['platform']}: {row['total']} applied, "
                    f"{row['with_response']} responses ({pct:.1f}%)"
                )

        if stuck:
            lines.append("")
            lines.append("Stuck Applications (>14 days, non-terminal):")
            for row in stuck:
                lines.append(
                    f"  - {row['company']} - {row['title']} "
                    f"({row['days']} days in {row['status']})"
                )

        report = "\n".join(lines)
        return report

    finally:
        conn.close()


def save_report(report: str, report_type: str = "daily") -> str:
    """Save report to logs directory."""
    os.makedirs(LOGS_DIR, exist_ok=True)
    date_str = datetime.utcnow().strftime("%Y%m%d")
    filename = f"report_{report_type}_{date_str}.md"
    filepath = os.path.join(LOGS_DIR, filename)

    with open(filepath, "w") as f:
        f.write(report)

    return filepath


if __name__ == "__main__":
    import sys

    report_type = sys.argv[1] if len(sys.argv) > 1 else "daily"

    if report_type == "weekly":
        report = generate_weekly_report()
    else:
        report = generate_daily_report()

    print(report)
    path = save_report(report, report_type)
    print(f"\nSaved to: {path}")
