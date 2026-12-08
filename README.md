# Wurm Unlimited Servers

Version 1.1.2

A read-only, automated directory and permanent archive of publicly discoverable Wurm Unlimited servers. No accounts, submissions, voting, advertisements, owner claims, owner descriptions, analytics, or backend. Searching, filtering and sorting happen entirely in the visitor's browser.

Website: <https://jesterjunk.github.io/wurm_unlimited_servers/>

## Install on GitHub Pages

1. Extract the ZIP. Copy **all contents** of the `wurm_unlimited_servers` folder into the root of the public repository (including the hidden `.github` directory). Review and merge with existing files rather than overwriting unrelated work. Commit to the default branch (`master` in the original repository, often `main` in forks). Do not put the project inside an extra folder in the repository.
2. Obtain a Steam Web API key from <https://steamcommunity.com/dev/apikey>. If a key has been shared, revoke/replace it before use. In the repository, open **Settings → Secrets and variables → Actions → New repository secret**. Name the secret `STEAM_API_KEY`, and paste the new key as its value. Never put it in any source file, public issue, workflow YAML, or generated JSON.
3. In **Settings → Pages**, set **Source** to **GitHub Actions**. If Pages has not previously been enabled, complete that setup first. The workflow uses the `github-pages` environment; make sure its branch rules permit the default branch.
4. Under **Actions**, enable workflows if prompted, select **Update Wurm Unlimited server archive**, and choose **Run workflow** on the default branch. The first successful collection creates the `data` branch automatically, persists observations, and deploys the site. Do not manually create an empty data branch or delete it once it contains history.
5. Check the workflow logs and open the Pages URL. Scheduled updates use `3,8,13,18,23,28,33,38,43,48,53,58 * * * *` (every five minutes at :03, :08, etc.). GitHub's scheduler is best-effort; delayed or skipped runs are possible. In public repositories, schedules can be disabled after prolonged inactivity. To reduce frequency, change the schedule to `3-53/10 * * * *` or `3-48/15 * * * *`.

The workflow needs write access to the `data` branch for its default `GITHUB_TOKEN`; branch protection or organization rules that forbid this push must be adjusted. It does not need a personal access token. The automated daily archival step uses a lease-protected parentless checkpoint on the generated `data` branch after verified archival. This intentionally rewrites the generated branch history, not `main` or release tags. Do not manually force-push it. If branch protection blocks the checkpoint, original data remains in Git and the workflow retries. Workflow-level concurrency serializes collection and publishing. GitHub may replace a pending run if a newer run arrives; no fictional observations are inserted for skipped runs.

## Upgrade from 1.0.x or 1.1.x

Before upgrading, make an independent backup of the existing data branch (for example `git clone --mirror` of the repository). Replace the source files on the default branch, including `.github/workflows/update.yml`. Keep the existing `data` branch and `STEAM_API_KEY` secret unchanged. Run the workflow manually once and look for `Country database ready` and `Country coverage` in the collector output. Existing records are backfilled with country estimates when available; prior raw observations are not rewritten.

## What the site shows

- All discovered server records, including offline and unknown records, forever unless the archive itself is lost or deleted.
- Search of current and historical names, addresses, Steam IDs and country names; password and status filters, country filter, sorting in both directions by name, player count, uptime, country, peak players and discovery/last-online dates. The **Newest** and **Oldest** options use the permanent `first_seen` timestamp and reverse the order of first discovery, not the time last online.
- Global and individual graphs for 24 hours, 7 days, 30 days, 90 days, 1 year and all time, with downloadable JSON. Short ranges use actual collection observations; long ranges use daily averages and daily observed uptime.
- First/last seen, peak player count, last successful query metadata and most recent measurement. Country is an approximate IP-based hosting location, not owner nationality. Unknown country and lock states are represented explicitly.
- The page checks for updated static JSON every minute and updates collection age every 30 seconds. No browser-side Steam API calls and no user data is submitted anywhere.

## Verify automatic scheduling

