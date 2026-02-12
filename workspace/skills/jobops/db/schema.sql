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
                        'indeed', 'company_site', 'boss_zhipin',
                        'liepin', 'zhilian', '51job', 'lagou', 'other'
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
                        'system_error',
                        'boss_chat_sent',
                        'boss_chat_received',
                        'boss_greeting_sent',
                        'boss_resume_exchanged',
                        'boss_interview_invited'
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

-- =============================================================================
-- BOSS直聘 Chat Support Tables
-- =============================================================================

-- =============================================================================
-- boss_jobs: Jobs discovered on BOSS直聘 (extends applications with BOSS-specific data)
-- =============================================================================
CREATE TABLE IF NOT EXISTS boss_jobs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id  INTEGER REFERENCES applications(id),

    -- BOSS直聘-specific identifiers
    boss_job_id     TEXT UNIQUE,             -- BOSS platform internal job ID
    boss_company_id TEXT,                    -- BOSS platform company ID
    boss_hr_id      TEXT,                    -- HR's user ID on BOSS

    -- HR info
    hr_name         TEXT,
    hr_title        TEXT,                    -- e.g. "HR经理", "技术总监"
    hr_online       INTEGER DEFAULT 0,       -- 0=unknown, 1=online, 2=offline
    hr_active_time  TEXT,                    -- Last active time shown on BOSS

    -- Job details from BOSS
    salary_text     TEXT,                    -- e.g. "25-50K·16薪"
    experience_req  TEXT,                    -- e.g. "3-5年"
    education_req   TEXT,                    -- e.g. "本科"
    company_size    TEXT,                    -- e.g. "100-499人"
    company_stage   TEXT,                    -- e.g. "B轮", "已上市"
    company_industry TEXT,                   -- e.g. "人工智能"
    job_tags        TEXT,                    -- JSON array of tags

    -- Chat state
    chat_status     TEXT NOT NULL DEFAULT 'NOT_STARTED' CHECK(chat_status IN (
                        'NOT_STARTED',       -- Haven't greeted yet
                        'GREETING_SENT',     -- 打招呼已发送
                        'IN_CONVERSATION',   -- 正在聊天
                        'EXCHANGED_INFO',    -- 已交换联系方式/简历
                        'INTERVIEW_SCHEDULED', -- 约面试
                        'HR_NO_REPLY',       -- HR已读不回/未回复
                        'NOT_SUITABLE',      -- 不合适
                        'BLOCKED'            -- 被拉黑或不可联系
                    )),

    greeted_at      DATETIME,
    last_chat_at    DATETIME,

    created_at      DATETIME DEFAULT (datetime('now')),
    updated_at      DATETIME DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_boss_jobs_chat_status ON boss_jobs(chat_status);
CREATE INDEX IF NOT EXISTS idx_boss_jobs_boss_job_id ON boss_jobs(boss_job_id);
CREATE INDEX IF NOT EXISTS idx_boss_jobs_application_id ON boss_jobs(application_id);

