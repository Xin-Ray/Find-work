#!/usr/bin/env python3
"""
JobOps BOSS直聘 Chat Automation

Connects to user's Chrome browser via remote debugging port to interact with
BOSS直聘 (zhipin.com). Supports:
- Monitoring chat messages from HRs
- Generating AI-powered greeting messages
- Auto-filling reply boxes (with user confirmation by default)
- Tracking conversation state and extracting job/HR info

Architecture:
- Uses Chrome DevTools Protocol (CDP) via the remote debugging port
- User must start Chrome with: --remote-debugging-port=9222
- This ensures we use the user's REAL browser session (already logged in)
- No cookie theft, no credential storage — just browser automation

Safety:
- Default mode is SEMI_AUTO: AI fills the reply box, user clicks send
- MANUAL mode: AI generates reply, user copies and pastes
- FULL_AUTO mode: AI sends automatically (opt-in only, use with caution)
"""

import json
import os
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(SCRIPT_DIR, "..", "db", "jobops.sqlite")
LOGS_DIR = os.path.join(SCRIPT_DIR, "..", "logs")


# =============================================================================
# Enums & Data Classes
# =============================================================================


class ChatMode(str, Enum):
    """How the BossChat agent interacts with the chat interface."""
    MANUAL = "manual"           # AI generates text, user copies/pastes
    SEMI_AUTO = "semi_auto"     # AI fills reply box, user clicks send
    FULL_AUTO = "full_auto"     # AI sends automatically (opt-in, risky)


class ChatStatus(str, Enum):
    """BOSS直聘 conversation states."""
    NOT_STARTED = "NOT_STARTED"
    GREETING_SENT = "GREETING_SENT"
    IN_CONVERSATION = "IN_CONVERSATION"
    EXCHANGED_INFO = "EXCHANGED_INFO"
    INTERVIEW_SCHEDULED = "INTERVIEW_SCHEDULED"
    HR_NO_REPLY = "HR_NO_REPLY"
    NOT_SUITABLE = "NOT_SUITABLE"
    BLOCKED = "BLOCKED"


class MessageType(str, Enum):
    TEXT = "text"
    GREETING = "greeting"
    RESUME = "resume"
    IMAGE = "image"
    SYSTEM = "system"
    EXCHANGE_PHONE = "exchange_phone"
    EXCHANGE_WECHAT = "exchange_wechat"
    INTERVIEW_INVITE = "interview_invite"


@dataclass
class BossJobInfo:
    """Job information scraped from BOSS直聘."""
    boss_job_id: str = ""
    boss_company_id: str = ""
    boss_hr_id: str = ""
    company: str = ""
    title: str = ""
    salary_text: str = ""
    location: str = ""
    experience_req: str = ""
    education_req: str = ""
    hr_name: str = ""
    hr_title: str = ""
    hr_online: int = 0
    company_size: str = ""
    company_stage: str = ""
    company_industry: str = ""
    job_tags: list[str] = field(default_factory=list)
    jd_text: str = ""
    url: str = ""


@dataclass
class ChatMessage:
    """A single chat message."""
    boss_job_id: str
    direction: str          # "sent" or "received"
    message_type: str       # MessageType value
    content: str
    content_html: str = ""
    ai_generated: bool = False
    boss_msg_id: str = ""
    timestamp: str = ""


@dataclass
class ChatContext:
    """Full context for AI to generate a reply."""
    job: BossJobInfo
    messages: list[ChatMessage]
    strategy: Optional[dict] = None
    user_profile: Optional[dict] = None


# =============================================================================
# CSS Selectors for BOSS直聘 Web UI
# =============================================================================

