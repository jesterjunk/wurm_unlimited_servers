# Changelog

## 1.1.2 — 2026-12-07

- Collection-health dashboard with rolling 24-hour counts, intervals and last scheduled observation.
- Persist actual trigger, GitHub run ID and attempt in future raw batches; preserve legacy records as unknown.
- Equivalent explicit five-minute cron minute list; no change to collection interval.
- Check for updated data every minute and keep previously loaded data on refresh errors.
- Existing archive format and daily/monthly release behavior unchanged.

## 1.1.1 — 2026-12-07

- Generate content-hashed JavaScript and CSS URLs to prevent mixed frontend versions after deployment.
- Test deterministic asset naming and matching published contents.
- No change to archive format, collection schedule, or data branch migration.

## 1.1.0 — 2026-12-07

- Daily verified, lossless WUAR1 archives in monthly GitHub Releases; automatic monthly draft publication.
- Read legacy JSONL observations without changing server identifiers or historical statistics.
- Lease-protected generated-branch checkpoints after remote verification; preserve raw source on failure.
- Eight-day duplicate cache keeps short-range graphs continuous across rotation.
- Downloadable archive index and release links; documented open export format.
- Newest and Oldest sorting by permanent first discovery, with visible first-seen column.
- Fix exact game/query address search and all-timeout false downtime; refuse accidental registry reinitialization.
- Guard generated output directory and add archive rotation tests.

## 1.0.1

- GitHub-hosted geolocation database, fallback, cache validation and diagnostics.
