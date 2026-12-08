# SPDX-License-Identifier: AGPL-3.0-only
import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from scripts import update as u

A = ('8.8.8.8', 27016)
B = ('1.1.1.1', 27016)
T = dt.datetime(2026, 12, 7, 12, tzinfo=dt.timezone.utc)


def entry(ep, name='Test server', sid='101'):
    return dict(ip=ep[0], query_port=ep[1], name=name, steam_id=sid, game_port=3724)


def online(name='Test server', sid='101', players=0, locked=False):
    return dict(result='online', name=name, steam_id=sid, players=players, max_players=100,
                locked=locked, version='1.9', map='Adventure', game_port=3724)


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.archive, self.output = root/'data', root/'public'

    def run_at(self, mins, entries, responses, errors=()):
        return u.collect(self.archive, self.output, 'test-key-not-real', T+dt.timedelta(minutes=mins),
                         discover_fn=lambda _: (entries, list(errors)),
                         probe_fn=lambda ep: responses.get(ep, {'result':'timeout'}))

    def test_permanent_history_and_unknown(self):
        s = self.run_at(0, {A:entry(A), B:entry(B, 'Other', '102')}, {A:online(), B:online('Other','102',4)})
        a = next(r for r in s['servers'].values() if r['ip']==A[0]); aid=a['id']
        self.assertEqual(a['players'],0)
        self.assertEqual(s['summary']['players'],4)
        s = self.run_at(5, {B:entry(B,'Other','102')}, {B:online('Other','102',5)})
        self.assertEqual(s['servers'][aid]['status'],'unknown')
        s = self.run_at(10, {B:entry(B,'Other','102')}, {B:online('Other','102',6)})
        self.assertEqual(s['servers'][aid]['status'],'offline')
        self.assertIsNone(s['servers'][aid]['players'])
        s = self.run_at(15, {A:entry(A,'Renamed'), B:entry(B,'Other','102')}, {A:online('Renamed',players=9,locked=True),B:online('Other','102')})
        a=s['servers'][aid];self.assertEqual(a['names'],['Test server','Renamed']);self.assertTrue(a['locked'])
        self.assertEqual(a['peak_players'],9)
        self.assertEqual(len(s['servers']),2)
        index=json.loads((self.output/'data/index.json').read_text())
        a=next(x for x in index['servers'] if x['id']==aid)
        self.assertAlmostEqual(a['uptime'],200/3)
        h=json.loads((self.output/f'data/servers/{aid}.json').read_text())
        self.assertEqual([r[1] for r in h['recent']],['online','unknown','offline','online'])
        self.assertEqual(len(list((self.archive/'observations').rglob('*.jsonl'))),1)
        self.assertEqual(len(next((self.archive/'observations').rglob('*.jsonl')).read_text().splitlines()),4)
        g=json.loads((self.output/'data/global.json').read_text());self.assertEqual(g['recent'][-1][1]['check_online'],2)
        self.assertEqual(g['daily'][0][7:],[24,4,9])

    def test_monitor_failure_not_downtime(self):
        s=self.run_at(0,{A:entry(A)},{A:online()});aid=next(iter(s['servers']))
        for m in (5,10):
            s=self.run_at(m,{}, {}, ['API failure'])
        self.assertEqual(s['servers'][aid]['status'],'unknown')
        self.assertEqual(s['servers'][aid]['offline_checks'],0)

    def test_steam_id_move_and_endpoint_reuse(self):
        s=self.run_at(0,{A:entry(A)},{A:online()});aid=next(iter(s['servers']))
        s=self.run_at(5,{B:entry(B,'Moved')},{B:online('Moved')})
        self.assertEqual(len(s['servers']),1);self.assertEqual(s['servers'][aid]['ip'],B[0])
        self.assertEqual(len(s['servers'][aid]['addresses']),2)
        s=self.run_at(10,{B:entry(B,'New','999')},{B:online('New','999')})
        self.assertEqual(len(s['servers']),2);self.assertFalse(s['servers'][aid]['active_endpoint'])

    def test_never_merge_simultaneous_endpoints(self):
        s=self.run_at(0,{A:entry(A),B:entry(B)},{A:online(),B:online()})
        self.assertEqual(len(s['servers']),2)
        self.assertEqual(s['summary']['online'],2)

    def test_public_addresses_only(self):
        for x in ['127.0.0.1:27016','10.1.2.3:27016','169.254.169.254:80','224.0.0.1:27016','example.com:27016','8.8.8.8:0','192.0.2.1:27016']:
            self.assertIsNone(u.endpoint(x), x)
        self.assertEqual(u.endpoint('8.8.8.8:27016'),A)

    def test_compressed_history_is_retained(self):
        s=self.run_at(0,{A:entry(A)},{A:online()}); aid=next(iter(s['servers']))
        s=self.run_at(24*60,{A:entry(A)},{A:online(players=4)})
        files=list((self.archive/'observations').rglob('*.jsonl.gz'))
        self.assertEqual(len(files),1)
        import gzip
        self.assertEqual(next(u.monthly.read_day(files[0]))['observations'][0]['players'],0)
        h=json.loads((self.output/f'data/servers/{aid}.json').read_text())
        self.assertEqual([r[2] for r in h['recent']],[0,4])

    def test_content_addressed_assets(self):
        import hashlib
        state = {'servers': {}, 'daily': {}, 'global_daily': {}}
        u.publish(self.archive, self.output, state, T)
        html = (self.output / 'index.html').read_text()
        for name, attr in [('app.js', 'src'), ('style.css', 'href')]:
            original = u.ROOT / 'site' / name
            digest = hashlib.sha256(original.read_bytes()).hexdigest()[:20]
            versioned = f'{original.stem}.{digest}{original.suffix}'
            self.assertIn(f'{attr}="{versioned}"', html)
            self.assertEqual((self.output / versioned).read_bytes(), original.read_bytes())
        u.publish(self.archive, self.output, state, T + dt.timedelta(minutes=5))
        self.assertEqual((self.output / 'index.html').read_text(), html)

    def test_empty_build(self):
        u.publish(self.archive,self.output,{'servers':{},'daily':{},'global_daily':{}},T)
        self.assertEqual(json.loads((self.output/'data/index.json').read_text())['servers'],[])

if __name__=='__main__':unittest.main()