BOSS_SELECTORS = {
    # Chat page (zhipin.com/web/geek/chat)
    "chat_list": {
        "container": ".chat-list, [class*='chat-list']",
        "item": ".chat-item, [class*='chat-item']",
        "item_name": ".chat-item .name, [class*='chat-item'] [class*='name']",
        "item_company": ".chat-item .company, [class*='chat-item'] [class*='company']",
        "item_last_msg": ".chat-item .last-msg, [class*='chat-item'] [class*='last-msg']",
        "item_time": ".chat-item .time, [class*='chat-item'] [class*='time']",
        "unread_badge": ".chat-item .unread, [class*='chat-item'] [class*='unread']",
    },
    "chat_window": {
        "container": ".chat-conversation, [class*='chat-conversation']",
        "messages": ".chat-message, [class*='message-item']",
        "msg_content": ".msg-content, [class*='msg-content'], [class*='text']",
        "msg_time": ".msg-time, [class*='msg-time']",
        "msg_self": ".chat-message.self, [class*='message-item'][class*='self']",
        "msg_other": ".chat-message.other, [class*='message-item'][class*='other']",
        "input_box": ".chat-input textarea, [class*='chat-input'] textarea, .chat-editor textarea",
        "send_button": ".btn-send, [class*='btn-send'], button[class*='send']",
    },
    # Job detail page
    "job_detail": {
        "title": ".job-title, .name h1, [class*='job-title']",
        "salary": ".job-salary, .salary, [class*='salary']",
        "tags": ".job-tags .tag, [class*='tag-list'] span",
        "company": ".company-name, [class*='company-name']",
        "hr_name": ".boss-name, [class*='boss-name']",
        "hr_title": ".boss-title, [class*='boss-title']",
        "jd": ".job-detail .text, .job-sec-text, [class*='job-detail']",
        "info_items": ".job-info .info-item, [class*='job-info'] [class*='info-item']",
        "greet_button": ".btn-startchat, [class*='btn-startchat'], .btn-greet",
    },
    # Job list page
    "job_list": {
        "container": ".job-list, [class*='search-job-result']",
        "item": ".job-card-wrapper, [class*='job-card']",
        "item_title": ".job-name, [class*='job-name']",
        "item_salary": ".job-salary, .salary, [class*='salary']",
        "item_company": ".company-name, [class*='company-name']",
        "item_link": "a[href*='/job_detail/']",
    },
}

# URLs
BOSS_URLS = {
    "base": "https://www.zhipin.com",
    "chat": "https://www.zhipin.com/web/geek/chat",
    "search": "https://www.zhipin.com/web/geek/job",
    "job_detail": "https://www.zhipin.com/job_detail/{job_id}.html",
    "recommend": "https://www.zhipin.com/web/geek/recommend",
}


# =============================================================================
# Browser Interaction Helpers
# =============================================================================


def get_chrome_debug_url(port: int = 9222) -> str:
    """Get Chrome DevTools WebSocket URL for remote debugging."""
    return f"http://localhost:{port}"


def build_navigation_script(url: str) -> str:
    """Generate JS to navigate to a URL."""
    return f"window.location.href = '{url}';"


def build_chat_scrape_script() -> str:
    """
    Generate JavaScript to scrape the current chat window messages.
    Returns JSON array of messages.
    """
    return """
    (function() {
        const messages = [];
        const msgElements = document.querySelectorAll(
            '.chat-message, [class*="message-item"], [class*="msg-bubble"]'
        );

        msgElements.forEach((el, idx) => {
            const isSelf = el.classList.contains('self') ||
                          el.querySelector('[class*="self"]') !== null ||
                          el.closest('[class*="self"]') !== null;

            const contentEl = el.querySelector(
                '.msg-content, [class*="msg-content"], [class*="text"], .text'
            );
            const timeEl = el.querySelector(
                '.msg-time, [class*="msg-time"], [class*="time"]'
            );

            if (contentEl) {
                messages.push({
                    index: idx,
                    direction: isSelf ? 'sent' : 'received',
                    content: contentEl.textContent.trim(),
                    content_html: contentEl.innerHTML,
                    time: timeEl ? timeEl.textContent.trim() : '',
                    type: 'text'
                });
            }
        });

        return JSON.stringify(messages);
    })();
    """


