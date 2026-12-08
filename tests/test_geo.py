# SPDX-License-Identifier: AGPL-3.0-only
import datetime as dt
import io
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from scripts import update as u
from test_update import A, T, entry, online


class FakeReader:
    def get(self, ip):
        return {'country': {'iso_code': 'US'}}

    def close(self):
        pass


class GeoTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.cache = self.root / 'geo'
        self.cache.mkdir()
        self.period = T.strftime('%G-W%V')
        def open_database(path):
            if Path(path).read_bytes() != b'valid mock mmdb':
                raise ValueError('invalid database')
            return FakeReader()
        modules = patch.dict('sys.modules', {'maxminddb': types.SimpleNamespace(open_database=open_database)})
        modules.start()
        self.addCleanup(modules.stop)

    def fail(self, request, **kwargs):
        raise HTTPError(request.full_url, 403, 'Forbidden', {}, None)

    def test_primary_download_and_cached_reuse(self):
        with patch.object(u.urllib.request, 'urlopen', return_value=io.BytesIO(b'valid mock mmdb')) as request:
            geo = u.Geo(self.cache, T)
            self.assertEqual(geo.source, 'server-country')
            self.assertEqual(geo.lookup(A[0]), 'US')
            self.assertTrue(request.call_args.args[0].full_url.endswith('/server-country.mmdb'))
            geo.close()
        with patch.object(u.urllib.request, 'urlopen', side_effect=AssertionError('unexpected network')) as request:
            geo = u.Geo(self.cache, T)
            self.assertEqual(geo.lookup(A[0]), 'US')
            request.assert_not_called()
            geo.close()

    def test_http_error_uses_secondary(self):
        def fetch(request, **kwargs):
            if request.full_url.endswith('/server-country.mmdb'):
                return self.fail(request)
            return io.BytesIO(b'valid mock mmdb')
        with patch.object(u.urllib.request, 'urlopen', side_effect=fetch):
            geo = u.Geo(self.cache, T)
            self.assertEqual(geo.source, 'dbip-country')
            self.assertEqual(geo.lookup(A[0]), 'US')
            geo.close()

    def test_download_failure_uses_older_cache(self):
        older = self.cache / 'server-country-2026-W48.mmdb'
        older.write_bytes(b'valid mock mmdb')
        with patch.object(u.urllib.request, 'urlopen', side_effect=self.fail):
            geo = u.Geo(self.cache, T)
            self.assertEqual(geo.lookup(A[0]), 'US')
            self.assertEqual(list(self.cache.iterdir()), [older])
            geo.close()

    def test_corrupt_cache_is_replaced(self):
        current = self.cache / f'server-country-{self.period}.mmdb'
        current.write_bytes(b'invalid')
        with patch.object(u.urllib.request, 'urlopen', return_value=io.BytesIO(b'valid mock mmdb')):
            geo = u.Geo(self.cache, T)
            self.assertEqual(geo.lookup(A[0]), 'US')
            self.assertEqual(current.read_bytes(), b'valid mock mmdb')
            geo.close()

    def test_no_database_does_not_leave_empty_cache(self):
        with patch.object(u.urllib.request, 'urlopen', side_effect=self.fail):
            geo = u.Geo(self.cache, T)
            self.assertIsNone(geo.lookup(A[0]))
            self.assertEqual(list(self.cache.iterdir()), [])
            geo.close()

    def test_backfill_preserves_existing_id_and_observations(self):
        archive, output = self.root / 'archive', self.root / 'public'
        args = dict(discover_fn=lambda _: ({A: entry(A)}, []), probe_fn=lambda _: online())
        before = u.collect(archive, output, 'fake', T, **args)
        sid = next(iter(before['servers']))
        raw = next((archive / 'observations').rglob('*.jsonl'))
        prior = raw.read_bytes()
        geo = Mock()
        geo.lookup.return_value = 'US'
        after = u.collect(archive, output, 'fake', T + dt.timedelta(minutes=5), geo=geo, **args)
        self.assertEqual(list(after['servers']), [sid])
        self.assertEqual(after['servers'][sid]['country'], 'US')
        self.assertTrue(raw.read_bytes().startswith(prior))
        self.assertEqual(after['servers'][sid]['online_checks'], 2)


if __name__ == '__main__':
    unittest.main()
