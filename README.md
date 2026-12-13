# ClawHunt 2558 · SAI 线索初判服务

会员空间平台「线索初判」（S5-SAI-014）的交付仓库。服务负责线索的 AI 维度初判、程序评分与分档、L1 复核、业务员改档确认，以及确认结果向 CRM 的写回。

> 仓库内全部企业名称、联系人、UUID、时间戳与运行结果均为虚构演示数据，不对应任何真实客户。

## 本单范围与实现对照

| 需求 | 实现 | 主要代码 | 测试与证据 |
| --- | --- | --- | --- |
| 手动触发初判 | `POST /api/sai/leads/{lead_id}/assess` | `app/api/sai.py`、`app/services/assessment.py` | `tests/test_manual_assessment.py` |
| 订阅 CRM `lead.created` 自动触发 | 签名校验 + 事件收件箱 + 自动建任务 | `app/api/sai.py`、`app/services/events.py`、`app/crm/events.py` | `tests/test_auto_events.py` |
| 企业信息补全采纳后自动复算 | CRM 桩采纳接口更新线索并投递 `company.enrichment.accepted` | `app/api/crm_stub.py`、`app/services/events.py` | `tests/test_auto_events.py` |
| 程序算分 + 分档 + L1 复核队列 | 评分卡 `SAI-LEAD-V1`，复核人=线索负责人，未分配=招商主管 | `app/scorecard.py`、`app/services/review.py` | `tests/test_scorecard.py`、`tests/test_manual_assessment.py` |
| 查询评估结果 | `GET /api/sai/leads/{lead_id}/assessment` | `app/api/sai.py`、`app/presenters.py` | `tests/test_manual_assessment.py` |
| 业务员改档确认 + CRM 写回 | 维度改档、必填原因（≤100 字）、`source=human_edit` 新版本、写 `ai_grade` / `ai_score` 与 `sai_writeback_log` | `app/services/assessment.py`、`app/services/writeback.py` | `tests/test_confirm.py` |
| 每 org 每日自动触发上限 | `SAI_ASSESS_DAILY_LIMIT`（默认 300），条件更新扣减，超限仅允许手动 | `app/services/quota.py`、`app/config.py` | `tests/test_quota.py`、`tests/test_auto_events.py` |

## 目录结构

```text
app/
  api/            HTTP 路由：health、sai、crm_stub
  crm/            CRM 桩：事件构造与签名、投递器、线索查询
  iam/            IAM 桩：招商主管目录
  services/       评估编排、事件处理、配额、复核、写回
  config.py       只读环境变量配置
  db.py           SQLAlchemy 引擎与会话
  main.py         FastAPI 应用工厂
  model_gateway.py S5-GW 模型网关桩（确定性规则，输出维度等级与证据）
  models.py       8 张业务表
  presenters.py   ORM -> 响应模型
  schemas.py      Pydantic 请求/响应模型
  scorecard.py    评分卡 SAI-LEAD-V1
migrations/       Alembic 迁移（0001_initial）
scripts/          demo_flow、export_openapi、verify_schema、run_evidence
tests/            55 条 pytest 用例
docs/             架构、事件契约、评分卡、测试计划与实测证据
```

## 快速开始

要求 Python 3.11+，本仓库运行与测试均在 3.11.9 上完成。

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[test]"
Copy-Item .env.example .env
# 在进程环境中设置下列变量（值仅为本地演示）
$env:SAI_DATABASE_URL = "sqlite:///./sai_dev.db"
$env:CRM_EVENT_SIGNING_SECRET = "demo-signing-secret"
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

生产使用 PostgreSQL 16：把 `SAI_DATABASE_URL` 换成 PostgreSQL 驱动形式，主机、库名、账号与口令分别由部署方注入，口令不写进仓库与文档。本单不带 pgvector 向量字段，pgvector 扩展由平台侧统一启用。

## 配置项（只读环境变量）