def build_chat_list_scrape_script() -> str:
    """
    Generate JavaScript to scrape the chat list sidebar.
    Returns JSON array of chat contacts.
    """
    return """
    (function() {
        const chats = [];
        const items = document.querySelectorAll(
            '.chat-item, [class*="chat-item"], [class*="conversation-item"]'
        );

        items.forEach((el, idx) => {
            const nameEl = el.querySelector(
                '.name, [class*="name"]'
            );
            const companyEl = el.querySelector(
                '.company, [class*="company"], [class*="info"]'
            );
            const lastMsgEl = el.querySelector(
                '.last-msg, [class*="last-msg"], [class*="preview"]'
            );
            const timeEl = el.querySelector(
                '.time, [class*="time"]'
            );
            const unreadEl = el.querySelector(
                '.unread, [class*="unread"], [class*="badge"]'
            );

            chats.push({
                index: idx,
                name: nameEl ? nameEl.textContent.trim() : '',
                company: companyEl ? companyEl.textContent.trim() : '',
                last_message: lastMsgEl ? lastMsgEl.textContent.trim() : '',
                time: timeEl ? timeEl.textContent.trim() : '',
                has_unread: unreadEl !== null && unreadEl.textContent.trim() !== '',
                unread_count: unreadEl ? parseInt(unreadEl.textContent.trim()) || 0 : 0
            });
        });

        return JSON.stringify(chats);
    })();
    """


def build_job_detail_scrape_script() -> str:
    """
    Generate JavaScript to scrape job detail page.
    Returns JSON object with job info.
    """
    return """
    (function() {
        function getText(selector) {
            const el = document.querySelector(selector);
            return el ? el.textContent.trim() : '';
        }
        function getTexts(selector) {
            return Array.from(document.querySelectorAll(selector))
                       .map(el => el.textContent.trim());
        }

        // Extract job ID from URL
        const urlMatch = window.location.href.match(/job_detail\\/([\\w]+)\\.html/);
        const jobId = urlMatch ? urlMatch[1] : '';

        return JSON.stringify({
            boss_job_id: jobId,
            url: window.location.href,
            title: getText('.job-title, .name h1, [class*="job-title"]'),
            salary: getText('.job-salary, .salary, [class*="salary"]'),
            company: getText('.company-name, [class*="company-name"]'),
            hr_name: getText('.boss-name, [class*="boss-name"]'),
            hr_title: getText('.boss-title, [class*="boss-title"]'),
            jd: getText('.job-detail .text, .job-sec-text, [class*="job-detail"]'),
            tags: getTexts('.job-tags .tag, [class*="tag-list"] span'),
            info_items: getTexts(
                '.job-info .info-item, [class*="job-info"] [class*="info-item"]'
            ),
            location: getText('.job-location, [class*="location"]'),
        });
    })();
    """


def build_fill_chat_input_script(message: str) -> str:
    """Generate JS to fill the chat input box with a message."""
    # Escape the message for safe JS injection
    escaped = json.dumps(message)
    return f"""
    (function() {{
        const textarea = document.querySelector(
            '.chat-input textarea, [class*="chat-input"] textarea, .chat-editor textarea'
        );
        if (!textarea) return JSON.stringify({{success: false, error: 'textarea not found'}});

        // Focus and set value
        textarea.focus();
        textarea.value = {escaped};

        // Trigger input events so BOSS detects the change
        textarea.dispatchEvent(new Event('input', {{bubbles: true}}));
        textarea.dispatchEvent(new Event('change', {{bubbles: true}}));

        // Also try using execCommand for contenteditable divs
        if (textarea.contentEditable === 'true') {{
            document.execCommand('selectAll', false, null);
            document.execCommand('insertText', false, {escaped});
        }}

        return JSON.stringify({{success: true}});
    }})();
    """


def build_click_send_script() -> str:
    """Generate JS to click the send button."""
    return """
    (function() {
        const btn = document.querySelector(
            '.btn-send, [class*="btn-send"], button[class*="send"]'
        );
        if (!btn) return JSON.stringify({success: false, error: 'send button not found'});
        btn.click();
        return JSON.stringify({success: true});
    })();
    """


def build_click_greet_script() -> str:
    """Generate JS to click the '立即沟通' / greet button on a job detail page."""
    return """
    (function() {
        const btn = document.querySelector(
            '.btn-startchat, [class*="btn-startchat"], .btn-greet, ' +
            '[class*="op-btn-chat"], a[ka="job-detail-op-chat"]'
        );
        if (!btn) return JSON.stringify({success: false, error: 'greet button not found'});
        btn.click();
        return JSON.stringify({success: true});
    })();
    """


