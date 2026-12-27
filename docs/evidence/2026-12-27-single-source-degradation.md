# 2026-12-27 · MIT OGE 403 与单源非阻塞降级

## 现象（可复现）

- `mykcs/campus-agent-data` 自 2026-12-16 起 `Refresh public ZJU admissions notices` 与 `Public notice freshness watchdog` 每轮都失败；其余 9 个来源正常刷新。
- 2026-12-27 只读核对：`https://oge.mit.edu/fellowships/`、`https://oge.mit.edu/`、`https://oge.mit.edu/wp-sitemap.xml` 均返回 HTTP 403 与 Cloudflare "Just a moment..." challenge（普通公开 HTML GET，未绕过）。`robots.txt` 返回 200，仅 Disallow `/wp-admin/`。
- 固定 base `99dd3e9496c32f2f899fad52217cf8a3fb81eaff` 的隔离本地复现（`scripts/collect.py --fast` 写入临时输出）：`status=degraded`、`exit=2`、唯一 `errors` 为 `mit-oge-funding: HTTPError: HTTP Error 403: Forbidden`；其他来源 `ok/partial` 且 `last_success_at` 推进。`data/notices.json` 中 `mit-oge-funding` 保留 5 条最后成功记录，`last_success_at=2026-12-16T05:59:00Z`。

## 决定

- 不绕过 Cloudflare challenge，不增加请求量；未发现其他获准的 MIT OGE 官方公开资助入口。保留 5 条最后成功样本（`stale: true`），不冒充恢复。
- 把 MIT/Tsinghua 三个 partial 国际来源显式标记为 `critical: false`（可选源）。只有可选源失败时：
  - 快照/收据仍记录 `status: degraded`、`blocking: false`、源 `status: error`、`last_error_code: http_403`、`last_success_at: 2026-12-16T05:59:00Z`；
  - 采集器 exit 0（避免每轮全红），watchdog 输出 `status: degraded` 与 `source_degraded:mit-oge-funding`，exit 0；
  - 缺少 `critical` 字段的旧快照/旧收据按关键源处理（fail closed）。
- 关键 ZJU 来源失败、无法归因的可选源之外的 collector 错误、fatal 数据质量异常、整体收集中止、快照/收据过期或缺失仍为 `blocking` 并 exit 2。
- 源恢复时：`status` 回到 `partial/ok`，清除 `last_error_code` 与缓存行 `stale`，快照与 watchdog 回到 `healthy`。

## 本机验证

- 单元测试：原 37 项 + 新增 11 项 = 48 项通过（`uv run --with beautifulsoup4==4.14.2 python -m unittest discover -s tests -v`）。
- 真实来源隔离复现（新代码，临时输出 `campus-repro-fix/`）：`collect_exit=0`、`status=degraded, blocking=false`；`mit-oge-funding` 为 `error`, `critical=false`, `last_error_code=http_403`, `last_success_at=2026-12-16T05:59:00Z`，5 条缓存行 `stale=true`；其余 9 源刷新正常；watchdog 对新数据 `status=degraded`、`degraded_sources=["mit-oge-funding"]`、`exit=0`。
- 旧生产数据（无 `blocking/critical` 标记）运行新 watchdog 仍 `exit=2`（`latest_collection_not_healthy`, `critical_source_unhealthy`），保持 fail-closed。

## 局限

- 仍与采集同由 GitHub Actions 调度：如果 GitHub 完全停止触发两个 cron，本看门狗无法在仓库外报警（Issue #8 的外部独立 watchdog 不在本次改动范围）。
- 没有新增通知渠道、第三方服务、凭据或生产数据读取；MIT OGE 是否恢复须由其官方入口实际可访问决定。
