# AI Recruiting Agent System (JobOps)

An autonomous multi-agent system that automates the job application lifecycle: from finding positions, to applying, tracking email responses via Gmail, following up, and generating progress reports -- all the way to securing an offer.

## Architecture Overview

The system is built as a **Workspace Skill** (`jobops`) designed for the OpenClaw/clawbot ecosystem. It uses multi-agent routing, browser control, cron scheduling, and Gmail Pub/Sub to create a fully automated recruiting operations pipeline.

```
┌───────────────────────────────────────────────────────────────────┐
│                      JobOps Orchestrator                          │
│                 (State Machine + Task Router)                      │
├──────────┬───────────┬────────────┬──────────┬──────────┬────────┤
│ JobFinder│ AutoApply │GmailWatcher│ FollowUp │ Reporter │BossChat│
│ (Search) │ (Submit)  │ (Monitor)  │ (Draft)  │(Summary) │(直聘AI) │
└────┬─────┴─────┬─────┴──────┬─────┴─────┬────┴────┬─────┴───┬───┘
     │           │            │           │         │         │
     ▼           ▼            ▼           ▼         ▼         ▼
  Job Boards  Browser     Gmail API   Email Draft Dashboard  BOSS直聘
  & APIs      Control     Pub/Sub     (HITL)     & Reports  Chrome CDP
```

## Agent Team (7 Agents)

| Agent | Responsibility | Trigger |
|-------|---------------|---------|
| **JobFinder** | Discover & record matching positions (keywords, location, visa, remote, level) | Cron (daily) or manual |
| **AutoApply** | Submit applications via browser control + evidence logging (URL, screenshot, timestamp) | On `READY_TO_APPLY` status |
| **DocTailor** | Customize resume/cover letter per JD (semi-auto recommended) | Before apply, on demand |
| **GmailWatcher** | Classify incoming emails into events, update application status | Gmail Pub/Sub webhook |
| **FollowUp** | Draft follow-up/reply emails; default requires human approval (HITL) | On `NEED_ACTION_*` status |
| **Reporter** | Generate daily/weekly reports with KPIs, risk alerts, and next actions | Cron (daily 8pm, weekly Sunday) |
| **BossChat** | AI-powered chat on BOSS直聘: personalized greetings, auto-reply to HR, conversation tracking | Manual ("打招呼") or cron |

## Application State Machine

Every application moves through a deterministic state machine:

```
                    ┌──────────┐
                    │   NEW    │
                    └────┬─────┘
                         │ DocTailor customizes resume
                         ▼
                  ┌──────────────┐
                  │READY_TO_APPLY│
                  └──────┬───────┘
                         │ AutoApply submits
                         ▼
                    ┌──────────┐
                    │ APPLIED  │
                    └────┬─────┘
                         │ Confirmation received
                         ▼
                  ┌──────────────┐
                  │AWAITING_REPLY│◄──────────────────────┐
                  └──────┬───────┘                       │
                         │ GmailWatcher classifies       │
              ┌──────────┼──────────┬──────────┐         │
              ▼          ▼          ▼          ▼         │
     ┌────────────┐┌──────────┐┌────────┐┌──────────┐   │
     │NEED_ACTION_││NEED_ACTION││NEED_   ││ REJECTED │   │
     │  REPLY     ││ SCHEDULE ││ACTION_ ││          │   │
     └─────┬──────┘└────┬─────┘│ DOCS   │└──────────┘   │
           │            │      └───┬────┘                │
           │            │          │                     │
           └────────────┴──────────┘                     │
                         │ FollowUp resolves             │
                         └───────────────────────────────┘

                    ┌──────────┐
                    │  OFFER   │  (Goal state)
                    └──────────┘
```

### State Definitions

