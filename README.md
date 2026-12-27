# Campus Agent — public university notices

This repository contains public university notice indexes, independent of [the website](https://github.com/mykcs/campus-agent) on Vercel Hobby. It updates every two hours through GitHub Actions and **never commits to the Vercel-connected website repo**. Changing notice data therefore does not invoke a Vercel build.

## Sources (current trial)

| Scope | Method | Confidence |
|---|---|---|
| ZJU School of Artificial Intelligence — admissions | [Public college notice index](https://ai.zju.edu.cn/zstz/list1.htm) | Direct public list |
| ZJU School of Computer Science and Technology | [ZJU official public search](https://s2.zju.edu.cn/search/info.do?words=%E8%AE%A1%E7%AE%97%E6%9C%BA%E7%A7%91%E5%AD%A6%E4%B8%8E%E6%8A%80%E6%9C%AF%E5%AD%A6%E9%99%A2) | **Partial search results**, not full college monitoring |
| ZJU School of Software Technology | [ZJU official public search](https://s2.zju.edu.cn/search/info.do?words=%E8%BD%AF%E4%BB%B6%E5%AD%A6%E9%99%A2) | **Partial search results**, not full college monitoring |
| Scholarship notices across ZJU | [ZJU official public search](https://s2.zju.edu.cn/search/info.do?words=%E5%A5%96%E5%AD%A6%E9%87%91) | **Partial search results** |
| ZJU Materials School — student affairs | [Official public student notices](https://mse.zju.edu.cn/51031/list.htm) | Direct public list |
| ZJU History School — student aid | [Official student funding notices](https://ls.zju.edu.cn/65208/list.htm) | Direct public aid list; school-local scope only |
| ZJU College of Engineering — scholarships within student affairs | [Official student affairs notices](https://pi.zju.edu.cn/67027/list.htm) | **Partial**: keyword-filtered from a broader public list |

The college search hits may lag behind source publications, be ranked by relevance rather than chronology, and miss notices. The History School and Engineering College additions are **separate publicly readable college sources**; neither proves whole-ZJU scholarship coverage. They only store a public title, canonical university URL, date and source status; people-list bodies are not mirrored. The website exposes `status: partial` for this reason. When public portals refuse access, this scraper does not bypass campus restrictions.

## Run

~~~sh
uv run --with beautifulsoup4==4.14.2 python -m unittest discover -s tests -v
uv run --with beautifulsoup4==4.14.2 python scripts/collect.py
~~~

The index is `data/notices.json`. Source objects include monitored URL, status, count, check timestamp and last successful timestamp; notice objects include official URL, source ID, department ID, topic IDs, title and possibly a short excerpt. **Dates extracted from article text are unverified candidates; inferred publish dates are marked separately.** Any new source failure is reported in `sources[].status` and `errors`; cached records are marked stale.

The scheduler can be delayed or skipped; data freshness is not a guarantee. Verify [workflow runs](../../actions/workflows/refresh.yml) and the last check timestamp.

## Privacy / rights

Only public HTML and official URLs are accessed. No SSO, school password, session cookie, WebVPN or nonpublic attachments. Applicant rosters and other personal lists are not downloaded and only their title + official URL are indexed. Non-list articles are stored only as short extracts; search-derived entries contain titles and URLs only. Official university pages are authoritative for eligibility, dates and procedures; this project is an independent index, not a school service.

MIT licensed collector code; university content belongs to its respective owners. Never paste secrets, session tokens or personal student records into commits or issues.

## Collector health, audit receipts, and missed schedules

The collector publishes `data/notices.json` and a **bounded, metadata-only**
`data/health-checks.json` receipt (latest 120 attempts). There are three
independent ideas; they should not be conflated:

- **ok**: source was fetched and parsed on this run; **partial** means the
  underlying public search covers only some notices, not that it failed.
- **degraded/error**: a source failed or data quality is suspicious; the
  published notice snapshot retains last-known-good rows where available and
  includes per-source failure status. Failed rows keep `stale: true`, the
  source keeps its last `last_success_at`, and a stable allowlisted
  `last_error_code` (for example `http_403` or `timeout`, never the raw URL or
  request text) records the failure reason.
- **fatal** (for example, a major unexplained count drop, duplicate identities,
  or an aborted complete collection): the previous `data/notices.json` remains
  unchanged. The failed attempt is recorded in `data/health-checks.json`.

Sources declared with `critical: false` are the optional partial-coverage
feeds (the three MIT/Tsinghua reference sources). If only an optional source
fails, the snapshot and receipt still record `status: degraded` with
`blocking: false`, per-source `status: error`, `stale: true` rows and the
failure code; the data is kept truthful instead of claiming recovery. The
collector exits `0` only for that non-blocking optional-source degradation,
so one blocked external site no longer turns every scheduled run red. Any
ZJU/critical source failure, unattributed collector error, fatal data-quality
issue or aborted collection remains `blocking: true` and exits `2`. A source
missing `critical` defaults to critical (fail closed), including older
snapshots and receipts.

The refresh workflow deliberately **commits the truthful health receipt
before failing the job** on a blocking degraded collection. A green run means
the collector found no blocking failure, not that every configured optional
feed is complete or that the cron ran on schedule.

A separate read-only `health-watch.yml` checks both the last snapshot's
`checked_at` and the last recorded attempt every three hours. It fails
(`status: failed`, exit `2`) when the record is more than six hours old,
timestamps are invalid/future, the latest receipt failed, or any critical
source is unhealthy. Fresh optional-source-only degradation is reported as
`status: degraded` with `source_degraded:<source-id>` codes while exiting `0`.
It is **still scheduled by GitHub Actions**: if GitHub stops firing both cron
workflows, neither can reliably notify users. This is a detection aid, not an
external uptime guarantee or opt-in student push notification.

Useful commands:

~~~sh
uv run --with beautifulsoup4==4.14.2 python -m unittest discover -s tests -v
python3 scripts/check_freshness.py --max-age-hours 6
# Test against real public sources without altering production data:
mkdir -p /tmp/campus-health-smoke
cp data/notices.json /tmp/campus-health-smoke/notices.json
uv run --with beautifulsoup4==4.14.2 python scripts/collect.py \
  --output /tmp/campus-health-smoke/notices.json \
  --checks-output /tmp/campus-health-smoke/health-checks.json --fast
~~~

GitHub workflow dispatch and scheduled runs are separate from a student's
actual push-notification experience. PR tasks for alert delivery remain
unfinished; no school credentials, student rosters, or BYOK keys enter the
public health receipt.

## MIT public sources

- [Harvard-MIT HST TWiHST archive](https://hst.mit.edu/news-events/twihst): up to 15 dated newsletter issues, partial coverage.
- [MIT OGE fellowships](https://oge.mit.edu/fellowships/): five official funding reference links, no inferred publication date, current availability or deadline. Partial coverage.

**Status 2026-12-27:** `oge.mit.edu` returns HTTP 403 with a "Just a moment..."
challenge to this collector's plain public HTML request (both the fellowships
page and the site homepage/sitemap). The repository does not bypass the
challenge or increase request volume. The last known-good five reference rows
are retained with `stale: true`; the source shows `status: error`,
`last_success_at: 2026-12-16T05:59:00Z` and `last_error_code: http_403`, and
the snapshot stays `degraded` (non-blocking, optional source) until an allowed
official source succeeds again.

International sources use fixed HTTPS hosts and explicit link patterns; login/external redirects are rejected. Metadata only; no notice body copied. They are optional partial-coverage feeds (`critical: false`), so their single-source failure is visible as degraded without blocking the core ZJU refresh or watchdog. To independently verify a collector candidate in GitHub-hosted CI, manually dispatch `checks.yml` on that branch: it runs a public-source collection into temporary files without committing data.

## Tsinghua public source

[Shenzhen International Graduate School admissions notices](https://www.sigs.tsinghua.edu.cn/_s3/7770/list.psp): recent official public notice titles, URLs and row dates. Partial coverage; no school authentication or applicant details. URL-derived dates are explicitly marked inferred. The central admissions site and other departments are not included in this source.
