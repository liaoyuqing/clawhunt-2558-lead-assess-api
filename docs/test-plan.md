# 测试计划与结果

## 运行方式

```powershell
python -m pytest tests
python -m pytest tests --cov=app --cov-report=term-missing --cov-report=xml:docs/evidence/coverage.xml --junitxml=docs/evidence/pytest-junit.xml
```

`pyproject.toml` 中 `addopts = "-p no:randomly"`，保证用例顺序稳定、汇总行可见；每个用例使用独立的 SQLite 临时库并在结束后释放，`tests/conftest.py` 在导入应用前设置签名密钥。

## 需求与用例对照

| 需求点 | 用例文件 | 用例数 | 关键断言 |
| --- | --- | --- | --- |
| 手动触发、证据、复核人、配额不变 | `tests/test_manual_assessment.py` | 10 | 任务成功、五维度证据非空、版本 source=ai、配额 used 不增、跨组织/软删除 404、身份头 401/400 |
| lead.created 自动触发、签名、幂等 | `tests/test_auto_events.py` | 12 | 202 accepted、版本生成、签名缺失/错误 401、重复事件 duplicate 且版本数不变、未知类型忽略、缺 lead_id 400、坏 JSON 422 |
| 补全采纳后复算 | `tests/test_auto_events.py` | 4 | 第二次评估版本号递增、等级提升、线索字段更新、经营异常标记令风险维度为 D |
| 程序算分与分档 | `tests/test_scorecard.py` | 6 | 满分 100、全 D 为 30、分档边界 85/70/55、权重合计 100、分档标签 |
| 复核队列与复核人 | `tests/test_manual_assessment.py`、`tests/test_confirm.py` | 6 | 已分配为 owner（lead_owner）、未分配为招商主管（bd_supervisor）、非复核人 403、仅主管可确认 |
| 改档确认与写回 | `tests/test_confirm.py` | 9 | 必填原因、100 字边界、human_edit 版本、base_version_id、分数重算、写回两字段与两条日志、重复确认 409、CRM 失败 502 且全回滚 |
| 每日自动触发配额 | `tests/test_quota.py`、`tests/test_auto_events.py` | 8 | 上限内自动执行、超限返回 daily_limit_reached 且提示手动、手动不扣配额、按 org 隔离、时区切日 |
| 配置与启动校验 | `tests/test_config.py` | 12 | 密钥缺失拒绝启动、非法上限回落 300、非法时区回落、越界值处理 |

合计 55 条用例。

## 覆盖重点

- 多组织隔离：所有查询按 `org_id` 过滤，跨组织读取返回 404。
- 软删除：`deleted_at` 非空的线索不可评估、不可查询。
- 幂等：同一 `event_id` 重复投递不重复建任务。
- 事务性：CRM 写回异常时版本、复核、线索字段与写回日志全部回滚。
- 边界值：修改原因 1 字与 100 字通过，空白与 101 字拒绝。
- 并发安全：配额扣减使用条件更新，测试覆盖计数耗尽的快照。

## 最近一次结果

`55 passed, 1 warning in 55.00s`，语句覆盖率 94%（1236 条语句，68 条未覆盖）。未覆盖部分集中在异常兜底分支与网关的少数规则组合。

详细输出见 `docs/evidence/pytest.log`，JUnit 见 `docs/evidence/pytest-junit.xml`，覆盖率明细见 `docs/evidence/coverage.xml`。

## 未覆盖与人工验证

- PostgreSQL 方言未在真实实例上跑过，仅以 SQLite 完成迁移与用例；SQL 均为 SQLAlchemy 通用表达式。
- 真实模型网关未接入，规则桩的判定组合以演示与单测覆盖为主。
- 并发重复投递仅有唯一约束兜底路径，未做压测。
