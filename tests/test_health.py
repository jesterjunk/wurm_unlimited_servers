# SPDX-License-Identifier: AGPL-3.0-only
import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts import update as u, monthly as m
from test_update import A, entry, online, T
from test_monthly import FakeReleases

class HealthTest(unittest.TestCase):
    def test_trigger_from_environment(self):
        for event, expected in [('schedule','scheduled'),('workflow_dispatch','manual'),('push','other')]:
            self.assertEqual(u.collection_trigger({'GITHUB_EVENT_NAME':event,'GITHUB_RUN_ID':'123','GITHUB_RUN_ATTEMPT':'2'}),
                             {'trigger':expected,'run_id':'123','run_attempt':'2'})
        self.assertEqual(u.collection_trigger({'GITHUB_RUN_ID':'not numeric'}), {'trigger':'local'})

    def test_legacy_unknown_and_sorted(self):
        rows=[{'at':'2026-12-07T12:05:00Z','collection':{'trigger':'scheduled','run_id':'12'}},
              {'at':'2026-12-07T12:00:00Z'}]
        self.assertEqual(u.collection_health(rows)['collections'], [
            {'at':'2026-12-07T12:00:00Z','trigger':'unknown'},
            {'at':'2026-12-07T12:05:00Z','trigger':'scheduled','run_id':'12'}])

    def test_persist_and_seal_provenance(self):
        with tempfile.TemporaryDirectory() as temp:
            archive,output=Path(temp)/'archive',Path(temp)/'public'
            def collect(at,event,run):
                with patch.dict('os.environ',{'GITHUB_EVENT_NAME':event,'GITHUB_RUN_ID':run,'GITHUB_RUN_ATTEMPT':'1'}):
                    return u.collect(archive,output,'test',at,discover_fn=lambda _:({A:entry(A)},[]),probe_fn=lambda _:online())
            collect(T,'workflow_dispatch','100')
            collect(T+dt.timedelta(minutes=5),'schedule','101')
            now=T+dt.timedelta(days=1)
            state=collect(now,'schedule','102')
            backend=FakeReleases()
            self.assertEqual(m.seal(archive,now,backend),[T.date().isoformat()])
            u.publish(archive,output,state,now)
            rows=json.loads((output/'data/index.json').read_text())['collection_health']['collections']
            self.assertEqual([r['trigger'] for r in rows],['manual','scheduled','scheduled'])
            self.assertEqual([r['run_id'] for r in rows],['100','101','102'])
            asset=next(v for (tag,name),v in backend.assets.items() if name.endswith('.wuar.gz'))
            path=Path(temp)/'archive.bin.gz';path.write_bytes(asset)
            self.assertEqual([b['collection']['run_id'] for b in m.decode_binary(path)],['100','101'])
