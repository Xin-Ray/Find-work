# JobOps Tools & Capabilities

## Available Tools

### 1. Browser Control
**Used by**: AutoApply
**Capability**: Full Chromium browser automation via OpenClaw browser control.
- Navigate to URLs
- Fill form fields (text, dropdowns, checkboxes, radio buttons)
- Upload files (resume PDF)
- Take screenshots for evidence
- Click buttons and submit forms
- Detect CAPTCHA / verification challenges and pause for HITL

**Restrictions**:
- Only navigate to known job application URLs from the database
- Never enter credentials for third-party accounts without explicit user approval
- Rate limit: max 10 applications per hour to avoid platform rate-limiting

### 2. Gmail API (Pub/Sub)
**Used by**: GmailWatcher
**Capability**: Real-time email monitoring via Gmail Pub/Sub watch.
- Receive push notifications for new emails
- Read email headers (From, Subject, Date)
- Read email body (text/html)
- List emails by label
- Search emails by query

**Restrictions**:
- Read-only access (no sending, no deleting, no modifying)
- Only process emails in configured watch labels
- Sensitive content (attachments, links) logged but not auto-opened

### 3. Email Draft (Gmail API)
**Used by**: FollowUp
**Capability**: Create email drafts in Gmail.
- Create draft replies to existing threads
- Create new draft emails
- Attach documents to drafts

**Restrictions**:
- HITL by default: drafts require human approval before sending
- Auto-send only for explicitly whitelisted domains
- All drafts logged in the tasks table

### 4. SQLite Database
**Used by**: All agents
**Capability**: Local SQLite database for persistent state.
- Read/write application records
- Read/write event logs
- Read/write task queue
- Read/write contact information
- Query with full SQL support

**Location**: `workspace/skills/jobops/db/jobops.sqlite`
**Schema**: `workspace/skills/jobops/db/schema.sql`

### 5. File System
**Used by**: DocTailor, AutoApply, Reporter
**Capability**: Read and write files within the workspace.
- Read templates (resume, cover letter)
- Write tailored documents
- Write logs and reports
- Read configuration files

**Restrictions**:
- Scoped to `workspace/` directory only
- Cannot access files outside the workspace
- Log files are gitignored and stay local

### 6. Web Search / Scraping
**Used by**: JobFinder
**Capability**: Search job boards and career pages.
- Search via job board APIs where available
- Scrape career pages (with polite rate limiting)
- Parse job descriptions

**Restrictions**:
- Respect robots.txt
- Max 50 requests per search session
- Cache results for 24 hours to avoid redundant requests

### 7. Cron Scheduling
**Used by**: Orchestrator (triggers JobFinder, Reporter)
**Capability**: Schedule recurring tasks.
- Daily job search (configurable time)
- Daily report at 8 PM
- Weekly report on Sunday
- Periodic follow-up checks (every 6 hours)

---

## Permission Matrix

| Tool | JobFinder | DocTailor | AutoApply | GmailWatcher | FollowUp | Reporter |
|------|-----------|-----------|-----------|--------------|----------|----------|
| Browser Control | - | - | RW | - | - | - |
| Gmail Read | - | - | - | R | R | - |
| Gmail Draft | - | - | - | - | W | - |
| SQLite DB | W (apps) | RW | RW | RW | RW | R |
| File System | - | RW (templates) | R (resume) | - | - | W (reports) |
| Web Search | R | - | - | - | - | - |
| Cron | trigger | - | - | trigger | trigger | trigger |

R = Read, W = Write, RW = Read+Write, `-` = No access
