# SPDX-License-Identifier: AGPL-3.0-only
"""Lossless archive codec and verified, retryable GitHub Release rotation."""
import argparse
import datetime as dt
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

MAGIC = b'WUAR\x01\n'
ROW = struct.Struct('<IBi')  # metadata dictionary index, status, player count (-1=null)
U32 = struct.Struct('<I')
STATUS = ('online', 'offline', 'unknown')
FIELDS = ('id', 'status', 'reason', 'players', 'max_players', 'locked', 'name', 'ip',
          'query_port', 'game_port', 'steam_id', 'country', 'version', 'map')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def encode_batch(batch):
    """Compact new active observations, retaining any future/unknown fields."""
    result = dict(batch)
    result['row_columns'] = list(FIELDS)
    result['observations'] = [ [row[k] for k in FIELDS] if set(row) == set(FIELDS) else row
                               for row in batch['observations'] ]
    return result


def decode_batch(batch):
    batch = dict(batch)
    columns = batch.pop('row_columns', None)
    if columns is not None:
        if not isinstance(columns, list) or len(set(columns)) != len(columns):
            raise ValueError('invalid observation columns')
        rows = []
        for row in batch['observations']:
            if isinstance(row, list):
                if len(row) != len(columns):
                    raise ValueError('invalid observation width')
                row = dict(zip(columns, row))
            rows.append(row)
        batch['observations'] = rows
    return batch


def read_day(path):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as stream:
        for line in stream:
            yield decode_batch(json.loads(line))


def files_for(archive, month):
    root = archive / 'observations' / month[:4] / month[5:]
    paths = sorted(p for p in root.glob('*') if p.is_file())
    seen = set()
    for p in paths:
        if not re.fullmatch(re.escape(month) + r'-\d{2}\.jsonl(?:\.gz)?', p.name):
            raise ValueError(f'Unexpected observation file: {p}')
        day = p.name[:10]
        dt.date.fromisoformat(day)
        if day in seen:
            raise ValueError(f'Duplicate day {day}')
        seen.add(day)
    return paths


def month_batches(paths):
    last = None
    for path in paths:
        for batch in read_day(path):
            at = batch['at']
            if at[:10] != path.name[:10] or (last is not None and at < last):
                raise ValueError(f'Unexpected timestamp/order: {at}')
            last = at
            yield batch


def frame(out, tag, obj):
    data = canonical(obj)
    out.write(tag + U32.pack(len(data)) + data)


def exact(stream, n):
    data = stream.read(n)
    if len(data) != n:
        raise ValueError('truncated archive')
    return data


def read_frame(stream):
    size = U32.unpack(exact(stream, 4))[0]
    if size > 64 * 1024 * 1024:
        raise ValueError('archive frame too large')
    return json.loads(exact(stream, size))


def build_binary(paths, dest):
    """Metadata dictionary + shared timestamps, preserving every field and row order."""
    lookup = {}
    count = batches = 0
    ids = set()
    digest = hashlib.sha256()
    first = last = None
    with dest.open('wb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', filename='', mtime=0) as out:
        out.write(MAGIC)
        for batch in month_batches(paths):
            at = batch['at']
            first = first or at
            last = at
            digest.update(canonical(batch) + b'\n')
            packed = bytearray()
            for row in batch['observations']:
                metadata = {k: v for k, v in row.items() if k not in ('status', 'players')}
                key = canonical(metadata)
                if key not in lookup:
                    lookup[key] = len(lookup)
                    frame(out, b'M', metadata)
                players = row['players']
                if players is not None and (type(players) is not int or not 0 <= players <= 65535):
                    raise ValueError('invalid player count')
                packed.extend(ROW.pack(lookup[key], STATUS.index(row['status']), -1 if players is None else players))
                ids.add(row['id'])
                count += 1
            frame(out, b'B', {k: v for k, v in batch.items() if k != 'observations'})
            out.write(U32.pack(len(batch['observations'])))
            out.write(packed)
            batches += 1
        out.write(b'E')
    return {'collections': batches, 'observations': count, 'server_ids': sorted(ids),
            'first_at': first, 'last_at': last, 'logical_sha256': digest.hexdigest()}