def build_check_login_script() -> str:
    """Generate JS to check if user is logged in to BOSS直聘."""
    return """
    (function() {
        // Check for login indicators
        const avatarEl = document.querySelector(
            '.user-avatar, [class*="user-avatar"], .nav-user, [class*="nav-user"]'
        );
        const loginBtn = document.querySelector(
            '.btn-login, [class*="btn-login"], a[href*="login"]'
        );

        return JSON.stringify({
            logged_in: avatarEl !== null && loginBtn === null,
            has_avatar: avatarEl !== null,
            has_login_btn: loginBtn !== null
        });
    })();
    """


# =============================================================================
# Database Operations
# =============================================================================


def get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    """Get a database connection."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def upsert_boss_job(job: BossJobInfo, db_path: str = DB_PATH) -> int:
    """Insert or update a BOSS job, also creates a linked application record."""
    conn = get_connection(db_path)
    try:
        now = datetime.utcnow().isoformat()

        # Check if boss_job already exists
        existing = conn.execute(
            "SELECT id, application_id FROM boss_jobs WHERE boss_job_id = ?",
            (job.boss_job_id,),
        ).fetchone()

        if existing:
            # Update existing
            conn.execute(
                """
                UPDATE boss_jobs SET
                    hr_name = COALESCE(NULLIF(?, ''), hr_name),
                    hr_title = COALESCE(NULLIF(?, ''), hr_title),
                    salary_text = COALESCE(NULLIF(?, ''), salary_text),
                    experience_req = COALESCE(NULLIF(?, ''), experience_req),
                    education_req = COALESCE(NULLIF(?, ''), education_req),
                    company_size = COALESCE(NULLIF(?, ''), company_size),
                    company_stage = COALESCE(NULLIF(?, ''), company_stage),
                    company_industry = COALESCE(NULLIF(?, ''), company_industry),
                    job_tags = COALESCE(NULLIF(?, ''), job_tags)
                WHERE boss_job_id = ?
                """,
                (
                    job.hr_name, job.hr_title, job.salary_text,
                    job.experience_req, job.education_req,
                    job.company_size, job.company_stage, job.company_industry,
                    json.dumps(job.job_tags) if job.job_tags else "",
                    job.boss_job_id,
                ),
            )
            conn.commit()
            return existing["id"]

        # Create application record first
        url = job.url or f"https://www.zhipin.com/job_detail/{job.boss_job_id}.html"
        cursor = conn.execute(
            """
            INSERT INTO applications (company, title, url, platform, location, jd_summary, status)
            VALUES (?, ?, ?, 'boss_zhipin', ?, ?, 'NEW')
            """,
            (job.company, job.title, url, job.location, job.jd_text),
        )
        application_id = cursor.lastrowid

        # Create boss_job record
        cursor = conn.execute(
            """
            INSERT INTO boss_jobs (
                application_id, boss_job_id, boss_company_id, boss_hr_id,
                hr_name, hr_title, salary_text, experience_req, education_req,
                company_size, company_stage, company_industry, job_tags
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                application_id, job.boss_job_id, job.boss_company_id, job.boss_hr_id,
                job.hr_name, job.hr_title, job.salary_text,
                job.experience_req, job.education_req,
                job.company_size, job.company_stage, job.company_industry,
                json.dumps(job.job_tags) if job.job_tags else "[]",
            ),
        )

        conn.commit()
        return cursor.lastrowid

    finally:
        conn.close()