| State | Description |
|-------|-------------|
| `NEW` | Job discovered, not yet prepared for application |
| `READY_TO_APPLY` | Resume/cover letter tailored, ready to submit |
| `APPLIED` | Application submitted, evidence logged |
| `AWAITING_REPLY` | Waiting for employer response |
| `NEED_ACTION_REPLY` | Received email requiring a response |
| `NEED_ACTION_SCHEDULE` | Interview scheduling needed |
| `NEED_ACTION_DOCS` | Additional documents requested |
| `REJECTED` | Application rejected (terminal) |
| `OFFER` | Offer received (terminal goal) |

## Directory Structure

```
Find-work/
├── README.md                          # This file
├── workspace/
│   ├── AGENTS.md                      # Multi-agent team definition
│   ├── TOOLS.md                       # Tool capabilities & permissions
│   ├── SOUL.md                        # System personality & safety rules
│   ├── config/
│   │   ├── settings.yaml              # Global config (keywords, locations, etc.)
│   │   └── gmail_labels.yaml          # Gmail label/filter mappings
│   └── skills/
│       └── jobops/
│           ├── SKILL.md               # Skill entry point & orchestration
│           ├── prompts/
│           │   ├── jobfinder.md       # JobFinder agent prompt
│           │   ├── autoapply.md       # AutoApply agent prompt
│           │   ├── doctailor.md       # DocTailor agent prompt
│           │   ├── gmailwatcher.md    # GmailWatcher agent prompt
│           │   ├── followup.md        # FollowUp agent prompt
│           │   ├── reporter.md        # Reporter agent prompt
│           │   └── bosschat.md        # BossChat agent prompt (BOSS直聘)
│           ├── db/
│           │   └── schema.sql         # SQLite schema
│           ├── templates/
│           │   ├── cover_base.md      # Cover letter base template
│           │   ├── followup_templates.md  # Follow-up email templates
│           │   └── boss_chat_templates.md # BOSS直聘 chat templates
│           ├── scripts/
│           │   ├── db_init.py         # Initialize SQLite database
│           │   ├── state_machine.py   # Application state transitions
│           │   ├── gmail_classifier.py # Email classification logic
│           │   ├── report_generator.py # Report generation
│           │   ├── browser_apply.py   # Browser-based application helper
│           │   └── boss_chat.py      # BOSS直聘 chat automation
│           └── logs/                  # Runtime logs (gitignored)
│               └── .gitkeep
```

## Quick Start (3-Step MVP)

### Step 1: Initialize the Database

```bash
cd Find-work
python workspace/skills/jobops/scripts/db_init.py
```

This creates `workspace/skills/jobops/db/jobops.sqlite` with all required tables.

### Step 2: Configure Settings

Edit `workspace/config/settings.yaml`:

```yaml
job_search:
  keywords:
    - "ML Engineer"
    - "AI Engineer"
    - "Agent Engineer"
    - "Software Engineer"
  locations:
    - "Remote"
    - "San Francisco, CA"
    - "New York, NY"
  visa_sponsorship: true
  levels:
    - "Mid"
    - "Senior"

gmail:
  account: "your-jobsearch@gmail.com"
  watch_labels:
    - "INBOX"
    - "job-applications"
```

### Step 3: Set Up Gmail Pub/Sub

```bash
# Setup Gmail watch (OpenClaw CLI)
openclaw webhooks gmail setup --account your@email.com

# Start watching
openclaw webhooks gmail run
```

## BOSS直聘 Quick Start

### Prerequisites
1. Chrome browser installed
2. A BOSS直聘 account (already registered)

### Step 1: Start Chrome with Remote Debugging

```bash
# macOS
/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome --remote-debugging-port=9222

# Linux
google-chrome --remote-debugging-port=9222

# Windows
"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222
```

### Step 2: Log in to BOSS直聘

Navigate to `zhipin.com` in the Chrome window and log in manually.

### Step 3: Configure Your Profile

Edit `workspace/config/settings.yaml`:

```yaml
boss_zhipin:
  mode: "semi_auto"            # AI fills reply box, you click send
  search_keywords:
    - "AI工程师"
    - "大模型工程师"

profile:
  name_zh: "你的名字"
  current_role_zh: "AI工程师"
  experience_summary_zh: "3年AI/ML经验，擅长大模型应用开发"
  key_skills_zh: ["LLM", "RAG", "Agent", "Python", "PyTorch"]
```

