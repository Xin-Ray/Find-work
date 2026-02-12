#!/usr/bin/env python3
"""
JobOps Browser Application Helper

Provides platform-specific form filling strategies for job applications.
Designed to work with OpenClaw's browser control capabilities.
"""

import json
import os
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(SCRIPT_DIR, "..", "db", "jobops.sqlite")
LOGS_DIR = os.path.join(SCRIPT_DIR, "..", "logs")


class Platform(str, Enum):
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    WORKDAY = "workday"
    LINKEDIN = "linkedin"
    INDEED = "indeed"
    BOSS_ZHIPIN = "boss_zhipin"
    LIEPIN = "liepin"
    ZHILIAN = "zhilian"
    JOB_51 = "51job"
    LAGOU = "lagou"
    COMPANY_SITE = "company_site"
    OTHER = "other"


class ApplyResult(str, Enum):
    SUCCESS = "success"
    FAILURE = "failure"
    HITL_NEEDED = "hitl_needed"


@dataclass
class ApplicantProfile:
    """User's application data."""
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    phone: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    website_url: str = ""
    resume_path: str = ""
    location: str = ""
    visa_status: str = ""
    years_experience: int = 0


@dataclass
class FormField:
    """Represents a form field to fill."""
    selector: str
    field_type: str  # text, file, select, checkbox, radio, textarea
    label: str
    value: str
    filled: bool = False
    error: str = ""


@dataclass
class ApplyLog:
    """Log entry for an application attempt."""
    application_id: int
    company: str
    title: str
    url: str
    platform: str
    timestamp: str = ""
    result: str = ""
    screenshot_path: str = ""
    error: str = ""
    fields_filled: list[str] = field(default_factory=list)
    fields_skipped: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0

    def to_json(self) -> str:
        return json.dumps(self.__dict__)


# Platform-specific selectors for common fields
PLATFORM_SELECTORS = {
    Platform.GREENHOUSE: {
        "form": "#application-form, form.application-form, div.application form",
        "first_name": "#first_name, input[name*='first_name'], input[autocomplete='given-name']",
        "last_name": "#last_name, input[name*='last_name'], input[autocomplete='family-name']",
        "email": "#email, input[name*='email'], input[type='email']",
        "phone": "#phone, input[name*='phone'], input[type='tel']",
        "resume": "input[type='file'][name*='resume'], input[type='file']",
        "cover_letter": "textarea[name*='cover_letter'], #cover_letter",
        "linkedin": "input[name*='linkedin'], input[placeholder*='LinkedIn']",
        "submit": "input[type='submit'], button[type='submit'], button.btn-submit",
    },
    Platform.LEVER: {
        "form": "form.application-form, .posting-page form",
        "first_name": "input[name='name']",  # Lever often uses full name
        "email": "input[name='email'], input[type='email']",
        "phone": "input[name='phone'], input[type='tel']",
        "resume": "input[type='file']",
        "cover_letter": "textarea[name*='comments'], textarea.additional-info",
        "linkedin": "input[name*='urls[LinkedIn]'], input[placeholder*='LinkedIn']",
        "submit": "button[type='submit'], .postings-btn-submit",
    },
    Platform.WORKDAY: {
        "form": "div[data-automation-id='jobApplicationPage'] form",
        "note": "WORKDAY_REQUIRES_HITL: Multi-step wizard, login required",
    },
    Platform.LINKEDIN: {
        "form": ".jobs-easy-apply-modal form",
        "note": "LINKEDIN_REQUIRES_HITL: Easy Apply modal, rate limits apply",
    },
}


def detect_platform(url: str) -> Platform:
    """Detect the application platform from the URL."""
    url_lower = url.lower()

    if "greenhouse.io" in url_lower or "boards.greenhouse" in url_lower:
        return Platform.GREENHOUSE
    elif "lever.co" in url_lower or "jobs.lever" in url_lower:
        return Platform.LEVER
    elif "workday" in url_lower or "myworkdayjobs" in url_lower:
        return Platform.WORKDAY
    elif "linkedin.com" in url_lower:
        return Platform.LINKEDIN
    elif "indeed.com" in url_lower:
        return Platform.INDEED
    elif "zhipin.com" in url_lower or "boss" in url_lower:
        return Platform.BOSS_ZHIPIN
    elif "liepin.com" in url_lower:
        return Platform.LIEPIN
    elif "zhaopin.com" in url_lower:
        return Platform.ZHILIAN
    elif "51job.com" in url_lower:
        return Platform.JOB_51
    elif "lagou.com" in url_lower:
        return Platform.LAGOU
    else:
        return Platform.OTHER


