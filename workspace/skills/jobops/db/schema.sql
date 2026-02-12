-- JobOps Database Schema
-- Initialize with: sqlite3 jobops.sqlite < schema.sql

PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- =============================================================================
-- applications: One row per job application
-- =============================================================================
CREATE TABLE IF NOT EXISTS applications (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    company         TEXT NOT NULL,
    title           TEXT NOT NULL,
    url             TEXT UNIQUE NOT NULL,
    platform        TEXT CHECK(platform IN (
                        'greenhouse', 'lever', 'workday', 'linkedin',
                        'indeed', 'company_site', 'other'
                    )) DEFAULT 'other',
    location        TEXT,
    remote           INTEGER DEFAULT 0,  -- 0=onsite, 1=remote, 2=hybrid
    visa_sponsorship INTEGER DEFAULT 0,  -- 0=unknown, 1=yes, 2=no
    level           TEXT,                -- Junior, Mid, Senior, Staff, etc.
    salary_min      INTEGER,
    salary_max      INTEGER,
    jd_summary      TEXT,                -- Summarized job description
    match_score     REAL,                -- 0.0 - 1.0 relevance score

    status          TEXT NOT NULL DEFAULT 'NEW' CHECK(status IN (
                        'NEW',
                        'READY_TO_APPLY',
                        'APPLIED',
                        'AWAITING_REPLY',
                        'NEED_ACTION_REPLY',
                        'NEED_ACTION_SCHEDULE',
                        'NEED_ACTION_DOCS',
                        'REJECTED',
                        'OFFER'
                    )),

    -- Tailored documents (references/paths)
    tailored_resume   TEXT,
    tailored_cover    TEXT,

    -- Application evidence
    applied_at        DATETIME,
    screenshot_path   TEXT,
    confirmation_id   TEXT,

    -- Metadata
    found_at          DATETIME DEFAULT (datetime('now')),
    last_activity     DATETIME DEFAULT (datetime('now')),
    notes             TEXT,

    created_at        DATETIME DEFAULT (datetime('now')),
    updated_at        DATETIME DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status);
CREATE INDEX IF NOT EXISTS idx_applications_company ON applications(company);
CREATE INDEX IF NOT EXISTS idx_applications_last_activity ON applications(last_activity);

-- =============================================================================
-- events: Immutable log of everything that happens
-- =============================================================================
CREATE TABLE IF NOT EXISTS events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id  INTEGER REFERENCES applications(id),
    event_type      TEXT NOT NULL CHECK(event_type IN (
                        'status_change',
                        'email_received',
                        'email_sent',
                        'application_submitted',
                        'application_failed',
                        'document_tailored',
                        'follow_up_drafted',
                        'follow_up_sent',
                        'manual_note',
                        'system_error'
                    )),
    old_status      TEXT,
    new_status      TEXT,
    details         TEXT,           -- JSON blob with event-specific data
    email_subject   TEXT,
    email_from      TEXT,
    email_message_id TEXT,          -- Gmail message ID for dedup
    created_at      DATETIME DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_events_application_id ON events(application_id);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
CREATE INDEX IF NOT EXISTS idx_events_email_message_id ON events(email_message_id);

-- =============================================================================
-- tasks: Actionable items for human or agent
-- =============================================================================
CREATE TABLE IF NOT EXISTS tasks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id  INTEGER REFERENCES applications(id),
    task_type       TEXT NOT NULL CHECK(task_type IN (
                        'approve_draft',
                        'review_resume',
                        'retry_application',
                        'manual_apply',
                        'resolve_captcha',
                        'provide_document',
                        'schedule_interview',
                        'review_offer',
                        'custom'
                    )),
    status          TEXT NOT NULL DEFAULT 'pending' CHECK(status IN (
                        'pending',
                        'pending_approval',
                        'approved',
                        'completed',
                        'cancelled'
                    )),
    priority        INTEGER DEFAULT 5,  -- 1 (highest) to 10 (lowest)
    title           TEXT NOT NULL,
    description     TEXT,
    draft_content   TEXT,               -- For email drafts
    deadline        DATETIME,
    assigned_agent  TEXT,               -- Which agent created this
    created_at      DATETIME DEFAULT (datetime('now')),
    completed_at    DATETIME,
    updated_at      DATETIME DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_application_id ON tasks(application_id);