| 变量 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `SAI_DATABASE_URL` | 否 | `sqlite:///./sai_dev.db` | SQLAlchemy 连接串；生产为 PostgreSQL 16 |
| `CRM_EVENT_SIGNING_SECRET` | 是 | 无 | CRM 事件 HMAC 签名密钥；缺失时服务拒绝启动 |
| `SAI_ASSESS_DAILY_LIMIT` | 否 | `300` | 每 org 每日自动触发上限；非法值或越界回落 300 |
| `SAI_QUOTA_TIMEZONE` | 否 | `Asia/Shanghai` | 配额切日时区；非法值回落默认值 |
| `SAI_BD_SUPERVISOR_ID` | 否 | 按 org 派生 | IAM 桩返回的招商主管 UUID |
| `SAI_ENV` | 否 | `dev` | 环境标识，仅用于观测 |

## 身份与请求头

| 请求头 | 必填 | 说明 |
| --- | --- | --- |
| `X-Org-Id` | 是 | 组织 UUID；缺失 401，非法 400 |
| `X-Actor-Id` | 是 | 操作人 UUID；缺失 401 |
| `X-Actor-Role` | 否 | `sales` / `bd_supervisor` / `admin`，默认 `sales`；其他值 400 |
| `X-Site-Id` | 否 | 站点 UUID |

## 接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/healthz` | 健康检查，返回数据库连通性与评分卡版本 |
| GET | `/api/sai/scorecard` | 评分卡定义（维度、权重、等级分值、分档、复核策略） |
| GET | `/api/sai/assess-quota` | 当日自动触发配额与界面提示 |
| POST | `/api/sai/leads/{lead_id}/assess` | 手动触发一次初判 |
| GET | `/api/sai/leads/{lead_id}/assessment` | 查询最新评估、维度等级与证据、分档、版本、复核状态 |
| POST | `/api/sai/leads/{lead_id}/assessment/{task_id}/confirm` | L1 复核确认，可改维度等级并写回 CRM |
| POST | `/api/sai/events/crm` | CRM 事件订阅入口（签名校验 + 幂等） |
| POST | `/api/crm/leads` | CRM 桩：建线索并投递 `lead.created` |
| POST | `/api/crm/leads/{lead_id}/enrichment/accept` | CRM 桩：采纳企业信息补全并投递事件 |
| GET | `/api/crm/leads/{lead_id}` | CRM 桩：读取线索（含写回后的 AI 字段） |

### 手动触发响应示例（虚构数据）

```json
{
  "lead_id": "2cfc78d8-8bcb-47fa-ba58-e47f66d27d70",
  "task_id": "c787f7a9-59c2-4cd4-967e-8a99aefa3c70",
  "task_status": "succeeded",
  "trigger_type": "manual",
  "assessment": {
    "version_no": 2,
    "source": "ai",
    "score": 91,
    "grade": "S",
    "grade_label": "优先跟进",
    "dimensions": [
      {
        "key": "industry_fit",
        "label": "产业契合度",
        "level": "A",
        "weight": 25,
        "points": 100,
        "evidence": [
          {"kind": "crm_field", "ref": "industry", "value": "智能制造", "note": "属于重点产业"}
        ]
      }
    ],
    "review": {"level": "L1", "status": "pending", "reviewer_role": "lead_owner"}
  },
  "quota": {"limit": 300, "used": 1, "remaining": 299, "auto_allowed": true, "manual_allowed": true}
}
```

### 确认请求示例

```http
POST /api/sai/leads/{lead_id}/assessment/{task_id}/confirm

{
  "reason": "现场核实经营与涉诉情况正常，风险可控",
  "dimensions": [{"key": "risk_control", "level": "A"}]
}
```

`reason` 必填，去空格后 1 至 100 字；`dimensions` 可空。维度等级实际变化时才生成 `source=human_edit` 新版本，未变化时直接确认当前 AI 版本。

## 评分卡 SAI-LEAD-V1

| 维度 | 权重 | A（100） | B（80） | C（60） | D（30） |
| --- | --- | --- | --- | --- | --- |
| `industry_fit` 产业契合度 | 25 | 重点产业 | 相邻产业 | 其他已知行业 | 行业缺失 |
| `scale_fit` 规模匹配度 | 20 | 300 人及以上 | 100–299 人 | 30–99 人 | 30 人以下 |
| `intent_signal` 意向强度 | 25 | 高意向 | 中意向 | 低意向 | 未知 |
| `decision_access` 决策可达性 | 15 | 创始人级 | 副总级 | 经理级 | 未知或基层 |
| `risk_control` 风险控制 | 15 | 无风险标记 | 轻微标记 | 涉诉或未补全 | 经营异常 |