### Step 4: Start Chatting

```
# Batch greet matching jobs
"帮我在BOSS上打招呼"

# Reply to HR messages
"查看BOSS未读消息"

# Search for specific jobs
"在BOSS上搜AI工程师的岗位"
```

### Chat Modes

| Mode | How it Works | Risk Level |
|------|-------------|-----------|
| `manual` | AI generates text, you copy/paste | Zero risk |
| `semi_auto` | AI fills chat box, you click send | Very low |
| `full_auto` | AI sends automatically | Moderate (opt-in only) |

## Report Format

### Daily Report (8 PM)

```
=== JobOps Daily Report (2026-02-11) ===

New applications today:     8
Total pipeline:             52

Status Distribution:
  Awaiting Reply:          41
  Need Action (Reply):      2
  Need Action (Schedule):   1
  Rejected:                 6
  Offer:                    0

Priority Actions for Tomorrow:
  1. Reply to Company A - document request (deadline: 2/12)
  2. Follow up with Company B HR (day 7 post-apply)
  3. Re-submit 3 failed applications (form validation errors)

Risk Alerts:
  - 3 applications failed to submit (upload errors)
  - Company C deadline closing in 2 days
```

### Weekly Report (Sunday)

```
=== JobOps Weekly Report (Week of 2026-02-09) ===

Applications this week:     37
Response rate:              32.4% (12/37)
Interview conversions:      2 (5.4%)
Rejections:                 6

Keyword Performance:
  "ML Engineer":      8 applied, 3 responses (37.5%)
  "Agent Engineer":   5 applied, 3 responses (60.0%)
  "Data Engineer":    12 applied, 1 response  (8.3%)

Recommendation:
  - Reduce "Data Engineer" keyword weight
  - Increase "Agent Engineer" and "ML Engineer" priority
  - Consider adding "LLM Engineer" as new keyword
```

## Security & Compliance

**This system handles sensitive data (emails, resumes, personal info). Follow these rules strictly:**

1. **Dedicated Gmail Account**: Use a job-search-only Gmail account, or restrict the watcher to specific labels
2. **Minimal Permissions**: Only mount required directories (resumes, templates, database)
3. **Human-in-the-Loop (HITL)**: FollowUp agent drafts emails but does NOT send them automatically. You must approve each outgoing message
4. **No Third-Party Skills**: Only use your own workspace skill. Do not install untrusted third-party skills that could access your email or browser
5. **Credential Isolation**: Never store API keys or passwords in the codebase. Use environment variables or a dedicated secrets manager
6. **Logs are gitignored**: Application logs may contain PII -- they stay local only

## Tech Stack

- **Orchestration**: OpenClaw / clawbot multi-agent routing
- **Browser Automation**: OpenClaw browser control (Chromium)
- **Email Monitoring**: Gmail API + Pub/Sub
- **Database**: SQLite (local, portable, zero-config)
- **Scheduling**: Cron / OpenClaw hooks
- **Language**: Python 3.10+

## Semi-Auto vs Full-Auto

The system defaults to **semi-automatic** mode for safety:

| Action | Default Mode | Can be Full-Auto? |
|--------|-------------|-------------------|
| Find jobs | Auto | Yes |
| Tailor resume | Semi-auto (review before submit) | Yes, with caution |
| Submit application | Semi-auto (browser fills, you confirm) | Greenhouse/Lever only |
| Classify emails | Auto | Yes |
| Draft follow-ups | Semi-auto (draft only, you send) | Domain whitelist only |
| Generate reports | Auto | Yes |
| BOSS打招呼 | Semi-auto (AI fills input, you click send) | Yes, opt-in |
| BOSS回复HR | Semi-auto (AI drafts, you confirm) | Yes, opt-in |
| BOSS分享联系方式 | Manual only (user must type) | **No** |

## License

Private project. All rights reserved.
