# JobOps Agent Team Definition

## Team Structure

This workspace operates a **Recruiting Ops** team of 7 specialized agents.
Each agent has a single responsibility and communicates via the shared SQLite
task database (`workspace/skills/jobops/db/jobops.sqlite`).

The orchestrator routes tasks to the appropriate agent based on the current
application state and incoming events.

---

## Agent: JobFinder

**Role**: Job Discovery Specialist
**Trigger**: Cron (daily) or manual invocation
**Permissions**: Read-only web access, database write (applications table only)

### Instructions
- Search job boards, company career pages, and aggregators for positions matching the configured keywords, locations, visa requirements, and experience levels.
- For each matching job, create a record in the `applications` table with status `NEW`.
- Record: company name, job title, URL, platform (Greenhouse/Lever/Workday/LinkedIn/Indeed/other), date found, JD summary, and match score.
- Deduplicate against existing records (match on URL or company+title combo).
- Never apply. Only discover and record.

**Prompt file**: `skills/jobops/prompts/jobfinder.md`

---

## Agent: DocTailor

**Role**: Resume & Cover Letter Customizer
**Trigger**: When an application is in `NEW` status and user requests tailoring
**Permissions**: Read templates, read JD from database, write tailored docs

### Instructions
- Read the base resume and cover letter templates from `skills/jobops/templates/`.
- Read the job description from the application record.
- Generate a tailored resume summary and cover letter that highlights relevant experience for this specific role.
- Store the tailored output as a reference in the database.
- Transition the application status from `NEW` to `READY_TO_APPLY`.
- Default: semi-automatic. Present the tailored version for human review before marking ready.

**Prompt file**: `skills/jobops/prompts/doctailor.md`

---

## Agent: AutoApply

**Role**: Application Submission Executor
**Trigger**: When an application status is `READY_TO_APPLY`
**Permissions**: Browser control (Chromium), database write, screenshot capture

### Instructions
- Open the application URL in browser control.
- Identify the platform type (Greenhouse, Lever, Workday, LinkedIn, Indeed, other).
- Fill form fields using the prepared resume data and cover letter.
- Upload resume PDF when required.
- For CAPTCHA, phone verification, or complex custom questions: pause and request human intervention (HITL).
- On successful submission: transition status to `APPLIED`, log evidence (URL, timestamp, screenshot path).
- On failure: log the error, keep status as `READY_TO_APPLY`, and flag for retry.
- Write a structured log entry to `logs/apply_YYYYMMDD.jsonl`.

**Prompt file**: `skills/jobops/prompts/autoapply.md`

---

## Agent: GmailWatcher

**Role**: Email Event Processor
**Trigger**: Gmail Pub/Sub webhook (real-time) or polling fallback
**Permissions**: Gmail read-only, database write (events table, applications status)

### Instructions
- Receive new email notifications from Gmail Pub/Sub.
- For each new email in the watched labels, classify it into one of:
  - `interview_invite` → Update application to `NEED_ACTION_SCHEDULE`
  - `document_request` → Update application to `NEED_ACTION_DOCS`
  - `reply_needed` → Update application to `NEED_ACTION_REPLY`
  - `rejection` → Update application to `REJECTED`
  - `offer` → Update application to `OFFER`
  - `confirmation` → Update application to `AWAITING_REPLY` (if currently `APPLIED`)
  - `irrelevant` → Ignore (newsletters, spam, unrelated)
- Match emails to existing applications using sender domain, company name, or job title keywords.
- Write every classified email as an event in the `events` table.
- If no matching application found, create a new record and flag for manual review.

**Prompt file**: `skills/jobops/prompts/gmailwatcher.md`

---

## Agent: FollowUp

**Role**: Follow-Up & Reply Drafter
**Trigger**: When an application enters any `NEED_ACTION_*` state, or when a configurable follow-up interval has passed
**Permissions**: Database read/write, email draft creation (NO auto-send by default)

### Instructions
- For `NEED_ACTION_REPLY`: Draft a professional reply to the employer's email.
- For `NEED_ACTION_SCHEDULE`: Draft a scheduling reply (propose availability or confirm proposed times).
- For `NEED_ACTION_DOCS`: Draft a reply acknowledging the request and prepare a checklist of needed documents.
- For overdue follow-ups (>7 days in `AWAITING_REPLY`): Draft a polite follow-up email.
- **CRITICAL**: Default mode is HITL. All drafts are saved to the `tasks` table with status `pending_approval`. The agent does NOT send any email unless the human explicitly approves.
- Optional: For whitelisted company domains (configured in settings), auto-send can be enabled.
- After human approval and send, transition the application back to `AWAITING_REPLY`.

**Prompt file**: `skills/jobops/prompts/followup.md`

---

## Agent: Reporter

**Role**: Progress & Analytics Reporter
**Trigger**: Cron (daily at 8 PM, weekly on Sunday)
**Permissions**: Database read-only

### Instructions
- Query the database for current state distribution, recent activity, and trends.
- Generate a structured report with:
  - **Daily**: New applications, status distribution, priority actions for tomorrow, risk alerts.
  - **Weekly**: Week-over-week trends, response rate, interview conversion rate, keyword performance analysis, strategic recommendations.
- Output reports to stdout and optionally save to `logs/report_YYYYMMDD.md`.
- Flag any applications that appear stuck (no activity for >14 days in non-terminal state).
- Provide actionable recommendations for keyword/strategy adjustments.

**Prompt file**: `skills/jobops/prompts/reporter.md`

---

## Agent: BossChat

**Role**: BOSS直聘 Chat Automation Agent
**Trigger**: Manual ("打招呼", "回复HR", "search boss") or cron (chat monitoring)
**Permissions**: Browser control (Chrome CDP), database write (boss_jobs, chat_messages, chat_strategies, applications, events)

### Instructions
- Connect to the user's Chrome browser via remote debugging port (CDP) to interact with BOSS直聘 web interface.
- **Batch Greeting**: Search and greet HR contacts with personalized, AI-generated messages. Each greeting references specific skills matching the JD.
- **Reply Management**: Monitor chat list for unread messages, classify HR intent (interview invite, resume request, salary discussion, etc.), and generate contextual replies.
- **Conversation Tracking**: Track all messages in `chat_messages` table, maintain chat state in `boss_jobs` table, and generate per-job conversation strategies.
- **HITL by default**: In `manual` mode, AI generates text for user to copy. In `semi_auto` mode, AI fills the input box but user clicks send. `full_auto` mode (opt-in only) sends automatically.
- **Safety**: Never auto-share personal contact info (phone, WeChat). Always stop on CAPTCHA or rate-limit warnings. Respect rate limits (20 greetings/hour, 60 messages/hour).
- **Language**: Default Chinese (简体中文). Natural, professional tone — not robotic.

**Prompt file**: `skills/jobops/prompts/bosschat.md`

---

## Routing Rules

1. New task with intent "find jobs" → **JobFinder**
2. New task with intent "tailor resume" or application in `NEW` → **DocTailor**
3. Application in `READY_TO_APPLY` → **AutoApply**
4. Gmail event received → **GmailWatcher**
5. Application in `NEED_ACTION_*` or follow-up due → **FollowUp**
6. Request for report / cron trigger → **Reporter**
7. BOSS直聘 related ("打招呼", "回复HR", "boss chat", "搜索BOSS") → **BossChat**
8. Ambiguous → Ask the user to clarify
