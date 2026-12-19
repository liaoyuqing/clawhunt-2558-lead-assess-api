# 测试计划与结果

## 运行方式

```powershell
python -m pytest tests
python -m pytest tests --cov=app --cov-report=term-missing --cov-report=xml:docs/evidence/coverage.xml --junitxml=docs/evidence/pytest-junit.xml
```

`pyproject.toml` 中 `addopts = "-p no:randomly"`，保证用例顺序稳定、汇总行可见；`tests/conftest.py` 在导入应用前设置签名密钥。

两种数据库模式共用同一套 56 条用例：

- SQLite（默认，不设 `SAI_DATABASE_URL`）：每个用例使用独立的 SQLite 临时库，`create_all` 后执行，结束后释放。
- PostgreSQL 16（设置 `SAI_DATABASE_URL=postgresql+psycopg://...`）：先用同一环境变量执行 `python -m alembic upgrade head`；测试不 `create_all`，每个用例前对 7 张业务表 `TRUNCATE ... RESTART IDENTITY CASCADE` 并保留 `alembic_version`。启动头打印数据库名、迁移版本与服务器版本，非 16 的服务器或未迁移的库直接失败退出。

```powershell
# SQLite 默认路径
python -m pytest tests --cov=app --cov-report=term-missing
# PostgreSQL 16：先迁移，再全量
$env:SAI_DATABASE_URL = "postgresql+psycopg://sai_app@db.example.com:5432/sai_test"
python -m alembic upgrade head
python -m pytest tests --cov=app --cov-report=term-missing
```

## 需求与用例对照

| 需求点 | 用例文件 | 用例数 | 关键断言 |
| --- | --- | --- | --- |
| 手动触发、证据、复核人、配额不变 | `tests/test_manual_assessment.py` | 11 | 任务成功、五维度证据非空、版本 source=ai、配额 used 不增、跨组织/软删除 404、身份头 401/400、任务 `task_type=lead_assess`（手动触发） |
| lead.created 自动触发、签名、幂等 | `tests/test_auto_events.py` | 12 | 202 accepted、版本生成、签名缺失/错误 401、重复事件 duplicate 且版本数不变、未知类型忽略、缺 lead_id 400、坏 JSON 422；事件时间到 `lead_assess` 任务创建与完成均不超过 1 分钟、任务创建时间与当前时间一致 |
| 补全采纳后复算 | `tests/test_auto_events.py` | 4 | 第二次评估版本号递增、等级提升、线索字段更新、经营异常标记令风险维度为 D |
| 程序算分与分档 | `tests/test_scorecard.py` | 6 | 满分 100、全 D 为 30、分档边界 85/70/55、权重合计 100、分档标签 |
| 复核队列与复核人 | `tests/test_manual_assessment.py`、`tests/test_confirm.py` | 6 | 已分配为 owner（lead_owner）、未分配为招商主管（bd_supervisor）、非复核人 403、仅主管可确认 |
| 改档确认与写回 | `tests/test_confirm.py` | 9 | 必填原因、100 字边界、human_edit 版本、base_version_id、分数重算、写回两字段与两条日志、重复确认 409、CRM 失败 502 且全回滚 |
| 每日自动触发配额 | `tests/test_quota.py`、`tests/test_auto_events.py` | 8 | 上限内自动执行、超限返回 daily_limit_reached 且提示手动、手动不扣配额、按 org 隔离、时区切日 |
| 配置与启动校验 | `tests/test_config.py` | 12 | 密钥缺失拒绝启动、非法上限回落 300、非法时区回落、越界值处理 |

合计 56 条用例。

## 覆盖重点

- 多组织隔离：所有查询按 `org_id` 过滤，跨组织读取返回 404。
- 软删除：`deleted_at` 非空的线索不可评估、不可查询。
- 幂等：同一 `event_id` 重复投递不重复建任务。
- 事务性：CRM 写回异常时版本、复核、线索字段与写回日志全部回滚。
- 边界值：修改原因 1 字与 100 字通过，空白与 101 字拒绝。
- 并发安全：配额扣减使用条件更新，测试覆盖计数耗尽的快照。

## 最近一次结果

2026-12-19 重新生成全部证据，`scripts/run_evidence.py` 退出码 0、`EVIDENCE_FAILURES=0`：

- SQLite 默认模式：`56 passed, 1 warning in 8.28s`，语句覆盖率 95%（1238 条语句，68 条未覆盖），`exit_code=0`。见 `docs/evidence/pytest.log`、`pytest-junit.xml`、`coverage.xml`。
- PostgreSQL 16.16 专用库 `a0_2558_r1`：`alembic upgrade head` 从空库实际执行 `-> 0001_initial -> 0002_task_type`（日志为 `Context impl PostgresqlImpl`），随后 `56 passed, 1 warning in 149.16s (0:02:29)`，语句覆盖率 94%（1238 条语句，75 条未覆盖），`exit_code=0`。见 `docs/evidence/pg16-alembic.log`、`pg16-pytest.log`、`pg16-pytest-junit.xml`、`pg16-coverage.xml`、`pg16-schema.log`。
- 降级回环：PostgreSQL 16 上 `downgrade base`、`upgrade head`、`downgrade 0001_initial`、再 `upgrade head` 均退出 0，见 `pg16-downgrade-base.log`、`pg16-reupgrade.log`、`pg16-downgrade.log`。

两组全量测试的数据库模式行分别显示 `database: sqlite (temporary file per test; SAI_DATABASE_URL not set)` 与 `database: postgresql via SAI_DATABASE_URL database=a0_2558_r1 alembic_revision=0002_task_type server=PostgreSQL 16.16 ...`。两者都使用 `ModelGatewayStub`（FakeLLM）作为模型网关，返回确定性的维度等级与证据；`test_lead_created_triggers_ai_assessment` 断言事件时间到 `lead_assess` 任务的 `created_at`、`finished_at` 均不超过 1 分钟且创建时间与当前时间一致，`test_manual_task_is_lead_assess_type` 断言手动任务同为 `lead_assess`。

## 未覆盖与人工验证

- 未覆盖部分集中在异常兜底分支与网关的少数规则组合；PostgreSQL 模式比 SQLite 多未覆盖 7 条语句，位于 `app/db.py` 的 PostgreSQL 会话兜底分支（两库共用业务用例，不在测试内注入数据库异常）。
- 真实模型网关未接入，测试与演示使用确定性假模型 `ModelGatewayStub`（FakeLLM）。
- 并发扣减由条件 UPDATE 保证、重复投递由 `event_id` 唯一索引兜底，已由两种数据库上的配额与事件用例覆盖；未做高并发压测。