加权得分按四舍五入取整（0–100）。分档：`S ≥ 85` 优先跟进、`A ≥ 70` 重点培育、`B ≥ 55` 常规跟进、`C ≥ 0` 观察名单。到访 3 次以上、营收达标等情况在对应维度上下浮动一档，详见 `docs/scorecard.md`。

## 复核队列

- 初判成功后写入 `sai_review_queue`，`level=L1`、`status=pending`。
- 复核人：线索已分配时为 `owner_id`（角色 `lead_owner`）；未分配时取 IAM 招商主管（角色 `bd_supervisor`）。
- 只有复核人、招商主管或管理员可以确认；其他业务员返回 403 `reviewer_only`。
- 确认后复核记录置 `confirmed`，并记录确认人、时间与原因。

## 每日自动触发配额

- 按 `org_id + stat_date` 计数，日期按 `SAI_QUOTA_TIMEZONE` 切分。
- 自动触发（`lead.created`、`company.enrichment.accepted`）先做条件更新扣减，未超过上限才执行；并发投递不会突破上限。
- 超限时事件返回 202、`result=daily_limit_reached`，`detail` 携带界面提示；手动触发不受限。
- 手动触发不消耗自动配额。

## CRM 事件契约

请求头 `X-CRM-Signature: sha256=<hex>`，其中 `<hex>` 为 `HMAC-SHA256(CRM_EVENT_SIGNING_SECRET, 原始请求体)` 的十六进制摘要。校验失败返回 401 `invalid_signature`。

```json
{
  "event_id": "54393137-e26f-45d2-8941-c07a6ef195ca",
  "event_type": "lead.created",
  "event_version": 1,
  "occurred_at": "2026-12-13T02:24:20+00:00",
  "org_id": "1e2d3c4b-5a69-4788-9a0b-1c2d3e4f5a60",
  "site_id": null,
  "producer": "crm",
  "payload": {
    "lead_id": "2cfc78d8-8bcb-47fa-ba58-e47f66d27d70",
    "owner_id": "1e2d3c4b-5a69-4788-9a0b-1c2d3e4f5a61",
    "company": {"name": "星澜智造科技有限公司", "industry": "智能制造"}
  }
}
```

`event_id` 在 `sai_event_inbox` 唯一：重复投递返回 202 `duplicate` 且不重复触发。支持的事件为 `lead.created` 与 `company.enrichment.accepted`；未知类型返回 202 `ignored_event_type`。完整约定、结果码与重试建议见 `docs/event-contract.md`。

## 写回字段

确认成功后在同一事务内写 CRM 线索表并追加 `sai_writeback_log`：

| 目标字段 | 类型 | 说明 |
| --- | --- | --- |
| `crm.lead.ai_grade` | 字符串 | 分档 S/A/B/C |
| `crm.lead.ai_score` | 整数 | 程序分数 0–100 |
| `crm.lead.ai_assessed_at` | 时间 | 写回时刻（UTC） |

`sai_writeback_log` 每个字段一行：`batch_id`、`lead_id`、`task_id`、`version_id`、`target`、`field`、`old_value`、`new_value`、`status`、`detail`。CRM 写回失败时整单回滚（含新版本与写回日志），接口返回 502 `crm_writeback_failed`。

## 依赖桩与对接点

