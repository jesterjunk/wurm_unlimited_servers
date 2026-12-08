# SPDX-License-Identifier: AGPL-3.0-only
import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from scripts import monthly as m, update as u
from test_update import A, entry, online

UTC = dt.timezone.utc

class FakeReleases:
    def __init__(self):
        self.assets = {}
        self.published = set()
        self.fail = False
    def ensure(self, tag, assets):
        if self.fail:
            raise RuntimeError('simulated upload failure')
        for path in assets:
            data = path.read_bytes()
            key = (tag, path.name)
            if key in self.assets:
                if self.assets[key] != data:
                    raise RuntimeError('asset mismatch')
            elif tag in self.published:
                raise RuntimeError('immutable release')
            else:
                self.assets[key] = data
    def finalize(self, tag, assets, expected):
        self.ensure(tag, assets)
        import hashlib
        for name, digest in expected.items():
            if hashlib.sha256(self.assets[tag, name]).hexdigest() != digest:
                raise RuntimeError('remote verification failure')
        self.published.add(tag)

class RotationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = self.root/'archive'
        self.output = self.root/'public'
        self.backend = FakeReleases()
    def collect(self, at, players=0):
        return u.collect(self.archive, self.output, 'not-a-real-key', at,
                         discover_fn=lambda _: ({A: entry(A)}, []),
                         probe_fn=lambda _: online(players=players))
    def at(self, day, month=12):
        return dt.datetime(2026 if month==12 else 2027, month, day, 12, tzinfo=UTC)
    def test_legacy_and_compact_codec_lossless(self):
        p = self.root/'2026-12-07.jsonl'
        original = {'at':'2026-12-07T12:00:00Z','summary':{},'discovery_errors':[], 'observations': [
            {'id':'abc','players':0,'status':'online','name':'世界','future':{'x':True}},
            {'id':'abc','players':None,'status':'unknown','reason':'timeout'},
            {'id':'xyz','players':65535,'status':'online','name':'other'}]}
        compact = m.encode_batch(original)
        p.write_text(json.dumps(original)+'\n'+json.dumps(compact)+'\n')
        out = self.root/'archive.gz'
        info = m.build_binary([p], out)
        m.verify_binary(out, info)
        self.assertEqual(list(m.decode_binary(out)),[original,original])
        self.assertEqual(info['observations'],6)
        out2=self.root/'archive2.gz'
        m.build_binary([p],out2)
        self.assertEqual(m.sha(out),m.sha(out2))
    def test_daily_then_month_end_preserves_graphs_and_ids(self):
        s=self.collect(self.at(30),4); sid=next(iter(s['servers']))
        self.collect(self.at(31),7)
        self.assertEqual(m.seal(self.archive,self.at(31),self.backend),['2026-12-30'])
        self.assertEqual(self.backend.published,set())
        self.assertEqual(m.seal(self.archive,self.at(31),self.backend),[])
        state=self.collect(self.at(1,1),9)
        self.assertEqual(m.seal(self.archive,self.at(1,1),self.backend),['2026-12-31'])
        self.assertEqual(self.backend.published,{'archive-2026-12'})
        index=json.loads((self.archive/'release-index.json').read_text())
        self.assertTrue(index['months']['2026-12']['published'])
        self.assertEqual(len(index['months']['2026-12']['days']),2)
        u.publish(self.archive,self.output,state,self.at(1,1))
        history=json.loads((self.output/'data'/'servers'/f'{sid}.json').read_text())
        self.assertEqual([x[2] for x in history['recent']],[4,7,9])
        self.assertEqual(state['servers'][sid]['first_seen'],'2026-12-30T12:00:00Z')
    def test_upload_failure_keeps_source(self):
        self.collect(self.at(30));self.collect(self.at(31))
        p=next((self.archive/'observations').rglob('*.gz'))
        digest=m.sha(p)
        self.backend.fail=True
        with self.assertRaises(RuntimeError):m.seal(self.archive,self.at(31),self.backend)
        self.assertEqual(m.sha(p),digest)
        self.backend.fail=False
        self.assertEqual(m.seal(self.archive,self.at(31),self.backend),['2026-12-30'])
    def test_retry_after_remote_upload_before_local_commit(self):
        self.collect(self.at(30));self.collect(self.at(31))
        import shutil
        backup=self.root/'backup';shutil.copytree(self.archive,backup)
        m.seal(self.archive,self.at(31),self.backend)
        shutil.rmtree(self.archive);shutil.copytree(backup,self.archive)
        self.assertEqual(m.seal(self.archive,self.at(31),self.backend),['2026-12-30'])
    def test_missing_state_refuses_new_registry(self):
        self.collect(self.at(30));(self.archive/'state.json').unlink()
        with self.assertRaisesRegex(RuntimeError,'without state'):
            self.collect(self.at(31))
    def test_empty_directory_all_timeouts_unknown(self):
        state=self.collect(self.at(30));sid=next(iter(state['servers']))
        for i in [5,10]:
            state=u.collect(self.archive,self.output,'test',self.at(30)+dt.timedelta(minutes=i),
                            discover_fn=lambda _: ({},[]),probe_fn=lambda _: {'result':'timeout'})
        self.assertEqual(state['servers'][sid]['offline_checks'],0)
        self.assertEqual(state['servers'][sid]['status'],'unknown')
    def test_bad_remote_asset_prevents_retirement(self):
        self.collect(self.at(30));self.collect(self.at(31))
        self.backend.assets['archive-2026-12','2026-12-30-observations.wuar.gz']=b'wrong'
        with self.assertRaises(RuntimeError):m.seal(self.archive,self.at(31),self.backend)
        self.assertTrue(list((self.archive/'observations').rglob('*.gz')))

if __name__=='__main__':unittest.main()