Open the Actions tab and select **Update Wurm Unlimited server archive**. Check the Event filter for `schedule`. A successful manual run does not demonstrate that the scheduler works. The workflow must be enabled and committed to the default branch (`master` in the original repository). The five-minute cron has been written as an equivalent explicit list of minute values to refresh the schedule registration, but GitHub can still delay or skip runs. If none appear after a reasonable observation period, check the default branch, workflow enabled state, associated actor account status, and [GitHub's scheduling troubleshooting guide](https://docs.github.com/en/actions/how-tos/troubleshoot-workflows).

The website's **Collection health** panel shows the age of the last collection, target interval, recorded collections in the trailing 24 hours, scheduled and manual counts, mean overall and scheduled-only intervals, the last scheduled collection in the available seven-day history, and the ten most recent collection timestamps with links to Actions runs when recorded. These are persisted collection observations, not GitHub queue or failure metrics; use Actions for failed or skipped runs. Historical batches created before 1.1.2 lack event metadata and appear as **Unknown**, even when their actual trigger is known from the Actions UI. They are not rewritten. The panel refreshes age without requiring a page reload. If you change the cron frequency, also update the `target_seconds` value in `collection_health()` in `scripts/update.py`.

## Data model and measurements

Discovery uses Steam's `IGameServersService/GetServerList/v1/` for game App ID `366220` (up to 5,000 advertised endpoints). Direct Steam A2S_INFO requests are sent only to publicly routable IPs and reported query ports, not arbitrary address ranges. `402370` is accepted as a dedicated-server game identifier in A2S responses. Some servers may not advertise or answer publicly; discovery is not a guarantee of completeness. Initial history begins with the first successful workflow, not the release of Wurm Unlimited. The project does not scrape Listforge.

**Identity:** A unique reported Steam server ID is preferred for recognizing an address move; otherwise a compatible IP + query port is used. Names are never used as unique identifiers. A conflicting Steam ID at the same endpoint creates a separate permanent record and marks the prior endpoint inactive. Simultaneously advertised endpoints are not merged just because their IDs coincide. Steam IDs can change on restart and IPs can be reassigned; this heuristic can split or conflate records when identity evidence is incomplete. Previous names and addresses are retained. Inactive/reassigned records are not probed unless rediscovered.

**Online:** a verified A2S response. **Offline:** at least two consecutive timeout observations where at least one direct A2S query succeeded in the same collection. **Unknown:** initial failure, unverified reply, wrong game, reassigned endpoint, or apparent monitoring failure. An all-timeout run is conservatively treated as unknown, including when Steam discovery returns an empty list. Offline is an observation of query availability, not proof the game TCP service is down. Timeout retries are bounded; a missing workflow run is not a failed observation. Status is the most recent observation, and the site warns when collections are stale.

**Observed lifetime uptime:** successful checks / (successful + confirmed offline checks). Unknown checks are excluded. Because offline checks become less frequent as servers age, this is a sampled-check ratio, not a duration-weighted service-level metric; sampling changes can inflate the reported value. The graphs and check counts expose this limitation. The first failed observation is unknown rather than retroactively counted as offline. Zero players means a server replied with zero; unknown/offline counts are null. Global population is the sum of reported counts from each run, not a guarantee of the entire ecosystem's actual population. Global uptime is a ratio across measured server checks, not the fraction of time at least one server is online.

Advertised endpoints are queried every run. Other endpoints are queried at 5 minutes for the first day since the last response (or first discovery), 15 minutes through day 7, hourly through day 30, every six hours through one year, and daily thereafter. Rediscovered endpoints are checked immediately. Queries use up to 20 worker threads, at most two attempts with 2.5-second timeout each. A very large archive can exceed the workflow timeout; adjust frequency, concurrency and architecture as needed.

Country lookups use the GitHub-hosted `server-country` MMDB from sapics/ip-location-db (PDDL 1.0), with its DB-IP Country Lite MMDB (CC BY 4.0) as a fallback. Validated files are cached by ISO week. If both downloads fail, an older cached database is used when available. Failed downloads do not save an empty cache. Country lookups are local; no per-IP external lookup API or additional credentials are required. Existing country values survive lookup failures. Historical observations are never rewritten. The collector reports the provider, HTTP status on failure, and country coverage. Attribution for both sources is displayed in the footer.

## Persistent archive and daily rotation

The generated `data` branch holds:

```text
state.json                           # permanent registry, counters and daily summaries
release-index.json                   # verified daily assets and publication status
observations/YYYY/MM/YYYY-MM-DD.jsonl # current UTC day's append-only batches
observations/YYYY/MM/YYYY-MM-DD.jsonl.gz # completed days awaiting verified archival
recent-cache/YYYY-MM-DD.jsonl.gz      # bounded duplicate cache for recent graphs
```

At each collection, the workflow first persists the raw batch and registry to Git. It then seals every completed UTC day (including any backlog). New active batches use a shared column list instead of repeating field names on every observation. Existing 1.0.x JSONL batches and compressed files remain readable without rewriting their contents. Missing state with existing raw logs or an archive index is a hard error, not an empty new registry.

Each day is encoded in the documented WUAR1 gzip-compressed binary format. A shared metadata dictionary preserves every observation field, including unknown fields, and each row uses a nine-byte binary record (4-byte dictionary index, 1-byte status, 4-byte player count). Actual storage also includes metadata, batch timestamps, collection summaries, headers and gzip overhead. There is no promise of a specific compression ratio. The decoder verifies counts, server UUIDs, timestamps and a SHA-256 hash of canonical decoded observations before upload.

Daily assets go into a **monthly draft GitHub Release**, using the default Actions `GITHUB_TOKEN` with `contents: write` (no personal token). Example:

```text
archive-2026-12
  2026-12-07-observations.wuar.gz
  2026-12-07-manifest.json
  2026-12-08-observations.wuar.gz
  2026-12-08-manifest.json
  ...
  2026-12-manifest.json   # added at month end
  SHA256SUMS.txt          # added at month end
```

Each asset is downloaded and compared byte-for-byte by SHA-256 before its original is retired. Existing same-name assets are verified, never overwritten. At the first successful run after month end, all indexed assets are verified, a monthly manifest and checksums are uploaded, and the draft is published (with `latest=false`). Drafts are visible only to authorized repository users until published. This works with GitHub immutable releases enabled; enable that repository setting if desired. The public site displays ongoing statistics and graphs even before the monthly download is public.

A failed upload, missing/corrupt remote asset, or failed checkpoint push leaves the already-pushed raw observations on `data`. The next run retries. The workflow resets only its disposable local worktree on failure. A corrupt same-name remote asset requires manual inspection; the workflow never clobbers it. The recent cache is kept for eight days to maintain seven-day graphs after rotation; cache pruning removes only duplicate raw data already uploaded. No server UUIDs or recorded measurements are intentionally discarded.

Once the release upload has been verified, the workflow pushes a parentless checkpoint of the **generated data branch only**, using `--force-with-lease` against the exact prior commit. This bounds *reachable* working history instead of leaving up to 105,120 data commits per year reachable. It does not guarantee immediate GitHub garbage collection, reclaim all physical storage, or remove old versions retained by other refs/clones. Release tags target source commits, never working data commits. A force-push restriction may prevent compaction; do not weaken protection on the source branch. Check the Actions logs for archive/checkpoint warnings.

Maintain independent backups of the state, archive index, and **release assets** (a Git mirror alone does not include release assets). GitHub storage, usage limits and availability can change. The permanent registry and daily graph summaries still grow over time; this release does not guarantee indefinite operation or a 50-year storage capacity. Monitor repository and published-site size. Existing historical data remains downloadable through the releases after each month closes.

### Decode a daily archive locally

Download the day's `.wuar.gz` and `-manifest.json` assets from the same release, then run:

```sh
python scripts/monthly.py export 2026-12-07-observations.wuar.gz --manifest 2026-12-07-manifest.json --output 2026-12-07.jsonl
```

The output path must not exist. The export verifies the compressed hash and the decoded logical hash, then emits ordinary JSONL batches with the original observation keys. JSON whitespace and key ordering are canonicalized; values, observation order and all batch fields are preserved. See `ARCHIVE_FORMAT.md` for the open format specification. To restore an archive after loss, use independent backups of `state.json` and `release-index.json` along with all assets; automatic full state reconstruction is not implemented in 1.1.0.

### Published JSON format

- `data/archives.json`: verified daily archive index, checksums, counts and publication status.
- `data/index.json`: latest registry, totals, timestamp and discovery warnings.
- `data/servers/<id>.json`: `recent` arrays `[timestamp, status, players]` and `daily` arrays `[UTC date, online_checks, offline_checks, unknown_checks, sum_of_players, number_of_player_reports, peak_players]`.
- `data/global.json`: `recent` arrays `[timestamp, summary]`; `daily` arrays extend the per-server format with `[sum_of_run_population_totals, number_of_runs_with_player_reports, peak_run_population]`.

## Local development

Requires Python 3.12+ and optionally Node.js for JavaScript syntax checks.

```sh
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/update.py --build-only
python -m http.server 8000 --directory public
```

Open <http://localhost:8000/>. The build-only command produces an empty real archive until a collection is available, not fabricated data. To perform a real collection, set `STEAM_API_KEY` privately in your shell environment, then run `python scripts/update.py`. The local `archive/` directory is persistent and separate from the GitHub data branch. Never upload it over a production archive without merging and verifying the data. Both `archive/` and `public/` are ignored by Git.

## License and sources

Original project code is licensed under **GNU Affero General Public License v3.0 only** (SPDX `AGPL-3.0-only`). Copyright (c) 2026 jesterjunk. See [LICENSE](LICENSE). Third-party dependencies retain their own licenses; game trademarks, third-party data and assets remain subject to their respective rights and terms. No game assets are bundled. The GNU AGPL applies to the project's original software, not automatically to externally collected facts or third-party datasets.

- [Steam Web API Terms of Use](https://steamcommunity.com/dev/apiterms)
- [Steam game server API](https://steamapi.xpaw.me/IGameServersService)
- [Valve A2S protocol](https://developer.valvesoftware.com/wiki/Server_queries)
- [python-a2s](https://github.com/Yepoleb/python-a2s)
- [sapics/ip-location-db](https://github.com/sapics/ip-location-db), server-country dataset under [PDDL 1.0](https://opendatacommons.org/licenses/pddl/1-0/)
- [DB-IP Country Lite](https://db-ip.com/db/download/ip-to-country-lite), CC BY 4.0; [attribution license](https://creativecommons.org/licenses/by/4.0/)
- [GitHub Pages custom workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

Unofficial independent community project; not affiliated with or endorsed by Wurm Unlimited, its developers, Valve, Steam or Listforge.

### Browser asset caching

Generated Pages HTML references content-hashed JavaScript and CSS files. Their URLs remain stable for identical content and change whenever the asset changes, preventing stale unversioned JavaScript from rendering mismatched columns after upgrades. Existing archive state and release assets are unchanged.