def save_chat_message(msg: ChatMessage, db_path: str = DB_PATH) -> int:
    """Save a chat message to the database."""
    conn = get_connection(db_path)
    try:
        # Dedup check
        if msg.boss_msg_id:
            existing = conn.execute(
                "SELECT id FROM chat_messages WHERE boss_msg_id = ?",
                (msg.boss_msg_id,),
            ).fetchone()
            if existing:
                return existing["id"]

        cursor = conn.execute(
            """
            INSERT INTO chat_messages (
                boss_job_id, direction, message_type, content, content_html,
                ai_generated, boss_msg_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg.boss_job_id, msg.direction, msg.message_type,
                msg.content, msg.content_html,
                1 if msg.ai_generated else 0,
                msg.boss_msg_id,
            ),
        )

        # Update boss_job last_chat_at
        conn.execute(
            "UPDATE boss_jobs SET last_chat_at = datetime('now') WHERE boss_job_id = ?",
            (msg.boss_job_id,),
        )

        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def update_chat_status(
    boss_job_id: str, new_status: str, db_path: str = DB_PATH
) -> None:
    """Update the chat status for a BOSS job."""
    conn = get_connection(db_path)
    try:
        conn.execute(
            "UPDATE boss_jobs SET chat_status = ? WHERE boss_job_id = ?",
            (new_status, boss_job_id),
        )
        conn.commit()
    finally:
        conn.close()


def save_chat_strategy(
    boss_job_id: str, strategy: dict, db_path: str = DB_PATH
) -> None:
    """Save an AI-generated chat strategy for a job."""
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO chat_strategies (
                boss_job_id, greeting_msg, talking_points, questions_to_ask,
                salary_strategy, deal_breakers, tone, match_reasons, concerns
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                boss_job_id,
                strategy.get("greeting_msg", ""),
                json.dumps(strategy.get("talking_points", []), ensure_ascii=False),
                json.dumps(strategy.get("questions_to_ask", []), ensure_ascii=False),
                strategy.get("salary_strategy", ""),
                json.dumps(strategy.get("deal_breakers", []), ensure_ascii=False),
                strategy.get("tone", "professional"),
                json.dumps(strategy.get("match_reasons", []), ensure_ascii=False),
                json.dumps(strategy.get("concerns", []), ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_chat_history(
    boss_job_id: str, limit: int = 50, db_path: str = DB_PATH
) -> list[dict]:
    """Get chat history for a specific BOSS job."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM chat_messages
            WHERE boss_job_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (boss_job_id, limit),
        ).fetchall()
        # Return in chronological order
        return [dict(row) for row in reversed(rows)]
    finally:
        conn.close()


def get_jobs_needing_reply(db_path: str = DB_PATH) -> list[dict]:
    """Get jobs where HR sent the last message and we haven't replied."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT * FROM v_boss_needs_reply").fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_active_chats(db_path: str = DB_PATH) -> list[dict]:
    """Get all active chat conversations."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT * FROM v_boss_active_chats").fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_chat_summary(db_path: str = DB_PATH) -> list[dict]:
    """Get summary of all BOSS chat statuses."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT * FROM v_boss_chat_summary").fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_strategy(boss_job_id: str, db_path: str = DB_PATH) -> Optional[dict]:
    """Get the chat strategy for a job."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM chat_strategies WHERE boss_job_id = ?",
            (boss_job_id,),
        ).fetchone()
        if row:
            result = dict(row)
            # Parse JSON fields
            for field_name in ["talking_points", "questions_to_ask", "deal_breakers",
                               "match_reasons", "concerns"]:
                if result.get(field_name):
                    try:
                        result[field_name] = json.loads(result[field_name])
                    except json.JSONDecodeError:
                        pass
            return result
        return None
    finally:
        conn.close()


# =============================================================================
# Message Classification
# =============================================================================

# Patterns to detect message intent from HR
HR_MESSAGE_PATTERNS = {
    "interview_invite": [
        r"面试", r"约.*时间", r"方便.*聊", r"电话.*沟通",
        r"视频.*面", r"到公司.*聊", r"安排.*面",
        r"interview", r"schedule",
    ],
    "ask_resume": [
        r"简历", r"resume", r"CV", r"发.*份",
        r"看.*简历", r"附件",
    ],
    "ask_salary": [
        r"期望.*薪", r"薪资.*期望", r"期望.*待遇",
        r"salary", r"compensation", r"多少[kK]",
    ],
    "ask_experience": [
        r"经验", r"做过", r"项目", r"经历",
        r"擅长", r"熟悉", r"技术栈",
    ],
    "ask_availability": [
        r"到岗", r"在职", r"离职", r"什么时候.*入职",
        r"available", r"start date",
    ],
    "exchange_contact": [
        r"微信", r"手机", r"电话", r"联系方式",
        r"wechat", r"phone", r"加.*微",
    ],
    "rejection": [
        r"不太合适", r"不太匹配", r"暂时不考虑",
        r"不符合", r"不好意思",
    ],
    "generic_greeting": [
        r"你好", r"hi", r"hello", r"在吗",
        r"了解.*一下", r"看看",
    ],
}