CREATE INDEX IF NOT EXISTS idx_tasks_priority ON tasks(priority);

-- =============================================================================
-- contacts: Recruiter / HR contact info per company
-- =============================================================================
CREATE TABLE IF NOT EXISTS contacts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id  INTEGER REFERENCES applications(id),
    name            TEXT,
    email           TEXT,
    role            TEXT,               -- Recruiter, Hiring Manager, HR, etc.
    company         TEXT,
    linkedin_url    TEXT,
    notes           TEXT,
    last_contacted  DATETIME,
    created_at      DATETIME DEFAULT (datetime('now')),
    updated_at      DATETIME DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_contacts_email ON contacts(email);
CREATE INDEX IF NOT EXISTS idx_contacts_company ON contacts(company);

-- =============================================================================
-- Triggers: Auto-update timestamps
-- =============================================================================
CREATE TRIGGER IF NOT EXISTS trg_applications_updated
    AFTER UPDATE ON applications
    BEGIN
        UPDATE applications SET updated_at = datetime('now') WHERE id = NEW.id;
    END;

CREATE TRIGGER IF NOT EXISTS trg_tasks_updated
    AFTER UPDATE ON tasks
    BEGIN
        UPDATE tasks SET updated_at = datetime('now') WHERE id = NEW.id;
    END;

CREATE TRIGGER IF NOT EXISTS trg_contacts_updated
    AFTER UPDATE ON contacts
    BEGIN
        UPDATE contacts SET updated_at = datetime('now') WHERE id = NEW.id;
    END;

-- =============================================================================
-- Views: Convenient queries
-- =============================================================================
CREATE VIEW IF NOT EXISTS v_pipeline_summary AS
SELECT
    status,
    COUNT(*) as count,
    MIN(last_activity) as oldest_activity,
    MAX(last_activity) as newest_activity
FROM applications
GROUP BY status
ORDER BY
    CASE status
        WHEN 'OFFER' THEN 1
        WHEN 'NEED_ACTION_SCHEDULE' THEN 2
        WHEN 'NEED_ACTION_REPLY' THEN 3
        WHEN 'NEED_ACTION_DOCS' THEN 4
        WHEN 'AWAITING_REPLY' THEN 5
        WHEN 'APPLIED' THEN 6
        WHEN 'READY_TO_APPLY' THEN 7
        WHEN 'NEW' THEN 8
        WHEN 'REJECTED' THEN 9
    END;

CREATE VIEW IF NOT EXISTS v_pending_tasks AS
SELECT
    t.id as task_id,
    t.task_type,
    t.title,
    t.priority,
    t.deadline,
    a.company,
    a.title as job_title,
    a.status as app_status
FROM tasks t
LEFT JOIN applications a ON t.application_id = a.id
WHERE t.status IN ('pending', 'pending_approval')
ORDER BY t.priority ASC, t.deadline ASC;

CREATE VIEW IF NOT EXISTS v_overdue_followups AS
SELECT
    id,
    company,
    title,
    status,
    last_activity,
    CAST(julianday('now') - julianday(last_activity) AS INTEGER) as days_since_activity
FROM applications
WHERE status = 'AWAITING_REPLY'
    AND julianday('now') - julianday(last_activity) >= 7
ORDER BY last_activity ASC;

CREATE VIEW IF NOT EXISTS v_daily_stats AS
SELECT
    DATE(created_at) as date,
    COUNT(*) FILTER (WHERE event_type = 'application_submitted') as applied,
    COUNT(*) FILTER (WHERE event_type = 'email_received') as emails_received,
    COUNT(*) FILTER (WHERE new_status = 'REJECTED') as rejections,
    COUNT(*) FILTER (WHERE new_status = 'OFFER') as offers,
    COUNT(*) FILTER (WHERE new_status LIKE 'NEED_ACTION_%') as actions_needed
FROM events
GROUP BY DATE(created_at)
ORDER BY date DESC;
