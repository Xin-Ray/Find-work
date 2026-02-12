# BOSS直聘 Chat Templates

BossChat agent uses these as starting points, then customizes based on job context.

---

## 1. 打招呼模板 (Greeting Templates)

### 1a. 技术类岗位 — 对技术负责人

**适用**: HR头衔为 CTO、技术总监、架构师、Tech Lead 等

> 看到贵司在做{tech_area}方向，我在{relevant_experience}方面有{years}年经验，之前做过{specific_project}，能聊聊这个岗位的技术栈和团队情况吗？

> {hr_name}好，注意到这个{job_title}需要{key_skill}经验，我最近用{technology}做了{project_result}，对这个方向很感兴趣，方便了解下具体需求吗？

### 1b. 技术类岗位 — 对HR/HRBP

**适用**: HR头衔为 HR、HRBP、招聘经理、人才顾问等

> 你好！对{company}的{job_title}岗位很感兴趣，我有{years}年{field}经验，在{company_highlight}做过{achievement}，期待进一步沟通！

> 看到{company}在招{job_title}，我目前在{current_role_brief}，之前负责过{key_achievement}，很想了解这个岗位的团队和发展空间～

### 1c. AI/ML 岗位专用

> {hr_name}好，看到在招{job_title}，我对{specific_ai_area}很有经验，做过{model_or_system}，在{metric}上达到了{result}，可以聊聊吗？

> 对这个{job_title}岗很感兴趣！我之前做过{project}（{tech_stack}），有{papers_or_patents}相关产出，想详细了解下贵司在这块的规划

### 1d. 创业公司

> {hr_name}好！关注到{company}在做{product_area}，作为{role}有{years}年经验，之前从0到1搭建过{system}，很想了解早期团队的技术方向

### 1e. 大厂/知名企业

> 你好，一直关注{company}在{tech_area}的发展，特别是{specific_product_or_paper}，我在这个方向有{concrete_experience}，希望能加入贡献

---

## 2. 回复模板 (Reply Templates)

### 2a. 回复面试邀请

> 太好了！非常期待面试机会。请问面试的形式是什么？大概多长时间？会和谁聊？我可以提前准备一下

> 好的，谢谢！我这边{available_times}都可以，您看哪个时间方便？另外请问面试会侧重哪些方面？

### 2b. 回复要简历

> 好的，我把简历发您。简单介绍下：{years}年{field}经验，擅长{key_skills}，最近的项目是{recent_project}。PDF版本方便吗？

> 收到，马上发。顺便说下，我在{relevant_area}方面比较突出，{specific_achievement}。还有什么需要补充的信息吗？

### 2c. 回复薪资问题

**早期阶段（还没面试）**：

> 薪资方面我比较灵活，主要看岗位的具体职责和发展空间。方便先了解下这个岗位的团队情况和技术方向吗？

> 我对整体package比较关注，包括base、期权、技术成长空间。能先聊聊岗位细节吗？之后再具体聊薪资会比较有针对性

**后期阶段（已面试/接近offer）**：

> 基于我的经验和市场行情，我的期望在{salary_range}，当然具体可以根据整体package来调整，包括期权、福利等

### 2d. 回复经验/技术问题

> 在{area}方面，我之前在{company}做过{project}，主要负责{responsibilities}。技术栈是{tech_stack}，最终{result/metric}。想了解贵司目前在这块的技术方案是？

> 我比较擅长{skills}。举个例子，在{project}里，我用{approach}解决了{problem}，效果是{metric}。您这边的场景是什么样的？

### 2e. 回复到岗时间

**在职**：

> 我目前在职，正常离职需要{notice_period}交接。如果贵司比较着急的话，我可以尝试提前，大概{min_period}左右

**已离职/可随时入职**：

> 我目前可以随时入职，如果确定的话最快{days}内就能到岗

### 2f. 回复交换联系方式

> 好的，我的微信是 {wechat_id}，方便的话加一下，后续沟通更方便

> 可以的，手机号 {phone}，微信同号，期待进一步沟通！

### 2g. 回复被拒

> 理解，感谢告知！如果后续有合适的机会欢迎随时联系我。祝好！

> 没关系，感谢您的反馈。请问是哪方面不太匹配呢？我也想了解一下以便调整方向

---

## 3. 主动跟进模板 (Follow-Up Templates)

### 3a. HR已读不回（48小时后）

**策略**: 在BOSS上不建议追，标记为HR_NO_REPLY即可。过度追问会被拉黑。

### 3b. 聊到一半中断（24小时后）

> {hr_name}，接着昨天聊的，您提到{last_topic}，我这边{your_response}，什么时候方便继续聊？

### 3c. 面试后跟进

> {hr_name}好，上次{interview_type}面试聊得很开心，对{topic}印象很深。请问后续流程大概是什么安排？

---

## BossChat Agent Notes

- BOSS直聘打招呼有字数限制（约100字），打招呼消息必须简短精炼
- 后续聊天没有严格字数限制，但建议单条不超过200字
- 不要连续发多条消息，等HR回复后再发
- 如果HR头像显示"刚刚活跃"，回复可以更即时
- 如果HR超过3天没活跃，可能是挂机账号，降低优先级
- BOSS上的沟通风格偏轻松直接，不需要太正式
- 绝对不要自动发送联系方式、薪资具体数字等敏感信息