def classify_hr_message(content: str) -> tuple[str, float]:
    """
    Classify an HR message by intent.

    Returns (intent, confidence).
    """
    content_lower = content.lower()
    scores: dict[str, float] = {}

    for intent, patterns in HR_MESSAGE_PATTERNS.items():
        score = 0.0
        for pattern in patterns:
            if re.search(pattern, content_lower):
                score += 1.0 / len(patterns)
        if score > 0:
            scores[intent] = min(score, 1.0)

    if not scores:
        return "unknown", 0.0

    best_intent = max(scores, key=scores.get)
    return best_intent, scores[best_intent]


def detect_system_message(content: str) -> Optional[str]:
    """Detect if a message is a system notification rather than a real message."""
    system_patterns = [
        (r"已查看.*简历", "resume_viewed"),
        (r"对方已读", "read"),
        (r"以上是打招呼内容", "greeting_separator"),
        (r"你已开始.*沟通", "chat_started"),
        (r"对方.*不感兴趣", "not_interested"),
        (r"消息已发送", "message_sent"),
        (r"对方.*很久.*没.*上线", "offline_warning"),
    ]

    for pattern, msg_type in system_patterns:
        if re.search(pattern, content):
            return msg_type

    return None


# =============================================================================
# Greeting & Reply Generation Helpers
# =============================================================================


def build_greeting_context(job: BossJobInfo, profile: dict) -> str:
    """
    Build context string for AI to generate a personalized greeting.
    This is passed to the AI model for reply generation.
    """
    context_parts = [
        "## 岗位信息",
        f"- 公司: {job.company}",
        f"- 职位: {job.title}",
        f"- 薪资: {job.salary_text}",
        f"- 地点: {job.location}",
        f"- 经验要求: {job.experience_req}",
        f"- 学历要求: {job.education_req}",
        f"- HR: {job.hr_name} ({job.hr_title})",
        f"- 公司规模: {job.company_size}",
        f"- 公司阶段: {job.company_stage}",
        f"- 行业: {job.company_industry}",
    ]

    if job.job_tags:
        context_parts.append(f"- 标签: {', '.join(job.job_tags)}")

    if job.jd_text:
        # Truncate long JD
        jd = job.jd_text[:500] + ("..." if len(job.jd_text) > 500 else "")
        context_parts.append(f"\n## 职位描述\n{jd}")

    if profile:
        context_parts.append("\n## 我的信息")
        for key, value in profile.items():
            if value:
                context_parts.append(f"- {key}: {value}")

    return "\n".join(context_parts)


def build_reply_context(
    job: BossJobInfo,
    messages: list[dict],
    strategy: Optional[dict],
    profile: dict,
) -> str:
    """
    Build context string for AI to generate a reply.
    Includes job info, chat history, and strategy.
    """
    parts = [build_greeting_context(job, profile)]

    if strategy:
        parts.append("\n## 聊天策略")
        if strategy.get("talking_points"):
            points = strategy["talking_points"]
            if isinstance(points, str):
                try:
                    points = json.loads(points)
                except json.JSONDecodeError:
                    points = [points]
            parts.append(f"- 要点: {', '.join(points)}")
        if strategy.get("salary_strategy"):
            parts.append(f"- 薪资策略: {strategy['salary_strategy']}")
        if strategy.get("deal_breakers"):
            breakers = strategy["deal_breakers"]
            if isinstance(breakers, str):
                try:
                    breakers = json.loads(breakers)
                except json.JSONDecodeError:
                    breakers = [breakers]
            parts.append(f"- 注意事项: {', '.join(breakers)}")

    if messages:
        parts.append("\n## 聊天记录")
        for msg in messages[-20:]:  # Last 20 messages
            direction = "我" if msg.get("direction") == "sent" else "HR"
            content = msg.get("content", "")
            parts.append(f"[{direction}]: {content}")

    return "\n".join(parts)


