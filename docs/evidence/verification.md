# 实测证据汇总

记录时间：2026-12-13（UTC）。所有命令均在交付仓库根目录执行，输出由 `scripts/run_evidence.py` 原样落盘。

## 环境

| 项 | 值 |
| --- | --- |
| 操作系统 | Windows（本地开发机） |
| Python | 3.11.9 |
| FastAPI | 0.115.6 |
| SQLAlchemy | 2.0.36 |
| Alembic | 1.14.0 |
| pytest | 8.3.4 |
| 数据库 | SQLite 文件库（迁移与测试） |

## 命令与退出码

| 命令 | 退出码 | 结果摘要 | 日志 |
| --- | --- | --- | --- |
| `python -m pytest tests --cov=app --cov-report=term-missing --cov-report=xml:docs/evidence/coverage.xml --junitxml=docs/evidence/pytest-junit.xml` | 0 | 55 passed, 1 warning in 55.00s；覆盖率 94% | `docs/evidence/pytest.log` |
| `python -m alembic upgrade head` | 0 | 创建 7 张表，版本 `0001_initial` | `docs/evidence/alembic.log` |
| `python scripts/verify_schema.py <临时库>` | 0 | 7 张表列数与迁移版本校验通过 | `docs/evidence/schema.txt` |
| `python scripts/demo_flow.py` | 0 | 端到端流程通过，输出 `DEMO_FLOW_OK` | `docs/evidence/demo-flow.log` |
| `python scripts/export_openapi.py` | 0 | 导出 10 个路径到 `docs/openapi.json` | `docs/evidence/openapi-export.log` |

## 迁移与表结构

`alembic current` 返回 `0001_initial (head)`。`verify_schema.py` 输出各表列数：

| 表 | 列数 |
| --- | --- |
| `crm_leads` | 21 |
| `sai_assessment_tasks` | 17 |
| `sai_assessment_versions` | 19 |
| `sai_review_queue` | 18 |
| `sai_writeback_log` | 17 |
| `sai_auto_trigger_counters` | 9 |
| `sai_event_inbox` | 16 |

## 端到端演示输出

- 自动初判：`trigger_type=lead_created`，分数 91，分档 S（优先跟进），维度等级 A/A/A/B/C；复核 L1 待确认，复核角色 `lead_owner`。
- 手动触发：生成第 2 版，`source=ai`；配额显示 1/300，提示剩余 299 次。
- 改档确认：风险控制 C 改 A，原因「现场核实经营与涉诉情况正常，风险可控」；生成第 3 版，`source=human_edit`，分数 97，分档 S。
- 写回：同一批次两行日志，`ai_grade` 由空写为 S，`ai_score` 由空写为 97，状态 succeeded；线索回读一致。
- 复核记录状态 confirmed。

## 仓库卫生

对全仓库文本做了敏感串扫描：密钥前缀、鉴权头、本机回环地址、点分地址、未完成标记、长十六进制串均为 0 命中。示例数据中的企业、联系人、组织、时间均为虚构。

## 已知边界

- 本机没有 PostgreSQL 实例，未做 PostgreSQL 方言实测；生产连接串切换即可。
- 评估在请求内同步执行，未接队列。
- 模型网关与 CRM、IAM 均为桩实现，替换点见 README 的对接点表。
- 签名密钥轮换与时间窗重放防护未实现，当前以 `event_id` 去重。
