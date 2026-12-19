# 实测证据汇总

记录时间：2026-12-19（UTC）。命令均在交付仓库根目录由 `scripts/run_evidence.py` 执行并原样落盘，退出码与记录时间见各日志头部；本机路径、解释器位置与主机名已归一为 `<repo>`、`<python>`、`python` 并移除 JUnit 的 hostname 属性。本次运行的汇总为 `EVIDENCE_FAILURES=0`，12 个步骤全部 `exit_code=0`。

## 环境

| 项 | 值 |
| --- | --- |
| 操作系统 | Windows |
| Python | 3.11.9 |
| FastAPI | 0.115.14 |
| SQLAlchemy | 2.0.59 |
| Alembic | 1.14.1 |
| pytest | 8.4.2 |
| psycopg | 3.3.10（驱动 `postgresql+psycopg`） |
| SQLite 路径 | 每个用例独立的临时文件库 |
| PostgreSQL 路径 | 专用数据库 `a0_2558_r1`，本机 PostgreSQL 16 服务（端口 15433，用户 postgres，trust），`SELECT version()` 返回 `PostgreSQL 16.16 on x86_64-pc-linux-gnu, compiled by gcc (GCC) 12.3.0 20230508 (Anolis OS 12.3.0-15), 64-bit` |

## 命令与退出码

| 命令 | 退出码 | 结果摘要 | 日志 |
| --- | --- | --- | --- |
| `python -m pytest tests --cov=app --cov-report=term-missing --cov-report=xml:docs/evidence/coverage.xml --junitxml=docs/evidence/pytest-junit.xml` | 0 | SQLite 默认路径：`56 passed, 1 warning in 8.28s`；覆盖率 95%（1238 条，68 条未覆盖） | `docs/evidence/pytest.log` |
| `python -m alembic upgrade head`（SQLite 临时迁移库） | 0 | `SQLiteImpl`；`Running upgrade -> 0001_initial`、`Running upgrade 0001_initial -> 0002_task_type` | `docs/evidence/alembic.log` |
| `python scripts/verify_schema.py <迁移库>` | 0 | `alembic_revision=0002_task_type`、`schema_ok tables=7` | `docs/evidence/schema.txt` |
| `python scripts/demo_flow.py` | 0 | 端到端流程通过，输出 `DEMO_FLOW_OK` | `docs/evidence/demo-flow.log` |
| `python scripts/export_openapi.py` | 0 | 导出 10 个路径到 `docs/openapi.json` | `docs/evidence/openapi-export.log` |
| `python -m alembic downgrade base`（PostgreSQL 16，清空迁移以从空库取证） | 0 | `PostgresqlImpl`；`downgrade 0002_task_type -> 0001_initial`、`downgrade 0001_initial ->` | `docs/evidence/pg16-downgrade-base.log` |
| `python scripts/pg_probe.py`（PostgreSQL 16，迁移前） | 0 | `alembic_revision=none`，服务器版本 16.16，`SELECT version()` 原文见日志 | `docs/evidence/pg16-version.log` |
| `python -m alembic upgrade head`（PostgreSQL 16） | 0 | `PostgresqlImpl`、`Will assume transactional DDL`；`Running upgrade -> 0001_initial`、`Running upgrade 0001_initial -> 0002_task_type` | `docs/evidence/pg16-alembic.log` |
| `python -m alembic downgrade 0001_initial`（PostgreSQL 16） | 0 | `PostgresqlImpl`；`Running downgrade 0002_task_type -> 0001_initial` | `docs/evidence/pg16-downgrade.log` |
| `python -m alembic upgrade head`（PostgreSQL 16，再次升级） | 0 | `Running upgrade 0001_initial -> 0002_task_type` | `docs/evidence/pg16-reupgrade.log` |
| `python scripts/pg_probe.py`（PostgreSQL 16，最终结构） | 0 | `alembic_revision=0002_task_type`；列数、`task_type` 定义、唯一约束与唯一索引见日志 | `docs/evidence/pg16-schema.log` |
| `python -m pytest tests --cov=app --cov-report=term-missing --cov-report=xml:docs/evidence/pg16-coverage.xml --junitxml=docs/evidence/pg16-pytest-junit.xml`（环境变量 `SAI_DATABASE_URL` 指向该 PostgreSQL 16 库） | 0 | `database=a0_2558_r1 alembic_revision=0002_task_type server=PostgreSQL 16.16 ...`；`56 passed, 1 warning in 149.16s (0:02:29)`；覆盖率 94%（1238 条，75 条未覆盖） | `docs/evidence/pg16-pytest.log` |