def decode_binary(path):
    metadata = []
    with gzip.open(path, 'rb') as stream:
        if exact(stream, len(MAGIC)) != MAGIC:
            raise ValueError('unknown archive version')
        while True:
            tag = exact(stream, 1)
            if tag == b'M':
                metadata.append(read_frame(stream))
            elif tag == b'B':
                batch = read_frame(stream)
                n = U32.unpack(exact(stream, 4))[0]
                if n > 1_000_000:
                    raise ValueError('too many observations in one batch')
                rows = []
                for _ in range(n):
                    ref, status, players = ROW.unpack(exact(stream, ROW.size))
                    if ref >= len(metadata) or status >= len(STATUS) or not -1 <= players <= 65535:
                        raise ValueError('invalid archive row')
                    rows.append(dict(metadata[ref], status=STATUS[status], players=None if players == -1 else players))
                batch['observations'] = rows
                yield batch
            elif tag == b'E':
                if stream.read(1):
                    raise ValueError('unexpected trailing archive data')
                return
            else:
                raise ValueError('unknown archive frame')


def verify_binary(path, manifest):
    digest = hashlib.sha256()
    count = batches = 0
    ids = set()
    first = last = None
    for batch in decode_binary(path):
        digest.update(canonical(batch) + b'\n')
        first = first or batch['at']
        last = batch['at']
        batches += 1
        count += len(batch['observations'])
        ids.update(row['id'] for row in batch['observations'])
    actual = {'collections': batches, 'observations': count, 'server_ids': sorted(ids),
              'first_at': first, 'last_at': last, 'logical_sha256': digest.hexdigest()}
    if any(manifest[k] != v for k, v in actual.items()):
        raise ValueError('decoded archive does not match source observations')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_index(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_bytes(canonical(value) + b'\n')
    os.replace(temp, path)


class GitHub:
    """Only the standard Actions token is needed; no credentials in arguments."""
    def __init__(self, repo, target):
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo):
            raise ValueError('invalid repository')
        self.repo, self.target = repo, target

    def gh(self, *args, check=True):
        return subprocess.run(['gh', *args, '--repo', self.repo], check=check, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def ensure(self, tag, assets):
        view = self.gh('release', 'view', tag, '--json', 'isDraft,assets', check=False)
        if view.returncode:
            self.gh('release', 'create', tag, '--draft', '--target', self.target,
                    '--title', f'Wurm Unlimited archive {tag[8:]}',
                    '--notes', 'Daily lossless observations. Each day has a SHA-256 manifest.', '--latest=false')
            view = self.gh('release', 'view', tag, '--json', 'isDraft,assets')
        info = json.loads(view.stdout)
        names = {a['name'] for a in info['assets']}
        for asset in assets:
            if asset.name not in names:
                if not info['isDraft']:
                    raise RuntimeError('Published archive missing expected asset; refusing retirement')
                self.gh('release', 'upload', tag, str(asset))
        self.verify_remote(tag, {a.name: sha(a) for a in assets})

    def verify_remote(self, tag, expected):
        with tempfile.TemporaryDirectory() as folder:
            for name, digest in expected.items():
                self.gh('release', 'download', tag, '--pattern', name, '--dir', folder)
                if sha(Path(folder) / name) != digest:
                    raise RuntimeError(f'Uploaded asset checksum mismatch: {name}')

    def finalize(self, tag, assets, expected):
        self.ensure(tag, assets)
        self.verify_remote(tag, expected)
        info = json.loads(self.gh('release', 'view', tag, '--json', 'isDraft').stdout)
        if info['isDraft']:
            self.gh('release', 'edit', tag, '--draft=false', '--latest=false')
        self.verify_remote(tag, expected)
        if json.loads(self.gh('release', 'view', tag, '--json', 'isDraft').stdout)['isDraft']:
            raise RuntimeError('Archive release is still a draft')


def seal(archive, now, backend):
    """Upload each completed UTC day; publish its monthly draft after month end."""
    index_path = archive / 'release-index.json'
    index = json.loads(index_path.read_text()) if index_path.exists() else {'version': 2, 'months': {}}
    if index.get('version') != 2:
        raise ValueError('Unsupported release index version; preserve archive and migrate explicitly')
    cutoff = now.date().isoformat()
    root = archive / 'observations'
    months = sorted({f'{p.parent.name}-{p.name}' for p in root.glob('*/*') if p.is_dir()})
    retired = []
    for month in months:
        if not re.fullmatch(r'\d{4}-\d{2}', month) or month > cutoff[:7]:
            continue
        for path in files_for(archive, month):
            day = path.name[:10]
            if day >= cutoff:
                continue
            tag = f'archive-{month}'
            entry = index['months'].setdefault(month, {'tag': tag, 'published': False, 'days': {}})
            with tempfile.TemporaryDirectory() as folder:
                folder = Path(folder)
                binary = folder / f'{day}-observations.wuar.gz'
                manifest = folder / f'{day}-manifest.json'
                info = build_binary([path], binary)
                info.update(version=1, day=day, format='WUAR1', asset=binary.name,
                            sha256=sha(binary), compressed_bytes=binary.stat().st_size, tag=tag)
                verify_binary(binary, info)
                manifest.write_bytes(canonical(info) + b'\n')
                record = {**info, 'manifest': manifest.name, 'manifest_sha256': sha(manifest)}
                if day in entry['days'] and entry['days'][day] != record:
                    raise RuntimeError(f'Sealed day {day} differs from indexed archive')
                if entry['published'] and day not in entry['days']:
                    raise RuntimeError(f'Unexpected late data for published month {month}; manual recovery required')
                backend.ensure(tag, [binary, manifest])
                if dt.date.fromisoformat(day) >= now.date() - dt.timedelta(days=8):
                    cache = archive / 'recent-cache' / path.name
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    if cache.exists() and sha(cache) != sha(path):
                        raise RuntimeError('Recent cache differs from original')
                    shutil.copy2(path, cache)
                entry['days'][day] = record
                write_index(index_path, index)
                path.unlink()
                retired.append(day)
                print(f'Sealed {day}: {info["observations"]} observations; {info["compressed_bytes"]} bytes')
    for month, entry in sorted(index['months'].items()):
        if month >= cutoff[:7] or entry['published']:
            continue
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            manifest = folder / f'{month}-manifest.json'
            sums = folder / 'SHA256SUMS.txt'
            manifest.write_bytes(canonical({'version': 2, 'month': month, 'days': entry['days']}) + b'\n')
            expected = {}
            for info in entry['days'].values():
                expected[info['asset']] = info['sha256']
                expected[info['manifest']] = info['manifest_sha256']
            expected[manifest.name] = sha(manifest)
            sums.write_text(''.join(f'{digest}  {name}\n' for name, digest in sorted(expected.items())))
            expected[sums.name] = sha(sums)
            backend.finalize(entry['tag'], [manifest, sums], expected)
            entry['published'] = True
            write_index(index_path, index)
            print(f'Published {month}: {len(entry["days"])} archived days')
    return retired


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='command', required=True)
    rotate = sub.add_parser('seal')
    rotate.add_argument('--archive', required=True, type=Path)
    export = sub.add_parser('export')
    export.add_argument('binary', type=Path)
    export.add_argument('--manifest', required=True, type=Path)
    export.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.command == 'seal':
        seal(args.archive, dt.datetime.now(dt.timezone.utc), GitHub(os.environ['GITHUB_REPOSITORY'], os.environ['GITHUB_SHA']))
    else:
        manifest = json.loads(args.manifest.read_text())
        if sha(args.binary) != manifest['sha256']:
            raise ValueError('archive checksum mismatch')
        verify_binary(args.binary, manifest)
        with args.output.open('xb') as out:
            for batch in decode_binary(args.binary):
                out.write(canonical(batch) + b'\n')


if __name__ == '__main__':
    main()