# =============================================================================
# Rate Limiting
# =============================================================================


class RateLimiter:
    """Simple in-memory rate limiter for BOSS interactions."""

    def __init__(
        self,
        max_greetings_per_hour: int = 20,
        max_messages_per_hour: int = 60,
        min_delay_seconds: int = 5,
    ):
        self.max_greetings_per_hour = max_greetings_per_hour
        self.max_messages_per_hour = max_messages_per_hour
        self.min_delay_seconds = min_delay_seconds
        self._greeting_times: list[float] = []
        self._message_times: list[float] = []
        self._last_action: float = 0

    def can_greet(self) -> tuple[bool, str]:
        """Check if we can send another greeting."""
        now = time.time()
        cutoff = now - 3600  # 1 hour window
        self._greeting_times = [t for t in self._greeting_times if t > cutoff]

        if len(self._greeting_times) >= self.max_greetings_per_hour:
            return False, f"已达到每小时{self.max_greetings_per_hour}次打招呼限制"

        if now - self._last_action < self.min_delay_seconds:
            return False, f"操作间隔不足{self.min_delay_seconds}秒"

        return True, ""

    def can_message(self) -> tuple[bool, str]:
        """Check if we can send another message."""
        now = time.time()
        cutoff = now - 3600
        self._message_times = [t for t in self._message_times if t > cutoff]

        if len(self._message_times) >= self.max_messages_per_hour:
            return False, f"已达到每小时{self.max_messages_per_hour}条消息限制"

        if now - self._last_action < self.min_delay_seconds:
            return False, f"操作间隔不足{self.min_delay_seconds}秒"

        return True, ""

    def record_greeting(self) -> None:
        now = time.time()
        self._greeting_times.append(now)
        self._last_action = now

    def record_message(self) -> None:
        now = time.time()
        self._message_times.append(now)
        self._last_action = now


# =============================================================================
# Chat Log
# =============================================================================


def log_chat_action(
    action: str,
    boss_job_id: str,
    details: dict,
) -> str:
    """Write a chat action log entry."""
    os.makedirs(LOGS_DIR, exist_ok=True)
    date_str = datetime.utcnow().strftime("%Y%m%d")
    log_path = os.path.join(LOGS_DIR, f"boss_chat_{date_str}.jsonl")

    entry = {
        "action": action,
        "boss_job_id": boss_job_id,
        "timestamp": datetime.utcnow().isoformat() + "Z",
        **details,
    }

    with open(log_path, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    return log_path


# =============================================================================
# Self-Test
# =============================================================================


if __name__ == "__main__":
    print("BOSS直聘 Chat Automation — Self-Test")
    print("=" * 60)

    # Test message classification
    test_messages = [
        "你好，看了你的简历觉得很不错，方便聊一下吗？",
        "请问你的期望薪资是多少？",
        "可以发一份简历给我看看吗？",
        "我们想约你下周一面试，方便吗？",
        "加个微信方便沟通",
        "不好意思，这个岗位暂时不太匹配",
        "你之前做过什么项目？",
        "最快什么时候能到岗？",
    ]

    print("\n消息分类测试:")
    for msg in test_messages:
        intent, conf = classify_hr_message(msg)
        print(f"  [{intent:20s} {conf:.1f}] {msg}")

    # Test system message detection
    system_msgs = [
        "对方已查看你的简历",
        "你好，我想了解一下你的情况",
        "以上是打招呼内容",
    ]

    print("\n系统消息检测:")
    for msg in system_msgs:
        result = detect_system_message(msg)
        label = result if result else "normal_message"
        print(f"  [{label:20s}] {msg}")

    # Test rate limiter
    limiter = RateLimiter(max_greetings_per_hour=3)
    print("\n频率限制测试:")
    for i in range(5):
        can, reason = limiter.can_greet()
        print(f"  尝试 {i+1}: {'允许' if can else '拒绝'} {reason}")
        if can:
            limiter.record_greeting()

    print("\n✓ 自检完成")