## PostgreSQL 16 迁移与表结构

`pg16-alembic.log` 的首行迁移环境为 `Context impl PostgresqlImpl`（SQLite 默认路径的 `alembic.log` 为 `SQLiteImpl`，两者分开保存）。PostgreSQL 16 最终 `alembic_revision=0002_task_type (head)`；`scripts/pg_probe.py` 输出各表列数：

| 表 | 列数 |
| --- | --- |
| `crm_leads` | 21 |
| `sai_assessment_tasks` | 18（新增 `task_type`） |
| `sai_assessment_versions` | 19 |
| `sai_review_queue` | 18 |
| `sai_writeback_log` | 17 |
| `sai_auto_trigger_counters` | 9 |
| `sai_event_inbox` | 16 |

`task_type: type=character varying nullable=NO default='lead_assess'::character varying`。实库查得 `unique_constraint=uq_sai_counter_org_day table=sai_auto_trigger_counters`、`unique_constraint=uq_sai_version_lead_no table=sai_assessment_versions`、`index=CREATE UNIQUE INDEX ix_sai_event_inbox_event_id ON public.sai_event_inbox USING btree (event_id)`。

## 任务类型与生成时间

`sai_assessment_tasks.task_type` 在模型、服务写入与 `0002_task_type` 迁移中统一：手动触发与 `lead.created`、补全采纳触发的模型任务均为 `lead_assess`，`trigger_type` 保留 manual / lead_created / enrichment_accepted。`test_lead_created_triggers_ai_assessment` 从事件信封 `event_at`（occurred_at）与数据库任务 `created_at`、`finished_at` 比较均 ≤ 1 分钟，并校验任务创建时间与当前时间相差 ≤ 1 分钟、任务 `task_type == lead_assess`、`trigger_type == lead_created`、`trigger_ref == event_id`；`test_manual_task_is_lead_assess_type` 额外覆盖手动任务类型。两组数据库模式下这两条用例均通过。

模型网关在测试与演示中是 `ModelGatewayStub`（FakeLLM，`provider=s5-gw-stub`、`model=sai-lead-assess-v1`），不调用外部模型服务。

## 端到端演示输出

- 自动初判：`trigger_type=lead_created`，分数 91，分档 S（优先跟进），维度等级 A/A/A/B/C；复核 L1 待确认，复核角色 `lead_owner`。
- 手动触发：生成第 2 版，`source=ai`；配额显示 1/300，提示剩余 299 次。
- 改档确认：风险控制 C 改 A，原因「现场核实经营与涉诉情况正常，风险可控」；生成第 3 版，`source=human_edit`，分数 97，分档 S。
- 写回：同一批次两行日志，`ai_grade` 由空写为 S，`ai_score` 由空写为 97，状态 succeeded；线索回读一致。
- 复核记录状态 confirmed。

## 仓库卫生

对仓库追踪文本做敏感串与卫生扫描：平台密钥前缀、鉴权头、本机回环地址、裸点分地址、未完成/占位标记、40 位十六进制串、Windows 绝对路径在正文与仓库文档中均为 0 命中。示例数据中的企业、联系人、组织、时间均为虚构；证据日志中的本机路径已由生成脚本归一。

## 已知边界

- PostgreSQL 16.16 已实测迁移、降级回环与全量用例；SQLite 仍是默认的零配置测试路径。未做高并发压测。
- 评估在请求内同步执行，未接队列。
- 测试与演示使用确定性假模型 `ModelGatewayStub`（FakeLLM）；真实模型网关、CRM、IAM 的替换点见 README。
- 签名密钥轮换与时间窗重放防护未实现，当前以 `event_id` 唯一索引去重。
