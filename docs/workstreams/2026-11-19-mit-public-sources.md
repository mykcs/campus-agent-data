# MIT 公开招生、研究生资助与校园通知源 [Task spec only]

> Status: Draft · TASK SPEC ONLY · Implementation: NOT DONE
> Workstream: mit-public-notices · Size: M · Confidence: 中

## 目标及原因
让 Campus Agent 读取 MIT 无需登录的学校/学院公告、研究生资助机会，给学生可追踪的官方来源，成为独立于浙大网络与网站模板的第一所跨国样本。

## 来源与当前事实
- 来源：[Campus Agent 总索引](https://github.com/mykcs/campus-agent/issues/5)、[产品愿望](https://github.com/mykcs/campus-agent/blob/main/docs/wish/PRODUCT-WISHES.md)。
- 已有：当前 collector 的固定域名白名单和 `zju-` 字段是浙大专用；MIT Mobile、OGE 与学院页面在产品调研中被列为候选，并未入公开数据 JSON。
- 待核实：哪些 MIT/学院官方 RSS、财务资助公开栏目目前无需 MIT Touchstone；不将任何私有 Pivot、Atlas 或 Sloan 账号页面当成公开 feed。

## 范围
- 包含：核实至少一个 MIT 官方公告/资助类别的公开稳定列表，优先研究生资助；建立来源登记、栏目分页/增量抓取、发布时间、官方链接、School/Department/category/topic、状态与地区时区。
- 不包含：MIT 身份认证、私人课程/财务记录、美国全部大学收录、自动判资格或跨学校前端完整 UI（后续 site 工作线）。

## 规模、依赖与顺序
- M：首个非 ZJU 来源的数据合同泛化/抓取适配器/fixture 是中等规模，真实来源接口未知；在单个 PR 内完成一个 MIT 学校级公共入口，不顺带做清华。
- 依赖：源健康工作线确定的状态/告警合同；站点多学校选择 PR 才能完成最终用户界面。
- 下一个动作：验证 MIT 官方公开栏目/RSS URL、robots/许可、最近真实公告样本；记录 `public yes/no` 后选择首个来源。

## 预计实施方案
1. 核实官方 https 站点及公开栏目，不从 Google 搜索摘要当作全部公告，也不抓校内私有系统。
2. 最小泛化来源注册机制；每来源固定允许的主机、标题/日期/官方 URL 与 source status；保留非公开地址的拒绝行为。
3. 用真实截取的公开 fixture 与只读 GitHub-hosted 检查验证去重、内容权利/敏感信息最小化。

## 验收（DoD）
- [ ] 至少一个真实 MIT 官方公开来源在 CI/授权真实环境可重复访问（不同日期两次或可重复 fixture + 一次在线核验），至少两个具备真实官方 URL 的公告项；否则保持 blocker，不宣称已接入。
- [ ] 公开 JSON 新增 `mit` 所属的 source/notice ID、官方 URL、主题与精确 status；不影响现有浙大 5 源状态。
- [ ] URL 主机/跳转检查、重复 ID、发布时间与时区、无登录/无私人数据负例有自动化测试。
- [ ] Actions 与 Python 测试通过；来源 coverage、抓取失败/partial 明确写入 README。
- [ ] 给 site 多校前端一个无密钥可消费的样本 JSON contract。

## 安全、隐私、资源与恢复
仅公开 MIT 官方来源，限制频率和页面大小，不调用模型和付费数据平台。不凭大学账号私自登录，不变更 Vercel 项目。可回滚 adapter 配置，不清除历史数据。

## 证据与进度
- 规格审查：根据项目现状与产品需求；真实 MIT URL 和公开可访问性 **未在本任务规格中验证**。
- 实施：NOT DONE
- 集成验收：NOT RUN
- 最近核对：2026-11-19 PT；PR 当前 head 需复核。

## 2026-11-24 implementation and evidence

Implemented two fixed MIT public source adapters: HST TWiHST dated newsletter issues, and OGE official funding reference pages. Both are partial: the newsletter is not an opportunity-level complete feed, and funding references have no assumed publication date, deadline, or open application status. Source timestamps, region, department and canonical MIT URL remain separate. No article bodies, rosters or MIT login are fetched.

Local live run 2026-11-24 16:43 UTC: **105 notices / 9 sources / 0 errors**; 15 HST issues + 5 OGE references, prior seven ZJU sources retained. 36/36 unit tests pass, including strict host/path, duplicate links, no inferred funding deadline and stale-cache on error. GitHub manual read-only smoke uses temporary output, not branch or production data commits. Production readback remains an independent gate.

## 2026-12-27 MIT OGE 403 boundary

`oge.mit.edu/fellowships/` (plus the site homepage and sitemap) returned HTTP 403 with a Cloudflare challenge to the collector's plain public request. No bypass or request expansion was attempted; the five last-known-good OGE reference rows remain cached with `stale: true`, source `last_success_at: 2026-12-16T05:59:00Z` and `last_error_code: http_403`. The three partial international sources are now explicitly optional (`critical: false`): optional-source-only failure remains visible as `degraded` (`blocking: false`) without failing the core refresh/watchdog, while critical sources, unattributed errors, fatal anomalies and stale/missing receipts still fail closed. See [2026-12-27 evidence](../evidence/2026-12-27-single-source-degradation.md).

## 2027-01-02 官方人工参考链接（只供人工查阅，不属于自动采集源）

本轮只补充人工阅读入口；不改 collector、source registry、workflow、generated notices/health、stale/degraded 状态、schedule 或展示自动公告入口。原 `mit-oge-funding` 来源、五条 OGE 参考链接及 2026-12-27 403 说明保持原样。

以下官方 URL 于 2027-01-02 UTC（新加坡 2027-01-02；洛杉矶 2027-01-02）只读核查为公开可达；均为常青参考页或项目入口，不承诺实时开放状态或截止日期，实际资格、申请时间与页面更新以官方原文为准。这些链接仅供人工查阅，不等于自动采集与再发布许可，也不把它们当作新的当前公告。

### MIT Student Financial Services（SFS）官方资助参考页

- [Graduate funding and aid](https://sfs.mit.edu/graduate-students/funding-and-aid/graduate-funding-and-aid/)：MIT 研究生资助类型与院系分散管理概览（RA/TA、fellowships、traineeships、scholarships、grants 等）；常青说明，无实时开放/截止信息。
- [Departmental funding](https://sfs.mit.edu/graduate-students/funding-and-aid/departmental-funding/)：RA/TA、部门资助与 MIT Presidential Fellowships、OGE stipend awards、OGE fellowships 概览，并回链 OGE 页面。
- [Outside fellowships and scholarships](https://sfs.mit.edu/graduate-students/funding-and-aid/outside-fellowships-scholarships/)：外部 fellowship/scholarship 概览，并回链 OGE 外部资助入口；国际学生/外部资助线索以原文为准。

与现有五条 OGE 参考链接的关系：以上 SFS 页面可回链到其中 3 条——OGE Awards & Fellowships（Departmental funding）、Presidential Fellowships（Departmental funding）与 External Fellowships（Outside fellowships and scholarships）；Hugh Hampton Young Fellowship 暂缺同类可访问官方入口；NSF GRFP 见下方 NSF 官方页面。

### National Science Foundation（NSF）官方 GRFP 入口

- [NSF Graduate Research Fellowship Program（GRFP）项目页](https://www.nsf.gov/funding/opportunities/grfp-nsf-graduate-research-fellowship-program)：官方 funding opportunity、solicitation 链接与项目概览；常青项目页，更新日期和申请周期以 NSF 原文为准。
- [NSF GRFP initiative 页面](https://www.nsf.gov/funding/initiatives/grfp)：官方项目入口；当前/下一周期的申请截止信息只在官方页面发布时生效，不在此复制可能过期的日期。
- [NSF GRFP eligibility](https://www.nsf.gov/funding/initiatives/grfp/eligibility)：官方资格说明（如公民/国民/永久居民身份、早期全日制研究型 STEM 研究生等条件，以原文为准）。

这些 NSF 页面补充第五条中的 NSF GRFP 官方入口（1 条），不替代 OGE 的其余校内/外部资助索引；不得把常青页面当成新公告或据此生成截止日期。SFS/NSF 的 robots 与公开可读性不等于内容开放许可；自动采集、长期监控与再发布许可均未在本节确认。人工查阅时请直接打开官方原文核对。
