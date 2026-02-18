# 任务：构建 AI 求职自动化多智能体系统 (JobOps)

## 目标

在 OpenClaw 工作区中构建一个 **7 个 Agent 协作** 的求职自动化系统，覆盖从岗位发现、简历定制、自动投递、邮件追踪、跟进回复、数据报告到 **BOSS直聘 AI 聊天** 的完整求职生命周期。

---

## 系统架构

```
┌───────────────────────────────────────────────────────────────────┐
│                      JobOps Orchestrator                          │
│                 (State Machine + Task Router)                      │
├──────────┬───────────┬────────────┬──────────┬──────────┬────────┤
│ JobFinder│ AutoApply │GmailWatcher│ FollowUp │ Reporter │BossChat│
│ (搜岗位) │ (自动投递) │ (邮件监控)  │ (跟进回复) │(数据报告) │(直聘AI) │
└────┬─────┴─────┬─────┴──────┬─────┴─────┬────┴────┬─────┴───┬───┘
     │           │            │           │         │         │
     ▼           ▼            ▼           ▼         ▼         ▼
  Job Boards  Browser     Gmail API   Email Draft Dashboard  BOSS直聘
  & APIs      Control     Pub/Sub     (HITL)     & Reports  Chrome CDP
```

所有 Agent 通过共享的 **SQLite 数据库** 通信，遵循确定性的 **状态机** 管理申请流程。

---

## 7 个 Agent 详细定义

### Agent 1: JobFinder（岗位发现）

**职责**: 搜索招聘网站，发现匹配的岗位，录入数据库
**触发**: 每日定时 (cron) 或手动
**权限**: 只读 Web 访问，数据库写入（仅 applications 表）

**行为**:
- 按关键词、地点、签证、经验等级搜索 Greenhouse、Lever、LinkedIn、Indeed 等平台
- 每个匹配岗位创建一条 `applications` 记录，状态为 `NEW`
- 记录：公司、职位、URL、平台类型、JD 摘要、匹配分数
- 按 URL 或公司+职位去重
- **只发现，不投递**

---

### Agent 2: DocTailor（简历定制）

**职责**: 根据 JD 定制简历和求职信
**触发**: 申请状态为 `NEW` 时，由用户触发
**权限**: 读模板、读 JD、写定制文档

**行为**:
- 读取基础简历和求职信模板
- 根据目标岗位的 JD，生成定制版简历摘要和求职信
- 存储定制文档引用到数据库
- 状态流转: `NEW` → `READY_TO_APPLY`
- 默认半自动：生成后先给用户审核

---

### Agent 3: AutoApply（自动投递）

**职责**: 通过浏览器自动化提交申请
**触发**: 申请状态为 `READY_TO_APPLY`
**权限**: 浏览器控制 (Chromium)，数据库读写，截图

**行为**:
- 打开申请 URL，识别平台 (Greenhouse/Lever/Workday/LinkedIn/其他)
- 自动填写表单：姓名、邮箱、电话、简历上传、求职信
- 遇到 CAPTCHA/验证/复杂问题 → 暂停，请求人工介入 (HITL)
- 成功: `READY_TO_APPLY` → `APPLIED`，记录截图和时间戳
- 失败: 保持状态，创建重试任务
- 频率限制: 每小时最多 10 次投递

**平台检测支持**:
- Greenhouse, Lever: 全自动
- Workday, LinkedIn: 半自动 (需 HITL)
- BOSS直聘: 由 BossChat Agent 处理
- 猎聘、智联、51job、拉勾: 需 HITL

---

### Agent 4: GmailWatcher（邮件监控）

**职责**: 实时监控 Gmail，分类邮件，更新申请状态
**触发**: Gmail Pub/Sub webhook 或轮询
**权限**: Gmail 只读，数据库写入

**邮件分类**:
- `interview_invite` → `NEED_ACTION_SCHEDULE`
- `document_request` → `NEED_ACTION_DOCS`
- `reply_needed` → `NEED_ACTION_REPLY`
- `rejection` → `REJECTED`
- `offer` → `OFFER`
- `confirmation` → `AWAITING_REPLY`
- `irrelevant` → 忽略

**行为**:
- 通过发件人域名、公司名、职位关键词匹配到已有申请
- 每封邮件写入 events 表
- 未匹配到已有申请 → 创建新记录并标记人工审核

---

### Agent 5: FollowUp（跟进回复）

**职责**: 起草跟进邮件和回复
**触发**: 申请进入 `NEED_ACTION_*` 状态，或超时未回复
**权限**: 数据库读写，Gmail 草稿创建（默认**不自动发送**）