-- =============================================================================
-- chat_messages: All messages exchanged on BOSS直聘
-- =============================================================================
CREATE TABLE IF NOT EXISTS chat_messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    boss_job_id     TEXT REFERENCES boss_jobs(boss_job_id),

    -- Message content
    direction       TEXT NOT NULL CHECK(direction IN ('sent', 'received')),
    message_type    TEXT NOT NULL DEFAULT 'text' CHECK(message_type IN (
                        'text',              -- 普通文字消息
                        'greeting',          -- 打招呼消息
                        'resume',            -- 简历附件
                        'image',             -- 图片
                        'system',            -- 系统消息（如"对方已查看简历"）
                        'exchange_phone',    -- 交换手机号
                        'exchange_wechat',   -- 交换微信
                        'interview_invite'   -- 面试邀请
                    )),
    content         TEXT NOT NULL,
    content_html    TEXT,                    -- Raw HTML if available

    -- AI generation metadata
    ai_generated    INTEGER DEFAULT 0,       -- 1 if AI generated this message
    ai_model        TEXT,                    -- Which model generated the reply
    ai_confidence   REAL,                    -- 0.0-1.0 confidence in reply quality
    approved        INTEGER DEFAULT 0,       -- 1 if user approved before sending
    auto_sent       INTEGER DEFAULT 0,       -- 1 if auto-sent without user approval

    -- BOSS platform metadata
    boss_msg_id     TEXT,                    -- Platform message ID for dedup
    read_by_hr      INTEGER DEFAULT 0,       -- 1 if HR has read this message

    created_at      DATETIME DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_boss_job_id ON chat_messages(boss_job_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_direction ON chat_messages(direction);
CREATE INDEX IF NOT EXISTS idx_chat_messages_boss_msg_id ON chat_messages(boss_msg_id);

-- =============================================================================
-- chat_strategies: Per-job conversation strategy generated by AI
-- =============================================================================
CREATE TABLE IF NOT EXISTS chat_strategies (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    boss_job_id     TEXT UNIQUE REFERENCES boss_jobs(boss_job_id),

    -- AI-generated strategy
    greeting_msg    TEXT,                    -- 定制打招呼话术
    talking_points  TEXT,                    -- JSON array of key points to mention
    questions_to_ask TEXT,                   -- JSON array of questions to ask HR
    salary_strategy TEXT,                    -- How to handle salary discussion
    deal_breakers   TEXT,                    -- JSON array of things to watch out for
    tone            TEXT DEFAULT 'professional', -- professional, casual, enthusiastic

    -- Match analysis
    match_reasons   TEXT,                    -- JSON: why this job matches
    concerns        TEXT,                    -- JSON: potential concerns

    generated_at    DATETIME DEFAULT (datetime('now')),
    updated_at      DATETIME DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_chat_strategies_boss_job_id ON chat_strategies(boss_job_id);

-- =============================================================================
-- Triggers for BOSS tables
-- =============================================================================
CREATE TRIGGER IF NOT EXISTS trg_boss_jobs_updated
    AFTER UPDATE ON boss_jobs
    BEGIN
        UPDATE boss_jobs SET updated_at = datetime('now') WHERE id = NEW.id;
    END;

CREATE TRIGGER IF NOT EXISTS trg_chat_strategies_updated
    AFTER UPDATE ON chat_strategies
    BEGIN
        UPDATE chat_strategies SET updated_at = datetime('now') WHERE id = NEW.id;
    END;

-- =============================================================================
-- BOSS-specific views
-- =============================================================================
CREATE VIEW IF NOT EXISTS v_boss_chat_summary AS
SELECT
    bj.chat_status,
    COUNT(*) as count,
    MAX(bj.last_chat_at) as latest_chat
FROM boss_jobs bj
GROUP BY bj.chat_status
ORDER BY
    CASE bj.chat_status
        WHEN 'INTERVIEW_SCHEDULED' THEN 1
        WHEN 'IN_CONVERSATION' THEN 2
        WHEN 'EXCHANGED_INFO' THEN 3
        WHEN 'GREETING_SENT' THEN 4
        WHEN 'NOT_STARTED' THEN 5
        WHEN 'HR_NO_REPLY' THEN 6
        WHEN 'NOT_SUITABLE' THEN 7
        WHEN 'BLOCKED' THEN 8
    END;

CREATE VIEW IF NOT EXISTS v_boss_active_chats AS
SELECT
    bj.boss_job_id,
    bj.hr_name,
    bj.hr_title,
    a.company,
    a.title as job_title,
    bj.salary_text,
    bj.chat_status,
    bj.last_chat_at,
    (SELECT content FROM chat_messages cm
     WHERE cm.boss_job_id = bj.boss_job_id
     ORDER BY cm.created_at DESC LIMIT 1) as last_message,
    (SELECT direction FROM chat_messages cm
     WHERE cm.boss_job_id = bj.boss_job_id
     ORDER BY cm.created_at DESC LIMIT 1) as last_msg_direction,
    (SELECT COUNT(*) FROM chat_messages cm
     WHERE cm.boss_job_id = bj.boss_job_id) as total_messages
FROM boss_jobs bj
LEFT JOIN applications a ON bj.application_id = a.id
WHERE bj.chat_status IN ('IN_CONVERSATION', 'GREETING_SENT', 'EXCHANGED_INFO')
ORDER BY bj.last_chat_at DESC;

CREATE VIEW IF NOT EXISTS v_boss_needs_reply AS
SELECT
    bj.boss_job_id,
    bj.hr_name,
    a.company,
    a.title as job_title,
    cm.content as hr_last_message,
    cm.created_at as hr_msg_time,
    CAST((julianday('now') - julianday(cm.created_at)) * 24 AS INTEGER) as hours_since_reply
FROM boss_jobs bj
LEFT JOIN applications a ON bj.application_id = a.id
INNER JOIN chat_messages cm ON cm.boss_job_id = bj.boss_job_id
    AND cm.direction = 'received'
    AND cm.id = (
        SELECT id FROM chat_messages
        WHERE boss_job_id = bj.boss_job_id
        ORDER BY created_at DESC LIMIT 1
    )
WHERE bj.chat_status IN ('IN_CONVERSATION', 'GREETING_SENT')
ORDER BY cm.created_at ASC;