| 依赖 | 桩位置 | 生产替换方式 |
| --- | --- | --- |
| S2-CRM 线索数据 | `app/crm/repository.py` 的 `get_lead`、`app/api/crm_stub.py` | 改为 CRM 查询接口；`CrmLead` 映射 CRM 字段 |
| S2-CRM 写回 | `app/services/writeback.py` 的 `CrmWritePort` / `StubCrmWritePort` | 实现 `update_ai_fields` 调 CRM 写接口，保持同事务或改为可补偿的两阶段 |
| S2-CRM 事件 | `app/crm/events.py`、`app/crm/publisher.py` | 保留事件结构与签名算法，投递改为 CRM 消息总线 |
| S2-IAM 复核人 | `app/iam/stub.py` 的 `IamStub.bd_supervisor_id` | 改为 IAM 组织主管查询 |
| S5-GW 模型网关 | `app/model_gateway.py` 的 `ModelGatewayStub.assess` | 改为网关客户端，返回同样的维度等级与证据结构 |

本单以数据库条件更新实现配额原子性，未引入 Redis 运行时依赖；若后续改为异步任务队列，接入点是 `AssessmentService.run`，任务表与状态机保持不变。

## 数据库与迁移

业务表：`crm_leads`、`sai_assessment_tasks`、`sai_assessment_versions`、`sai_review_queue`、`sai_writeback_log`、`sai_auto_trigger_counters`、`sai_event_inbox`。所有表含 `id`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`；金额以分存储。

```powershell
$env:SAI_DATABASE_URL = "sqlite:///./sai_check.db"
python -m alembic upgrade head
python scripts/verify_schema.py sai_check.db
```

## 错误码

| HTTP | code | 场景 |
| --- | --- | --- |
| 400 | `invalid_header` | 身份/组织/站点请求头不是 UUID |
| 400 | `invalid_role` | 角色不在允许集合 |
| 400 | `invalid_event_payload` | 事件 payload 缺少合法 `lead_id` |
| 401 | `org_header_required` / `actor_header_required` | 缺少身份请求头 |
| 401 | `invalid_signature` | 事件签名缺失或不匹配 |
| 403 | `reviewer_only` | 非 L1 复核人尝试确认 |
| 404 | `lead_not_found` / `task_not_found` | 线索或任务不存在、跨组织、已软删除 |
| 409 | `task_not_succeeded` / `review_missing` / `already_confirmed` | 任务状态或复核状态不允许确认 |
| 422 | `unknown_dimension` / `duplicate_dimension` / `invalid_level` | 改档维度非法 |
| 422 | `invalid_event` | 事件 JSON 或字段未通过校验 |
| 502 | `gateway_unavailable` / `gateway_incomplete` / `crm_writeback_failed` | 网关失败、网关维度缺失、CRM 写回失败 |

错误响应统一为 `{"error": {"code": "...", "message": "...", "detail": ...}}`。

## 测试与实测证据

```powershell
python -m pytest tests --cov=app --cov-report=term-missing
python scripts/demo_flow.py
python scripts/run_evidence.py
```

最近一次实测：55 条用例全部通过，语句覆盖率 94%，`EXIT=0`。证据文件：

- `docs/evidence/pytest.log`：完整 pytest 输出与覆盖表
- `docs/evidence/pytest-junit.xml`：JUnit 结果
- `docs/evidence/coverage.xml`：覆盖率明细
- `docs/evidence/alembic.log`、`docs/evidence/schema.txt`：迁移与 7 张表校验
- `docs/evidence/demo-flow.log`：自动触发、手动触发、改档确认、写回的端到端实跑输出
- `docs/evidence/openapi-export.log` 与 `docs/openapi.json`：接口快照
- `docs/evidence/verification.md`：命令、退出码与结果汇总

## 已知边界

- 本机没有 PostgreSQL 实例，迁移与测试在 SQLite 上完成；SQL 使用 SQLAlchemy 2.0 通用表达式，未针对 PostgreSQL 方言做运行时实测。
- 初判在请求内同步执行；生产可改为队列消费，任务状态机与幂等键已具备。
- 模型网关为确定性规则桩，用于打通链路；真实模型接入需保持维度等级与证据结构。
- 事件签名密钥轮换、时间窗重放防护未实现；当前仅以 `event_id` 去重。

## 文档

- `docs/architecture.md`：组件、流程、状态机与事务边界
- `docs/event-contract.md`：事件信封、签名、幂等、结果码与重试
- `docs/scorecard.md`：评分卡规则、分档与复核策略
- `docs/test-plan.md`：需求到测试与证据的对照
