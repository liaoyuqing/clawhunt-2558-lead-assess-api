# 架构说明

## 定位

本服务是会员空间平台的线索初判（S5-SAI-014）后端：接收 CRM 线索事件或人工触发，调用 S5-GW 模型网关拿到维度等级与证据，按评分卡 `SAI-LEAD-V1` 计算分数与分档，写入 L1 复核队列；业务员确认改档后生成新版本并把结果写回 CRM。

## 组件

| 组件 | 模块 | 职责 |
| --- | --- | --- |
| HTTP 层 | `app/api/health.py`、`app/api/sai.py`、`app/api/crm_stub.py` | 路由、身份头解析、错误映射、事务提交 |
| 配置 | `app/config.py` | 只读环境变量，启动期校验签名密钥 |
| 持久化 | `app/db.py`、`app/models.py`、`migrations/` | SQLAlchemy 2.0 模型与 Alembic 迁移 |
| 评估编排 | `app/services/assessment.py` | 建任务、执行初判、版本号分配、确认改档、写回编排 |
| 事件处理 | `app/services/events.py` | 签名后的信封校验、收件箱幂等、配额扣减、触发评估 |
| 配额 | `app/services/quota.py` | 每 org 每日自动触发计数与条件扣减 |
| 复核 | `app/services/review.py` | 复核人决策与 L1 队列写入 |
| 写回 | `app/services/writeback.py` | CRM 写回端口与字段级日志 |
| 评分卡 | `app/scorecard.py` | 维度权重、等级分值、加权取整、分档 |
| 模型网关桩 | `app/model_gateway.py` | 确定性规则输出维度等级与证据 |
| CRM 桩 | `app/crm/` | 线索读取、事件构造与 HMAC 签名、事件投递 |
| IAM 桩 | `app/iam/stub.py` | 组织招商主管目录 |

## 关键流程

### 1. CRM 建线索触发自动初判

```text
CRM 桩 POST /api/crm/leads
  -> 写入 crm_leads（同事务提交）
  -> 构造 lead.created 信封并用密钥签名
  -> 投递 POST /api/sai/events/crm
       -> 校验 X-CRM-Signature（HMAC-SHA256，常量时间比较）
       -> sai_event_inbox 以 event_id 去重
       -> 校验 event_type 与 payload.lead_id
       -> 配额条件扣减（org_id + 当日）
       -> 建 sai_assessment_tasks（trigger_type=lead_created）
       -> 网关评估 -> 评分卡 -> 版本 -> L1 复核队列
       -> 收件箱置 processed，响应 202 accepted
```

### 2. 手动触发

`POST /api/sai/leads/{lead_id}/assess` 不访问事件总线、不扣自动配额；其余路径与自动触发一致。界面在自动配额耗尽时提示业务员改用手动入口（`GET /api/sai/assess-quota` 返回 `auto_allowed=false` 与提示文案）。

### 3. 企业信息补全采纳后复算

CRM 桩采纳接口更新线索的 `enrichment`、`risk_flags`、`site_visits` 与规模字段，然后投递 `company.enrichment.accepted`。服务合并补全数据后重新跑一次评估，生成新的 AI 版本，旧版本保留可追溯。

### 4. L1 确认与写回

```text
POST .../confirm (reason 必填, dimensions 可选)
  -> 校验任务属于该线索、状态 succeeded
  -> 校验复核记录 pending，操作人是复核人/招商主管/管理员
  -> 校验维度键、重复键、等级取值
  -> 等级有变化：新建 source=human_edit 版本（base_version_id 指向当前版本，edit_reason 记录原因）
     无变化：直接确认当前 AI 版本
  -> 复核记录置 confirmed
  -> CRM 写回 ai_grade / ai_score / ai_assessed_at
  -> 追加 sai_writeback_log（每字段一行，同一 batch_id）
  -> 单事务提交；任一步失败整体回滚
```

## 数据模型

所有业务表含 `id`(UUID)、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`；金额以分存储。

| 表 | 说明 | 关键约束 |
| --- | --- | --- |
| `crm_leads` | CRM 线索镜像（桩实现） | `external_ref` 记录来源单号 |
| `sai_assessment_tasks` | 一次初判任务 | `trigger_type` 记录 manual / lead_created / enrichment_accepted |
| `sai_assessment_versions` | 评估版本快照 | `uq_sai_version_lead_no`（lead_id, version_no） |
| `sai_review_queue` | L1 复核队列 | `task_id`、`version_id` 指向本次任务与版本 |
| `sai_writeback_log` | 写回字段日志 | `batch_id` 聚合一次确认的两行 |
| `sai_auto_trigger_counters` | 每日自动触发计数 | `uq_sai_counter_org_day`（org_id, stat_date） |
| `sai_event_inbox` | 事件收件箱 | `event_id` 唯一索引 |

## 状态机

任务：`queued -> running -> succeeded`，异常为 `failed`（保留 error_code / error_message 供排查）。

复核：`pending -> confirmed`；异常分支不写入 confirmed。

收件箱：`received -> processed`，配额不足为 `throttled`，处理异常为 `failed`；重复事件不新建记录。

## 事务与并发

- 事件入口：先提交收件箱与任务，再执行评估；评估失败不吞掉事件，收件箱标记 failed 便于重放。
- 版本号：`select max(version_no) where lead_id` 加唯一约束兜底，冲突时请求失败而非覆盖。
- 配额：`UPDATE ... WHERE used < limit` 的条件更新，依赖数据库行级原子性，不读改写。
- 写回：CRM 端口与写回日志在同一会话内，异常向上抛为 502 并整体回滚。
- 事件幂等：`event_id` 唯一索引 + 处理前查询；并发重复投递由数据库唯一约束兜底。

## 安全边界

身份与组织来自网关注入的请求头（`X-Org-Id`、`X-Actor-Id`、`X-Actor-Role`），缺失返回 401，格式错误返回 400；服务不信任请求体中的组织字段。事件入口只信任签名校验通过的请求体，密钥仅从环境变量读取，不落库、不写日志。

## 生产切换点

- 数据库：`SAI_DATABASE_URL` 指向 PostgreSQL 16；迁移使用批量模式渲染，兼容两种方言。
- CRM：替换 `app/crm/repository.py`、`app/services/writeback.py` 的端口实现，事件结构保持不变。
- IAM：替换 `app/iam/stub.py` 的招商主管查询。
- 模型网关：替换 `app/model_gateway.py`，保持 `dimensions` 的键、等级与证据结构。
- 异步化：`AssessmentService.run` 是唯一执行入口，可下沉到队列消费者。
