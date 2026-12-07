# Wurm Unlimited Servers

A read-only, automated directory and permanent archive of publicly discoverable Wurm Unlimited servers. No accounts, submissions, voting, advertisements, owner claims, owner descriptions, analytics, or backend. Searching, filtering and sorting happen entirely in the visitor's browser.

Website: <https://jesterjunk.github.io/wurm_unlimited_servers/>

## Install on GitHub Pages

1. Extract the ZIP. Copy **all contents** of the `wurm_unlimited_servers` folder into the root of the public repository (including the hidden `.github` directory). Review and merge with existing files rather than overwriting unrelated work. Commit to the default branch (normally `main`). Do not put the project inside an extra folder in the repository.
2. Obtain a Steam Web API key from <https://steamcommunity.com/dev/apikey>. If a key has been shared, revoke/replace it before use. In the repository, open **Settings → Secrets and variables → Actions → New repository secret**. Name the secret `STEAM_API_KEY`, and paste the new key as its value. Never put it in any source file, public issue, workflow YAML, or generated JSON.
3. In **Settings → Pages**, set **Source** to **GitHub Actions**. If Pages has not previously been enabled, complete that setup first. The workflow uses the `github-pages` environment; make sure its branch rules permit the default branch.
4. Under **Actions**, enable workflows if prompted, select **Update Wurm Unlimited server archive**, and choose **Run workflow** on the default branch. The first successful collection creates the `data` branch automatically, persists observations, and deploys the site. Do not manually create an empty data branch or delete it once it contains history.
5. Check the workflow logs and open the Pages URL. Scheduled updates use `3-58/5 * * * *` (every five minutes at :03, :08, etc.). GitHub's scheduler is best-effort; delayed or skipped runs are possible. In public repositories, schedules can be disabled after prolonged inactivity. To reduce frequency, change the schedule to `3-53/10 * * * *` or `3-48/15 * * * *`.

The workflow needs write access to the `data` branch for its default `GITHUB_TOKEN`; branch protection or organization rules that forbid this push must be adjusted. It does not need a personal access token. Do not force-push or rewrite the data branch. Workflow-level concurrency serializes collection and publishing. GitHub may replace a pending run if a newer run arrives; no fictional observations are inserted for skipped runs.

## What the site shows

- All discovered server records, including offline and unknown records, forever unless the archive itself is lost or deleted.
- Search of current and historical names, addresses, Steam IDs and country names; password and status filters, country filter, sorting in both directions by name, player count, uptime, country, peak players and discovery/last-online dates.
- Global and individual graphs for 24 hours, 7 days, 30 days, 90 days, 1 year and all time, with downloadable JSON. Short ranges use actual collection observations; long ranges use daily averages and daily observed uptime.
- First/last seen, peak player count, last successful query metadata and most recent measurement. Country is an approximate IP-based hosting location, not owner nationality. Unknown country and lock states are represented explicitly.
- The page automatically reloads its static JSON every five minutes. No browser-side Steam API calls and no user data is submitted anywhere.

## Data model and measurements

Discovery uses Steam's `IGameServersService/GetServerList/v1/` for game App ID `366220` (up to 5,000 advertised endpoints). Direct Steam A2S_INFO requests are sent only to publicly routable IPs and reported query ports, not arbitrary address ranges. `402370` is accepted as a dedicated-server game identifier in A2S responses. Some servers may not advertise or answer publicly; discovery is not a guarantee of completeness. Initial history begins with the first successful workflow, not the release of Wurm Unlimited. The project does not scrape Listforge.

**Identity:** A unique reported Steam server ID is preferred for recognizing an address move; otherwise a compatible IP + query port is used. Names are never used as unique identifiers. A conflicting Steam ID at the same endpoint creates a separate permanent record and marks the prior endpoint inactive. Simultaneously advertised endpoints are not merged just because their IDs coincide. Steam IDs can change on restart and IPs can be reassigned; this heuristic can split or conflate records when identity evidence is incomplete. Previous names and addresses are retained. Inactive/reassigned records are not probed unless rediscovered.

**Online:** a verified A2S response. **Offline:** at least two consecutive timeout observations where the collector had independent evidence of working discovery or a successful A2S response. **Unknown:** initial failure, unverified reply, wrong game, reassigned endpoint, or apparent monitoring failure. An all-timeout run with an incomplete or nonempty discovery result is conservatively treated as unknown. Offline is an observation of query availability, not proof the game TCP service is down. Timeout retries are bounded; a missing workflow run is not a failed observation. Status is the most recent observation, and the site warns when collections are stale.

**Observed lifetime uptime:** successful checks / (successful + confirmed offline checks). Unknown checks are excluded. Because offline checks become less frequent as servers age, this is a sampled-check ratio, not a duration-weighted service-level metric; sampling changes can inflate the reported value. The graphs and check counts expose this limitation. The first failed observation is unknown rather than retroactively counted as offline. Zero players means a server replied with zero; unknown/offline counts are null. Global population is the sum of reported counts from each run, not a guarantee of the entire ecosystem's actual population. Global uptime is a ratio across measured server checks, not the fraction of time at least one server is online.

Advertised endpoints are queried every run. Other endpoints are queried at 5 minutes for the first day since the last response (or first discovery), 15 minutes through day 7, hourly through day 30, every six hours through one year, and daily thereafter. Rediscovered endpoints are checked immediately. Queries use up to 20 worker threads, at most two attempts with 2.5-second timeout each. A very large archive can exceed the workflow timeout; adjust frequency, concurrency and architecture as needed.

Country lookups use DB-IP Country Lite MMDB files, cached by month in Actions, with the previous month as fallback. If unavailable, countries remain unknown or retain their last known values. No GeoLite or other account is required. Attribution is displayed in the site footer.

## Persistent archive

The `data` branch contains:

```text
state.json                           # registry, counters and daily summaries
observations/YYYY/MM/YYYY-MM-DD.jsonl # current UTC day's append-only batches
observations/YYYY/MM/YYYY-MM-DD.jsonl.gz # older days, compressed losslessly
```

Every batch records actual UTC time, discovery warnings, aggregate status counts, and each measured server's result and metadata. Older raw observations are compressed, never downsampled or deleted. Historical raw data and registry live in Git, not a short-lived Actions artifact or cache. The public site includes the registry, per-server last-seven-day observations and lifetime daily summaries, and global summaries. It does not deploy the complete raw archive. The footer links to the source and data branch (automatically adjusted for forks).

Each update commits data to the `data` branch before publishing. If deployment fails, the archived observation still exists. The workflow shallow-fetches the branch to avoid downloading all commit history. This can produce up to 105,120 data commits per year at five-minute intervals. GitHub Pages has a 1 GB published-site limit and GitHub imposes storage and acceptable-use limits; indefinite retention on any one provider is not guaranteed. Review storage and usage periodically; maintain independent backups (`git clone --mirror` or equivalent), and migrate archive storage when needed. Compressing completed days reduces checked-out archive size, but does not erase earlier uncompressed Git objects. A slower schedule reduces commits and traffic. Never delete old records merely to improve rankings.

### Published JSON format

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
- [DB-IP Country Lite](https://db-ip.com/db/download/ip-to-country-lite), CC BY 4.0; [attribution license](https://creativecommons.org/licenses/by/4.0/)
- [GitHub Pages custom workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

Unofficial independent community project; not affiliated with or endorsed by Wurm Unlimited, its developers, Valve, Steam or Listforge.
