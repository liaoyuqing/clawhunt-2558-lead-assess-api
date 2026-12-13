# CRM 事件契约

## 订阅入口

`POST /api/sai/events/crm`，`Content-Type: application/json`。

请求头：

| 请求头 | 必填 | 说明 |
| --- | --- | --- |
| `X-CRM-Signature` | 是 | `sha256=<hex>`，对原始请求体做 HMAC-SHA256 |
| `X-CRM-Event-Id` | 否 | 与信封 `event_id` 一致，便于链路排查 |

签名算法：`hex(HMAC-SHA256(secret, raw_body))`，`secret` 取自 `CRM_EVENT_SIGNING_SECRET`。服务使用常量时间比较，缺失或错误返回 401 `invalid_signature`，不写收件箱。

## 信封

```json
{
  "event_id": "0f1c2d3e-4a5b-4c6d-8e9f-0a1b2c3d4e5f",
  "event_type": "lead.created",
  "event_version": 1,
  "occurred_at": "2026-12-13T02:24:20+00:00",
  "org_id": "1e2d3c4b-5a69-4788-9a0b-1c2d3e4f5a60",
  "site_id": null,
  "producer": "crm",
  "payload": {"lead_id": "2cfc78d8-8bcb-47fa-ba58-e47f66d27d70"}
}
```

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `event_id` | UUID 字符串 | 是 | 生产方幂等键，服务端唯一 |
| `event_type` | 字符串 | 是 | 当前支持两个类型 |
| `event_version` | 整数 | 是 | 当前为 1 |
| `occurred_at` | 带时区时间 | 是 | 事件发生时刻 |
| `org_id` | UUID 字符串 | 是 | 组织 |
| `site_id` | UUID 字符串或空 | 否 | 站点 |
| `producer` | 字符串 | 是 | 生产方标识 |
| `payload` | 对象 | 是 | 见下 |

## 事件类型

### lead.created

```json
{
  "lead_id": "2cfc78d8-8bcb-47fa-ba58-e47f66d27d70",
  "owner_id": "1e2d3c4b-5a69-4788-9a0b-1c2d3e4f5a61",
  "company": {"name": "星澜智造科技有限公司", "industry": "智能制造"}
}
```

`owner_id` 为空表示未分配，复核人取招商主管。

### company.enrichment.accepted

```json
{
  "lead_id": "2cfc78d8-8bcb-47fa-ba58-e47f66d27d70",
  "accepted_by": "1e2d3c4b-5a69-4788-9a0b-1c2d3e4f5a62",
  "enrichment": {
    "industry": "智能制造",
    "employee_count": 520,
    "annual_revenue_cents": 6800000000,
    "risk_flags": [],
    "site_visits": 4
  }
}
```

`enrichment` 与线索现有数据合并；`industry`、`employee_count`、`annual_revenue_cents` 同时回写线索，`risk_flags` 与 `site_visits` 写入补全字段。

## 处理结果

成功与业务拒绝均返回 202，响应体：

```json
{
  "status": "accepted",
  "event_id": "0f1c2d3e-4a5b-4c6d-8e9f-0a1b2c3d4e5f",
  "result": "assessed",
  "detail": "task:6b1f7d2c-3e4a-4b5c-8d9e-0f1a2b3c4d5e",
  "task_id": "6b1f7d2c-3e4a-4b5c-8d9e-0f1a2b3c4d5e",
  "duplicate": false,
  "quota": {"limit": 300, "used": 1, "remaining": 299, "auto_allowed": true}
}
```

| result | HTTP | 含义 | 生产方动作 |
| --- | --- | --- | --- |
| `assessed` | 202 | 已生成初判版本 | 无 |
| `duplicate` | 202 | `event_id` 已处理 | 无，停止重试 |
| `ignored_event_type` | 202 | 类型不在订阅范围 | 无 |
| `lead_not_found` | 202 | 线索不存在或已删除 | 无 |
| `daily_limit_reached` | 202 | 当日自动触发配额用尽 | 无；由业务员手动触发 |

4xx/5xx 仅在请求本身不可处理时出现：401 签名失败、422 信封字段非法、400 payload 缺少合法 `lead_id`、500 未预期异常。

## 幂等与重试

- `event_id` 唯一：首次处理写入收件箱，重复投递命中已有记录，返回 `duplicate` 且不重复建任务。
- 生产方按指数退避重试 5xx 与网络错误；401/422 不重试，需修复配置或报文。
- 建议重试间隔 1s、5s、30s、2min、10min，超过后转人工排查。
- 事件不保证顺序：同一线索的多次补全事件按到达顺序各生成版本，版本号单调递增。

## 版本与兼容

- `event_version` 用于字段语义变更；新增可选字段不升版本。
- 服务遇到未知 `event_type` 返回 `ignored_event_type`，便于生产方灰度。
- 签名密钥轮换需要双密钥窗口，本单未实现，切换时需短暂停机或双写。