**行为**:
- `NEED_ACTION_REPLY`: 起草专业回复
- `NEED_ACTION_SCHEDULE`: 起草面试排期回复
- `NEED_ACTION_DOCS`: 起草文档确认回复
- 超过 7 天 `AWAITING_REPLY`: 起草礼貌跟进
- **核心**: 默认 HITL，所有草稿存入 tasks 表，状态 `pending_approval`，用户批准后才发送
- 可配置白名单域名启用自动发送

---

### Agent 6: Reporter（数据报告）

**职责**: 生成进度报告和分析
**触发**: 每日 8PM、每周日，或手动
**权限**: 数据库只读

**报告内容**:
- **日报**: 新申请数、状态分布、优先行动项、风险预警
- **周报**: 周同比趋势、响应率、面试转化率、关键词效果分析、策略建议
- 标记卡住的申请 (>14 天无活动)

---

### Agent 7: BossChat（BOSS直聘 AI 聊天）⭐ 核心新功能

**职责**: 在 BOSS直聘 上自动与 HR 聊天
**触发**: 手动 ("打招呼"/"回复HR") 或定时监控
**权限**: Chrome CDP 浏览器控制，数据库全读写

#### 连接方式
- 通过 Chrome 远程调试端口 (--remote-debugging-port=9222) 连接用户的真实浏览器
- 用户必须已经登录 BOSS直聘，系统不存储任何凭据

#### 三种操作模式

| 模式 | 行为 | 风险 |
|------|------|------|
| `manual` (默认) | AI 生成文字，用户自己复制粘贴 | 零风险 |
| `semi_auto` (推荐) | AI 填入输入框，用户点击发送 | 极低 |
| `full_auto` (需明确开启) | AI 自动发送 | 中等 |

#### 工作流 1: 批量打招呼

1. 浏览 BOSS 搜索结果或推荐岗位
2. 对每个岗位:
   - 抓取岗位详情 (职位、公司、薪资、JD、HR 信息)
   - 保存到 `boss_jobs` 表
   - **生成个性化打招呼消息** (不超过100字)，必须:
     - 提及一个与 JD 匹配的具体技术能力
     - 根据 HR 身份调整语气 (技术负责人 vs HR)
     - 以问题或行动号召结尾
     - 绝不使用千篇一律的模板
   - 按模式发送或展示
   - 更新 `chat_status` → `GREETING_SENT`

3. 频率限制: 每小时最多 20 次打招呼，操作间隔 5-15 秒随机

#### 工作流 2: 回复 HR 消息

1. 导航到聊天页面 (`/web/geek/chat`)
2. 扫描聊天列表的未读消息
3. 对每个未读对话:
   - 读取完整聊天记录
   - **分类 HR 消息意图**:
     - 面试邀请 → 表达期待，确认时间格式
     - 要简历 → 同意发送，突出 1-2 个亮点
     - 聊薪资 → 早期阶段委婉转移，后期给区间
     - 问经验 → 挑最相关的项目，配数据
     - 到岗时间 → 如实回答
     - 交换联系方式 → **必须 HITL，绝不自动发**
     - 拒绝 → 礼貌感谢
   - 生成上下文回复
   - 按模式发送或展示

#### 工作流 3: 主动跟进

- 每 6 小时检查一次
- 打招呼后 48 小时无回复 → 标记 `HR_NO_REPLY` (BOSS上不追问)
- 聊天中断超过 24 小时 → 生成跟进消息

#### 聊天状态机

```
NOT_STARTED → GREETING_SENT          (发了打招呼)
GREETING_SENT → IN_CONVERSATION      (HR 回复了)
GREETING_SENT → HR_NO_REPLY          (48h 没回)
IN_CONVERSATION → EXCHANGED_INFO     (交换了简历/联系方式)
IN_CONVERSATION → INTERVIEW_SCHEDULED (约了面试)
IN_CONVERSATION → NOT_SUITABLE       (不合适)
ANY → BLOCKED                        (被拉黑/无法联系)
```

#### 语言和语气

- 默认中文 (简体)
- 专业但自然，像真人聊天
- **避免**: 过于正式 ("鄙人")、千篇一律、过多感叹号/emoji
- **好的示例**:
  - "看到贵司在做大模型落地，我之前在XX做过类似的RAG系统，处理过千万级文档检索，可以聊聊吗？"
  - "张总好，注意到这个岗位需要Agent开发经验，我最近刚好用LangGraph做了一套多智能体系统，很感兴趣"

---

## 数据库设计 (SQLite)

### 表 1: applications (申请记录)

```sql
- id, company, title, url (UNIQUE), platform, location, remote, level
- salary_min, salary_max, jd_summary, match_score
- status: NEW → READY_TO_APPLY → APPLIED → AWAITING_REPLY → NEED_ACTION_* → REJECTED/OFFER
- tailored_resume, tailored_cover, applied_at, screenshot_path
- platform 支持: greenhouse, lever, workday, linkedin, indeed, boss_zhipin, liepin, zhilian, 51job, lagou, other
```

