# SPDX-License-Identifier: AGPL-3.0-only
"""Collect public Wurm server observations, preserve history, build a static site."""
import argparse
import concurrent.futures
import datetime as dt
import gzip
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid

if __package__:
    from . import monthly
else:
    import monthly

APP_IDS = {366220, 402370}
API = 'https://api.steampowered.com/IGameServersService/GetServerList/v1/'
ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc
RECENT_DAYS = 7


def stamp(now):
    return now.astimezone(UTC).isoformat(timespec='seconds').replace('+00:00', 'Z')


def parse_time(value):
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00'))


def read_json(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        f.write('\n')
    os.replace(f.name, path)


def integer(value, low=0, high=65535):
    try:
        n = int(value)
        return n if low <= n <= high else None
    except (ValueError, TypeError, OverflowError):
        return None


def steam_id(value):
    n = integer(value, 1, 2**64-1)
    return str(n) if n else None


def endpoint(value):
    try:
        host, port = value.rsplit(':', 1)
        ip = ipaddress.ip_address(host.strip('[]'))
        p = integer(port, 1, 65535)
        if not ip.is_global or ip.is_multicast or ip.is_reserved or not p:
            return None
        return str(ip), p
    except (ValueError, AttributeError):
        return None


def address(ip, port):
    return f'[{ip}]:{port}' if ':' in ip else f'{ip}:{port}'


def discover(key):
    found = {}
    errors = []
    for app in (366220,):
        params = urllib.parse.urlencode({'key': key, 'filter': f'\\appid\\{app}', 'limit': 5000})
        try:
            with urllib.request.urlopen(API + '?' + params, timeout=25) as response:
                payload = json.load(response)['response']
            # An explicit list is required. An ambiguous empty object is not proof of absence.
            rows = payload['servers']
            if not isinstance(rows, list):
                raise ValueError('invalid list')
            if len(rows) >= 5000:
                errors.append(f'{app}: discovery limit reached')
            for row in rows:
                ep = endpoint(row.get('addr'))
                if not ep or integer(row.get('appid', app), 1, 2**32-1) not in APP_IDS:
                    continue
                found[ep] = {'ip': ep[0], 'query_port': ep[1],
                             'game_port': integer(row.get('gameport'), 1),
                             'steam_id': steam_id(row.get('steamid')),
                             'name': str(row.get('name') or address(*ep))[:512]}
        except Exception as exc:
            # Exception messages from HTTP libraries can contain the API key.
            errors.append(f'{app}: {type(exc).__name__}')
    return found, errors


GEO_BASE = 'https://github.com/sapics/ip-location-db/releases/download/latest/'
GEO_SOURCES = ('server-country', 'dbip-country')


class Geo:
    def __init__(self, directory, now):
        self.reader = None
        self.source = None
        self.directory = directory
        period = now.strftime('%G-W%V')
        try:
            import maxminddb
            directory.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            print(f'Country lookup unavailable: {type(exc).__name__}', file=sys.stderr)
            return

        def activate(path, source, stale=False):
            try:
                reader = maxminddb.open_database(str(path))
                # Reject files that open but do not contain country records.
                try:
                    sample = reader.get('8.8.8.8') or {}
                    if not re.fullmatch('[A-Z]{2}', sample.get('country', {}).get('iso_code', '')):
                        raise ValueError('missing country data')
                except Exception:
                    reader.close()
                    raise
                self.reader, self.source = reader, source
                print(f'Country database ready: {source} ({"older cache" if stale else period})')
                return True
            except Exception as exc:
                print(f'Country database {path.name}: {type(exc).__name__}', file=sys.stderr)
                return False

        # Use a validated cache before making any network request.
        for source in GEO_SOURCES:
            path = directory / f'{source}-{period}.mmdb'
            if path.exists():
                if activate(path, source):
                    return
                path.unlink(missing_ok=True)
        for source in GEO_SOURCES:
            path = directory / f'{source}-{period}.mmdb'
            temp = None
            try:
                request = urllib.request.Request(GEO_BASE + source + '.mmdb',
                                                 headers={'User-Agent': 'WurmUnlimitedServerArchive/1.1.1'})
                with urllib.request.urlopen(request, timeout=30) as r:
                    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as f:
                        temp = Path(f.name)
                        # Limit disk usage if the response is unexpectedly large.
                        remaining = 64 * 1024 * 1024
                        while chunk := r.read(1024 * 1024):
                            remaining -= len(chunk)
                            if remaining < 0:
                                raise ValueError('country database too large')
                            f.write(chunk)
                os.replace(temp, path)
                if activate(path, source):
                    # Keep only the latest validated database; raw observations are untouched.
                    for old in directory.glob('*.mmdb'):
                        if old != path:
                            old.unlink(missing_ok=True)
                    return
                path.unlink(missing_ok=True)
            except Exception as exc:
                detail = f'HTTP {exc.code}' if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__
                print(f'Country database {source}: {detail}', file=sys.stderr)
            finally:
                if temp is not None:
                    temp.unlink(missing_ok=True)
        # Failed downloads must not erase the previous working dataset.
        older = sorted(directory.glob('*.mmdb'), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in older:
            source = next((x for x in GEO_SOURCES if path.name.startswith(x + '-')), 'DB-IP Lite')
            if activate(path, source, stale=True):
                return
        print('Country lookup unavailable: no usable database', file=sys.stderr)

    def lookup(self, ip):
        if self.reader:
            try:
                data = self.reader.get(ip) or {}
                code = data.get('country', {}).get('iso_code')
                if isinstance(code, str) and re.fullmatch('[A-Z]{2}', code):
                    return code
            except Exception:
                pass
        return None

    def close(self):
        if self.reader:
            self.reader.close()


def probe(ep):
    import a2s
    for attempt in range(2):
        try:
            info = a2s.info(ep, timeout=2.5)
            app = getattr(info, 'game_id', None)
            short = getattr(info, 'app_id', None)
            if app and (int(app) & 0xffffff) not in APP_IDS:
                return {'result': 'wrong_game'}
            if not app and short not in (None, 0) and short not in {x & 0xffff for x in APP_IDS}:
                return {'result': 'wrong_game'}
            # If an older response has no game ID, require recognizable Wurm metadata.
            if not app and short in (None, 0) and 'wurm' not in str(getattr(info, 'game', '')).lower():
                return {'result': 'unverified'}
            return {'result': 'online', 'name': str(info.server_name)[:512],
                    'players': integer(info.player_count), 'max_players': integer(info.max_players),
                    'locked': bool(info.password_protected), 'version': str(getattr(info, 'version', ''))[:128],
                    'map': str(getattr(info, 'map_name', ''))[:256],
                    'steam_id': steam_id(getattr(info, 'steam_id', None)),
                    'game_port': integer(getattr(info, 'port', None), 1)}
        except (TimeoutError, OSError):
            continue
        except Exception:
            return {'result': 'unverified'}
    return {'result': 'timeout'}


def registry_for(state):
    return state['servers']


def new_server(registry, entry, now):
    sid = uuid.uuid4().hex
    registry[sid] = {'id': sid, 'first_seen': now, 'last_seen': None, 'last_checked': None,
                     'last_advertised': None, 'status': 'unknown', 'reason': 'discovered',
                     'country': None, 'players': None, 'max_players': None, 'locked': None,
                     'version': None, 'map': None, 'peak_players': None, 'names': [], 'addresses': [],
                     'failures': 0, 'online_checks': 0, 'offline_checks': 0, 'unknown_checks': 0,
                     'active_endpoint': True, **entry}
    return registry[sid]


def update_identity(s, entry, now):
    for key in ('name', 'ip', 'query_port', 'steam_id', 'game_port'):
        if entry.get(key) is not None:
            s[key] = entry[key]
    if s['name'] not in s['names']:
        s['names'].append(s['name'])
    ep = address(s['ip'], s['query_port'])
    if ep not in s['addresses']:
        s['addresses'].append(ep)


def match(registry, entry, now, advertised_endpoints=()):
    ep = (entry['ip'], entry['query_port'])
    same_ep = [s for s in registry.values() if (s['ip'], s['query_port']) == ep and s['active_endpoint']]
    ident = entry.get('steam_id')
    by_id = [s for s in registry.values() if ident and s.get('steam_id') == ident]
    # Prefer unique Steam ID, otherwise compatible endpoint. Never merge by name alone.
    if len(by_id) == 1 and ((by_id[0]['ip'], by_id[0]['query_port']) == ep or (by_id[0]['ip'], by_id[0]['query_port']) not in advertised_endpoints):
        s = by_id[0]
    else:
        compatible = [x for x in same_ep if not ident or not x.get('steam_id') or x['steam_id'] == ident]
        s = compatible[0] if len(compatible) == 1 else new_server(registry, entry, now)
    for other in same_ep:
        if other['id'] != s['id']:
            other.update(active_endpoint=False, status='unknown', players=None, reason='endpoint_reassigned')
    if (s['ip'], s['query_port']) != ep:
        s.update(country=None, failures=0, status='unknown', players=None, reason='discovered')
    update_identity(s, entry, now)
    s['active_endpoint'] = True
    return s


def due(s, now, advertised):
    if not s['active_endpoint']:
        return False
    if advertised or not s['last_checked'] or not s['last_seen'] and s['failures'] < 3:
        return True
    age = now - parse_time(s['last_seen'] or s['first_seen'])
    interval = 5 if age.days < 1 else 15 if age.days < 7 else 60 if age.days < 30 else 360 if age.days < 365 else 1440
    return (now - parse_time(s['last_checked'])).total_seconds() >= interval * 60 - 15


def apply(s, result, now, reliable):
    kind = result['result']
    s['last_checked'] = now
    s['players'] = None
    if kind == 'online':
        s.update(status='online', reason='a2s_response', failures=0, last_seen=now)
        update_identity(s, result, now)
        for k in ('players', 'max_players', 'locked', 'version', 'map'):
            s[k] = result[k]
        if s['players'] is not None:
            s['peak_players'] = max(s['peak_players'] or 0, s['players'])
    elif kind == 'timeout' and reliable:
        s['failures'] += 1
        s.update(status='offline' if s['failures'] >= 2 else 'unknown', reason='query_timeout')
    else:
        s.update(status='unknown', reason=kind if kind != 'timeout' else 'monitor_unverified', failures=0)
    s[s['status'] + '_checks'] += 1
    return {'id': s['id'], 'status': s['status'], 'reason': s['reason'], 'players': s['players'],
            'max_players': s['max_players'], 'locked': s['locked'], 'name': s['name'], 'ip': s['ip'],
            'query_port': s['query_port'], 'game_port': s['game_port'], 'steam_id': s['steam_id'],
            'country': s['country'], 'version': s['version'], 'map': s['map']}


def bucket():
    return {'online': 0, 'offline': 0, 'unknown': 0, 'player_sum': 0, 'player_n': 0, 'peak': None}


def accumulate(b, status, players):
    b[status] += 1
    if status == 'online' and players is not None:
        b['player_sum'] += players
        b['player_n'] += 1
        b['peak'] = max(b['peak'] or 0, players)


def compact(b):
    return [b['online'], b['offline'], b['unknown'], b['player_sum'], b['player_n'], b['peak']]


def recent_batches(archive, now):
    for offset in reversed(range(RECENT_DAYS + 1)):
        day = (now - dt.timedelta(days=offset)).date().isoformat()
        path = archive / 'observations' / day[:4] / day[5:7] / (day + '.jsonl')
        compressed = path.with_suffix('.jsonl.gz')
        candidates = (path, compressed, archive / 'recent-cache' / path.name,
                      archive / 'recent-cache' / compressed.name)
        source = next((p for p in candidates if p.exists()), None)
        if source is not None:
            for item in monthly.read_day(source):
                if parse_time(item['at']) >= now - dt.timedelta(days=RECENT_DAYS):
                    yield item


def compress_completed_days(archive, today):
    # Lossless compression only. Never discard historical observations.
    for path in (archive / 'observations').rglob('*.jsonl'):
        if path.stem >= today:
            continue
        dest = path.with_suffix('.jsonl.gz')
        if dest.exists():
            # Unexpected duplicate; stop rather than overwrite historical data.
            raise RuntimeError(f'Duplicate archive day: {path.stem}')
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            with gzip.GzipFile(fileobj=temp, mode='wb', mtime=0, filename='') as zipped, path.open('rb') as source:
                shutil.copyfileobj(source, zipped)
        os.replace(temp.name, dest)
        path.unlink()


def collection_trigger(environ):
    """Record the workflow event, not a guess inferred from the timestamp."""
    event = environ.get('GITHUB_EVENT_NAME')
    trigger = {'schedule': 'scheduled', 'workflow_dispatch': 'manual'}.get(event, 'other' if event else 'local')
    result = {'trigger': trigger}
    for field, variable in (('run_id', 'GITHUB_RUN_ID'), ('run_attempt', 'GITHUB_RUN_ATTEMPT')):
        value = environ.get(variable, '')
        if re.fullmatch(r'[0-9]{1,24}', value):
            result[field] = value
    return result


def collection_health(batches):
    """Small read-only rolling view; old batches without metadata remain unknown."""
    rows = []
    for batch in batches:
        meta = batch.get('collection', {})
        trigger = meta.get('trigger', 'unknown')
        if trigger not in ('scheduled', 'manual', 'local', 'other'):
            trigger = 'unknown'
        row = {'at': batch['at'], 'trigger': trigger}
        for field in ('run_id', 'run_attempt'):
            value = meta.get(field, '')
            if isinstance(value, str) and re.fullmatch(r'[0-9]{1,24}', value):
                row[field] = value
        rows.append(row)
    return {'target_seconds': 300, 'retention_days': RECENT_DAYS,
            'collections': sorted(rows, key=lambda r: r['at'])}


def publish(archive, output, state, now):
    if output.resolve() == ROOT.resolve() or output.resolve() in ROOT.resolve().parents or output.resolve() == archive.resolve() or output.resolve() in archive.resolve().parents or archive.resolve() in output.resolve().parents or output.resolve() == (ROOT / 'site').resolve():
        raise ValueError('Output must be a separate generated directory')
    if ROOT.resolve() in output.resolve().parents and output.resolve() != (ROOT / 'public').resolve():
        raise ValueError('Inside the source tree, only public/ may be generated')
    if output.exists():
        if not (output / '.wurm-generated').is_file():
            raise ValueError('Refusing to replace unmarked output directory')
        shutil.rmtree(output)
    shutil.copytree(ROOT / 'site', output)
    (output / '.wurm-generated').touch()
    # Content-addressed assets keep cached HTML/JS/CSS versions from mixing.
    page = output / 'index.html'
    html = page.read_text(encoding='utf-8')
    for filename, attribute in (('app.js', 'src'), ('style.css', 'href')):
        asset = output / filename
        digest = hashlib.sha256(asset.read_bytes()).hexdigest()[:20]
        versioned = f'{asset.stem}.{digest}{asset.suffix}'
        old = f'{attribute}="{filename}"'
        if html.count(old) != 1:
            raise ValueError(f'Expected exactly one reference to {filename}')
        # Retain original paths for previously cached HTML and local tooling.
        shutil.copy2(asset, output / versioned)
        html = html.replace(old, f'{attribute}="{versioned}"')
    page.write_text(html, encoding='utf-8')
    shutil.copy2(ROOT / 'LICENSE', output / 'LICENSE.txt')
    repository = os.environ.get('GITHUB_REPOSITORY', '')
    if re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
        page = output / 'index.html'
        page.write_text(page.read_text(encoding='utf-8').replace('jesterjunk/wurm_unlimited_servers', repository), encoding='utf-8')
    release_index = read_json(archive / 'release-index.json', {'version': 2, 'months': {}})
    write_json(output / 'data' / 'archives.json', {**release_index, 'repository': repository or 'jesterjunk/wurm_unlimited_servers'})
    history = state['daily']
    recent = {sid: [] for sid in state['servers']}
    global_recent = []
    health_batches = []
    for batch in recent_batches(archive, now):
        health_batches.append({k: batch[k] for k in ('at', 'collection') if k in batch})
        at = batch['at']
        for row in batch['observations']:
            recent[row['id']].append([at, row['status'], row['players']])
        global_recent.append([at, batch['summary']])
    rows = []
    for sid, s in state['servers'].items():
        row = {k: v for k, v in s.items() if k not in ('failures',)}
        n = s['online_checks'] + s['offline_checks']
        row['uptime'] = 100 * s['online_checks'] / n if n else None
        rows.append(row)
        write_json(output / 'data' / 'servers' / (sid + '.json'), {
            'recent': recent[sid], 'daily': [[day, *compact(b)] for day, b in sorted(history.get(sid, {}).items())]})
    write_json(output / 'data' / 'index.json', {'version': 1, 'updated_at': state.get('updated_at'),
                'discovery_errors': state.get('discovery_errors', []), 'summary': state.get('summary', {}),
                'servers': rows, 'collection_health': collection_health(health_batches)})
    write_json(output / 'data' / 'global.json', {'recent': global_recent,
               'daily': [[day, *compact(b), b['population_sum'], b['population_n'], b['population_peak']]
                         for day, b in sorted(state['global_daily'].items())]})


def collect(archive, output, key, now=None, geo=None, discover_fn=discover, probe_fn=probe):
    now = now or dt.datetime.now(UTC)
    at = stamp(now)
    archive.mkdir(parents=True, exist_ok=True)
    state_path = archive / 'state.json'
    if not state_path.exists() and ((archive / 'release-index.json').exists() or
            any(p.is_file() for p in (archive / 'observations').rglob('*')) or
            any(p.is_file() for p in (archive / 'recent-cache').rglob('*'))):
        raise RuntimeError('Existing historical archive without state.json; restore state before collecting')
    state = read_json(state_path, {'version': 1, 'servers': {}, 'daily': {}, 'global_daily': {}})
    if state.get('version') != 1 or not all(isinstance(state.get(k), dict) for k in ('servers', 'daily', 'global_daily')):
        raise RuntimeError('Invalid archive state; refusing to reinitialize')
    registry = registry_for(state)
    advertised, errors = discover_fn(key)
    for ep, entry in sorted(advertised.items()):
        s = match(registry, entry, at, advertised)
        s['last_advertised'] = at
    # Backfill unknown countries even for records that are not due for probing.
    if geo:
        for s in registry.values():
            if not s['country'] or s['last_advertised'] == at:
                s['country'] = geo.lookup(s['ip']) or s['country']
    targets = {sid: (s['ip'], s['query_port']) for sid, s in registry.items()
               if due(s, now, (s['ip'], s['query_port']) in advertised)}
    # Bound UDP traffic and run duration even if the historical registry grows.
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
        results = dict(zip(targets, executor.map(probe_fn, targets.values())))
    successful = any(r['result'] == 'online' for r in results.values())
    # Don't interpret an all-timeout run with no independent evidence as downtime.
    reliable = successful
    observations = []
    day = at[:10]
    for sid, result in results.items():
        s = registry[sid]
        if not s['active_endpoint']:
            continue
        if result['result'] == 'online' and s.get('steam_id') and result.get('steam_id') and s['steam_id'] != result['steam_id']:
            entry = {'ip': s['ip'], 'query_port': s['query_port'], 'name': result['name'],
                     'steam_id': result['steam_id'], 'game_port': result['game_port']}
            s = match(registry, entry, at, set(targets.values()))
        if geo and (not s['country'] or s['last_advertised'] == at):
            s['country'] = geo.lookup(s['ip']) or s['country']
        row = apply(s, result, at, reliable)
        observations.append(row)
        accumulate(state['daily'].setdefault(s['id'], {}).setdefault(day, bucket()), row['status'], row['players'])
    summary = {k: sum(s['status'] == k for s in registry.values()) for k in ('online', 'offline', 'unknown')}
    summary.update(total=len(registry), checked=len(observations),
                   players=sum(r['players'] for r in observations if r['status'] == 'online' and r['players'] is not None),
                   player_reports=sum(r['status'] == 'online' and r['players'] is not None for r in observations),
                   advertised=len(advertised),
                   **{'check_' + k: sum(r['status'] == k for r in observations) for k in ('online', 'offline', 'unknown')})
    g = state['global_daily'].setdefault(day, {**bucket(), 'population_sum': 0, 'population_n': 0, 'population_peak': None})
    for row in observations:
        accumulate(g, row['status'], row['players'])
    if summary['player_reports']:
        g['population_sum'] += summary['players']
        g['population_n'] += 1
        g['population_peak'] = max(g['population_peak'] or 0, summary['players'])
    path = archive / 'observations' / day[:4] / day[5:7] / (day + '.jsonl')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as f:
        f.write(json.dumps(monthly.encode_batch({'at': at, 'collection': collection_trigger(os.environ), 'discovery_errors': errors, 'summary': summary, 'observations': observations}), ensure_ascii=False, separators=(',', ':')) + '\n')
    state.update(updated_at=at, discovery_errors=errors, summary=summary)
    write_json(state_path, state)
    compress_completed_days(archive, day)
    for cached in (archive / 'recent-cache').glob('*.jsonl*'):
        if cached.name[:10] < (now.date() - dt.timedelta(days=8)).isoformat():
            cached.unlink()  # Verified duplicate of a sealed month, not authoritative data.
    publish(archive, output, state, now)
    if geo:
        located = sum(bool(s['country']) for s in registry.values())
        print(f'Country coverage: {located}/{len(registry)} records')
    print(f"Registry: {summary['total']}; checked: {summary['checked']}; online: {summary['online']}; discovery warnings: {len(errors)}")
    return state


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--archive', type=Path, default=ROOT / 'archive')
    parser.add_argument('--output', type=Path, default=ROOT / 'public')
    parser.add_argument('--geo-cache', type=Path, default=ROOT / '.cache' / 'geo')
    parser.add_argument('--build-only', action='store_true', help='Build without network calls or changing archive')
    args = parser.parse_args()
    now = dt.datetime.now(UTC)
    if args.build_only:
        state = read_json(args.archive / 'state.json', {'servers': {}, 'daily': {}, 'global_daily': {}})
        publish(args.archive, args.output, state, now)
        return
    key = os.environ.get('STEAM_API_KEY', '').strip()
    if not key:
        parser.error('STEAM_API_KEY is required (use an Actions secret).')
    import a2s  # Fail early if dependency is missing; do not record false outages.
    geo = Geo(args.geo_cache, now)
    try:
        collect(args.archive, args.output, key, now, geo)
    finally:
        geo.close()


if __name__ == '__main__':
    main()
