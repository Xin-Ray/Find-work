# JobOps Skill

## Overview

**JobOps** is a multi-agent recruiting operations skill that automates the full
job application lifecycle. It coordinates 6 specialized agents through a shared
SQLite database and a deterministic state machine.

## Activation

This skill activates when the user requests any of the following:
- "Find jobs" / "Search for positions"
- "Apply to jobs" / "Submit applications"
- "Check my email" / "What's new in my inbox"
- "Follow up" / "Draft a reply"
- "Give me a report" / "What's my pipeline status"
- "Tailor my resume for [job]"

## Orchestration Logic

```
on "find jobs":
    route → JobFinder
    JobFinder writes NEW records to applications table

on "tailor resume" or batch_prepare:
    for each application WHERE status = 'NEW':
        route → DocTailor
        DocTailor transitions NEW → READY_TO_APPLY

on "apply" or batch_apply:
    for each application WHERE status = 'READY_TO_APPLY':
        route → AutoApply
        AutoApply transitions READY_TO_APPLY → APPLIED
        (on confirmation email) → AWAITING_REPLY

on gmail_event:
    route → GmailWatcher
    GmailWatcher classifies email and updates status:
        → NEED_ACTION_REPLY
        → NEED_ACTION_SCHEDULE
        → NEED_ACTION_DOCS
        → REJECTED
        → OFFER

on status = NEED_ACTION_*:
    route → FollowUp
    FollowUp drafts response, creates task with pending_approval
    (on human approval + send) → AWAITING_REPLY

on cron_daily or "report":
    route → Reporter
    Reporter reads database and generates report

on cron_followup_check (every 6 hours):
    query applications WHERE status = 'AWAITING_REPLY'
        AND last_activity < now() - interval '7 days'
    for each overdue:
        route → FollowUp (proactive follow-up)
```

## Database

All agents share state through `db/jobops.sqlite`. See `db/schema.sql` for
the full schema.

### Key Tables
- `applications` — One row per job application, tracks current status
- `events` — Immutable log of all events (emails, state changes, actions)
- `tasks` — Actionable items (drafts to approve, retries needed, etc.)
- `contacts` — Recruiter/HR contact information per company

## Configuration

Global settings are in `../../config/settings.yaml`:
- Job search keywords, locations, levels
- Gmail account and label filters
- Auto-send whitelist (empty by default)
- Rate limits and scheduling

## File Locations

| File | Purpose |
|------|---------|
| `prompts/jobfinder.md` | JobFinder agent instructions |
| `prompts/autoapply.md` | AutoApply agent instructions |
| `prompts/doctailor.md` | DocTailor agent instructions |
| `prompts/gmailwatcher.md` | GmailWatcher agent instructions |
| `prompts/followup.md` | FollowUp agent instructions |
| `prompts/reporter.md` | Reporter agent instructions |
| `db/schema.sql` | Database schema |
| `db/jobops.sqlite` | Runtime database (gitignored) |
| `templates/cover_base.md` | Cover letter template |
| `templates/followup_templates.md` | Follow-up email templates |
| `scripts/db_init.py` | Database initialization |
| `scripts/state_machine.py` | State transition logic |
| `scripts/gmail_classifier.py` | Email classification |
| `scripts/report_generator.py` | Report generation |
| `scripts/browser_apply.py` | Browser automation helper |
| `logs/` | Runtime logs (gitignored) |
