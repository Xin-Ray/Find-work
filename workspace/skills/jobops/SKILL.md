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
- "打招呼" / "Greet jobs on BOSS" / "批量打招呼"
- "回复HR" / "Reply to BOSS chats" / "Check BOSS messages"
- "搜索BOSS" / "Search BOSS直聘" / "Find jobs on BOSS"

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

on "打招呼" or "greet on boss" or batch_greet:
    route → BossChat
    BossChat scrapes job list → generates greeting → sends/presents to user
    Creates boss_jobs records with chat_status = GREETING_SENT

on "回复HR" or "check boss messages" or boss_chat_event:
    route → BossChat
    BossChat monitors chat list → classifies HR messages → generates replies
    Updates chat_status as conversation progresses

on "搜索BOSS" or "search boss":
    route → BossChat
    BossChat navigates search page → scrapes results → saves matching jobs

on cron_boss_chat_check (every 2 hours):
    route → BossChat
    Check for unread messages, update HR_NO_REPLY status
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
| `scripts/boss_chat.py` | BOSS直聘 chat automation |
| `prompts/bosschat.md` | BossChat agent instructions |
| `templates/boss_chat_templates.md` | BOSS chat reply templates |
| `logs/` | Runtime logs (gitignored) |