### 表 2: events (事件日志)

```sql
- id, application_id (FK), event_type, old_status, new_status, details (JSON)
- event_type: status_change, email_received/sent, application_submitted/failed,
              boss_chat_sent, boss_chat_received, boss_greeting_sent,
              boss_resume_exchanged, boss_interview_invited
```

### 表 3: tasks (待办任务)

```sql
- id, application_id (FK), task_type, status, priority, title, description
- task_type: approve_draft, review_resume, retry_application, manual_apply,
             resolve_captcha, provide_document, schedule_interview, review_offer
- status: pending → pending_approval → approved → completed/cancelled
```

### 表 4: contacts (联系人)

```sql
- id, application_id (FK), name, email, role, company, linkedin_url
```

### 表 5: boss_jobs (BOSS直聘专用) ⭐

```sql
- id, application_id (FK)
- boss_job_id (UNIQUE), boss_company_id, boss_hr_id
- hr_name, hr_title, hr_online, hr_active_time
- salary_text ("25-50K·16薪"), experience_req, education_req
- company_size, company_stage, company_industry, job_tags (JSON)
- chat_status: NOT_STARTED / GREETING_SENT / IN_CONVERSATION / EXCHANGED_INFO
               / INTERVIEW_SCHEDULED / HR_NO_REPLY / NOT_SUITABLE / BLOCKED
- greeted_at, last_chat_at
```

### 表 6: chat_messages (聊天记录) ⭐

```sql
- id, boss_job_id (FK)
- direction: sent / received
- message_type: text / greeting / resume / image / system / exchange_phone / exchange_wechat / interview_invite
- content, content_html
- ai_generated (bool), ai_model, ai_confidence, approved (bool), auto_sent (bool)
- boss_msg_id (去重用), read_by_hr (bool)
```

### 表 7: chat_strategies (聊天策略) ⭐

```sql
- id, boss_job_id (FK, UNIQUE)
- greeting_msg (定制打招呼话术)
- talking_points (JSON: 要聊的重点)
- questions_to_ask (JSON: 要问HR的问题)
- salary_strategy (薪资策略)
- deal_breakers (JSON: 注意事项)
- tone: professional / casual / enthusiastic
- match_reasons (JSON), concerns (JSON)
```

### 关键视图

- `v_pipeline_summary`: 按状态统计申请数
- `v_pending_tasks`: 待处理任务列表
- `v_overdue_followups`: 超过7天未回复的申请
- `v_daily_stats`: 每日统计
- `v_boss_chat_summary`: BOSS 聊天状态统计
- `v_boss_active_chats`: 活跃聊天列表 (含最后一条消息)
- `v_boss_needs_reply`: HR 发了消息等我们回复的对话

---

## 申请状态机

```
NEW → READY_TO_APPLY → APPLIED → AWAITING_REPLY
                                      ↓
                        ┌──────────────┼──────────────┐
                        ↓              ↓              ↓
               NEED_ACTION_REPLY  NEED_ACTION_SCHEDULE  NEED_ACTION_DOCS
                        │              │              │
                        └──────────────┼──────────────┘
                                       ↓
                                 AWAITING_REPLY (回环)
                                       ↓
                              REJECTED 或 OFFER (终态)

特殊: BOSS直聘 可以 NEW → APPLIED (通过打招呼直接进入聊天)
```

---

## 配置项 (settings.yaml)

```yaml
# 海外平台搜索
job_search:
  keywords: [primary: [...], secondary: [...], exclude: [...]]
  locations: [...]
  visa_sponsorship: true
  levels: [Mid, Senior]

# Gmail
gmail:
  account: "xxx@gmail.com"
  watch_labels: [INBOX, job-applications]

# BOSS直聘
boss_zhipin:
  chrome_debug_port: 9222
  mode: "semi_auto"              # manual / semi_auto / full_auto
  search_keywords: ["AI工程师", "大模型工程师", "LLM工程师", "算法工程师"]
  city_codes: ["101010100", "101020100", "101280600"]  # 北京、上海、深圳
  salary_range: {min: 25, max: 60}
  experience: "3-5年"
  rate_limits:
    max_greetings_per_hour: 20
    max_messages_per_hour: 60
    min_delay_seconds: 5
  greeting: {max_length: 100, tone: professional, language: zh}
  filters:
    exclude_titles: ["实习", "Intern"]
    skip_inactive_hr_days: 7

# 个人信息
profile:
  first_name, last_name, email, phone, linkedin_url, github_url
  resume_path: "templates/resume_base.pdf"
  # BOSS直聘专用
  name_zh: ""              # 中文名
  current_role_zh: ""      # 当前职位
  experience_summary_zh: ""# 经验摘要
  key_skills_zh: []        # 核心技能
  wechat_id: ""            # 微信号 (HITL 才发)
  notice_period: ""        # 离职周期
```