def get_form_fields(platform: Platform, profile: ApplicantProfile) -> list[FormField]:
    """
    Generate a list of form fields to fill based on platform and profile.

    Returns fields with selectors and values ready for browser control.
    """
    selectors = PLATFORM_SELECTORS.get(platform, {})
    fields = []

    if platform in (Platform.WORKDAY, Platform.LINKEDIN, Platform.BOSS_ZHIPIN,
                     Platform.LIEPIN, Platform.ZHILIAN, Platform.JOB_51, Platform.LAGOU):
        # These platforms require HITL or use dedicated agents (e.g., BossChat)
        return []

    if "first_name" in selectors:
        fields.append(FormField(
            selector=selectors["first_name"],
            field_type="text",
            label="First Name",
            value=profile.first_name,
        ))

    if "last_name" in selectors:
        fields.append(FormField(
            selector=selectors["last_name"],
            field_type="text",
            label="Last Name",
            value=profile.last_name,
        ))

    if "email" in selectors:
        fields.append(FormField(
            selector=selectors["email"],
            field_type="text",
            label="Email",
            value=profile.email,
        ))

    if "phone" in selectors:
        fields.append(FormField(
            selector=selectors["phone"],
            field_type="text",
            label="Phone",
            value=profile.phone,
        ))

    if "resume" in selectors and profile.resume_path:
        fields.append(FormField(
            selector=selectors["resume"],
            field_type="file",
            label="Resume",
            value=profile.resume_path,
        ))

    if "linkedin" in selectors and profile.linkedin_url:
        fields.append(FormField(
            selector=selectors["linkedin"],
            field_type="text",
            label="LinkedIn",
            value=profile.linkedin_url,
        ))

    return fields


def should_require_hitl(platform: Platform, url: str) -> tuple[bool, str]:
    """
    Determine if this application requires human-in-the-loop.

    Returns (needs_hitl, reason).
    """
    if platform == Platform.WORKDAY:
        return True, "Workday requires account login and multi-step wizard"
    if platform == Platform.LINKEDIN:
        return True, "LinkedIn Easy Apply has rate limits and security checks"
    if platform == Platform.BOSS_ZHIPIN:
        return True, "BOSS直聘 uses chat-based application — use BossChat agent"
    if platform in (Platform.LIEPIN, Platform.ZHILIAN, Platform.JOB_51, Platform.LAGOU):
        return True, f"{platform.value} requires manual login and platform-specific flow"
    if platform == Platform.OTHER:
        return True, "Unknown platform — manual review recommended"
    return False, ""


def log_application(log: ApplyLog) -> str:
    """Write an application log entry to the JSONL file."""
    os.makedirs(LOGS_DIR, exist_ok=True)
    date_str = datetime.utcnow().strftime("%Y%m%d")
    log_path = os.path.join(LOGS_DIR, f"apply_{date_str}.jsonl")

    log.timestamp = datetime.utcnow().isoformat() + "Z"

    with open(log_path, "a") as f:
        f.write(log.to_json() + "\n")

    return log_path


def update_application_after_apply(
    application_id: int,
    result: ApplyResult,
    screenshot_path: str = "",
    error: str = "",
    db_path: str = DB_PATH,
) -> None:
    """Update the application record after an apply attempt."""
    conn = sqlite3.connect(db_path)
    try:
        now = datetime.utcnow().isoformat()

        if result == ApplyResult.SUCCESS:
            conn.execute(
                """
                UPDATE applications
                SET status = 'APPLIED', applied_at = ?, screenshot_path = ?,
                    last_activity = ?
                WHERE id = ?
                """,
                (now, screenshot_path, now, application_id),
            )
            conn.execute(
                """
                INSERT INTO events (application_id, event_type, old_status, new_status, details)
                VALUES (?, 'application_submitted', 'READY_TO_APPLY', 'APPLIED', ?)
                """,
                (application_id, json.dumps({"screenshot": screenshot_path})),
            )

        elif result == ApplyResult.FAILURE:
            conn.execute(
                """
                INSERT INTO events (application_id, event_type, details)
                VALUES (?, 'application_failed', ?)
                """,
                (application_id, json.dumps({"error": error})),
            )
            conn.execute(
                """
                INSERT INTO tasks (application_id, task_type, status, priority, title, description)
                VALUES (?, 'retry_application', 'pending', 3, ?, ?)
                """,
                (
                    application_id,
                    f"Retry application #{application_id}",
                    f"Application failed: {error}",
                ),
            )

        elif result == ApplyResult.HITL_NEEDED:
            conn.execute(
                """
                INSERT INTO tasks (application_id, task_type, status, priority, title, description)
                VALUES (?, 'manual_apply', 'pending', 2, ?, ?)
                """,
                (
                    application_id,
                    f"Manual apply needed for #{application_id}",
                    f"Reason: {error}",
                ),
            )

        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    # Self-test: platform detection
    test_urls = [
        "https://boards.greenhouse.io/company/jobs/12345",
        "https://jobs.lever.co/company/abc-def",
        "https://company.wd5.myworkdayjobs.com/en-US/careers",
        "https://www.linkedin.com/jobs/view/12345",
        "https://www.zhipin.com/job_detail/abc123.html",
        "https://www.liepin.com/job/abc123.shtml",
        "https://company.com/careers/apply",
    ]

    print("Platform Detection Test")
    print("=" * 60)
    for url in test_urls:
        platform = detect_platform(url)
        hitl, reason = should_require_hitl(platform, url)
        hitl_str = f" [HITL: {reason}]" if hitl else ""
        print(f"  {platform.value:15s} ← {url}{hitl_str}")