---

## 安全红线

1. **HITL 为默认**: 所有邮件发送和消息发送都需用户批准，除非明确配置自动
2. **绝不自动发送联系方式**: 手机、微信、邮箱等个人信息必须用户确认
3. **绝不存储凭据**: 不存密码、不存 Cookie、不存 Session Token
4. **频率控制**: 严格遵守各平台限制，BOSS 上宁可慢也不要触发风控
5. **CAPTCHA/验证 → 立即停止**: 任何验证挑战都暂停并通知用户
6. **薪资不自动发具体数字**: 只能 AI 起草范围，用户确认后发
7. **日志 gitignore**: 运行日志可能含 PII，不入版本控制
8. **不安装第三方插件**: 只信任自己的 workspace skill

---

## 浏览器自动化技术方案 (BossChat)

### BOSS直聘 网页版关键 CSS 选择器

```javascript
// 聊天列表
".chat-item" / "[class*='chat-item']"           // 聊天条目
".chat-item .name"                               // HR 名称
".chat-item .last-msg"                           // 最后消息预览
".chat-item .unread"                             // 未读标记

// 聊天窗口
".chat-message" / "[class*='message-item']"      // 消息气泡
".msg-content" / "[class*='msg-content']"        // 消息内容
".chat-input textarea"                           // 输入框
".btn-send" / "[class*='btn-send']"              // 发送按钮

// 岗位详情
".job-title", ".salary", ".company-name"         // 基本信息
".boss-name", ".boss-title"                      // HR 信息
".job-detail .text"                              // JD 内容
".btn-startchat"                                 // 立即沟通按钮
```

### HR 消息意图分类 (正则匹配)

```python
patterns = {
    "interview_invite": [r"面试", r"约.*时间", r"方便.*聊", r"电话.*沟通"],
    "ask_resume":       [r"简历", r"resume", r"CV", r"发.*份"],
    "ask_salary":       [r"期望.*薪", r"薪资.*期望", r"多少[kK]"],
    "ask_experience":   [r"经验", r"做过", r"项目", r"技术栈"],
    "ask_availability": [r"到岗", r"在职", r"离职", r"入职"],
    "exchange_contact": [r"微信", r"手机", r"电话", r"联系方式"],
    "rejection":        [r"不太合适", r"不太匹配", r"暂时不考虑"],
}
```

### 系统消息检测

```python
system_patterns = [
    (r"已查看.*简历",     "resume_viewed"),
    (r"对方已读",         "read"),
    (r"以上是打招呼内容", "greeting_separator"),
    (r"对方.*不感兴趣",   "not_interested"),
    (r"操作太频繁",       "rate_limited"),  # → 暂停30分钟
]
```

---

## 文件结构

```
workspace/
├── AGENTS.md                          # 7个Agent定义 + 路由规则
├── TOOLS.md                           # 工具能力 + 权限矩阵
├── SOUL.md                            # 系统身份 + 安全规则
├── config/
│   └── settings.yaml                  # 全局配置
└── skills/
    └── jobops/
        ├── SKILL.md                   # 技能入口 + 编排逻辑
        ├── prompts/
        │   ├── jobfinder.md
        │   ├── autoapply.md
        │   ├── doctailor.md
        │   ├── gmailwatcher.md
        │   ├── followup.md
        │   ├── reporter.md
        │   └── bosschat.md            # BOSS直聘聊天Agent提示词
        ├── db/
        │   └── schema.sql             # 完整数据库Schema (7张表)
        ├── templates/
        │   ├── cover_base.md
        │   ├── followup_templates.md
        │   └── boss_chat_templates.md # 打招呼/回复/跟进模板
        ├── scripts/
        │   ├── db_init.py
        │   ├── state_machine.py
        │   ├── gmail_classifier.py
        │   ├── report_generator.py
        │   ├── browser_apply.py       # 平台检测 + 表单填充
        │   └── boss_chat.py           # BOSS直聘浏览器自动化
        └── logs/                      # gitignored
```

---

## 路由规则

```
用户说 "find jobs"        → JobFinder
用户说 "tailor resume"    → DocTailor
申请状态 READY_TO_APPLY   → AutoApply
Gmail 新邮件              → GmailWatcher
申请状态 NEED_ACTION_*    → FollowUp
用户说 "report"           → Reporter
用户说 "打招呼/回复HR"     → BossChat
用户说 "搜索BOSS"         → BossChat
定时触发                  → 对应 Agent
歧义                     → 询问用户
```
