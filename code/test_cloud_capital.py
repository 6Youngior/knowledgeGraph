from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from cloud_capital import CN, DATA, SOURCES, baseline, check, publish, sync


class CloudCapitalTests(TestCase):
    def setUp(self):
        # Keep synthetic failure warnings and fabricated dates out of the real
        # GitHub Actions summary and annotations.
        for guard in (patch('cloud_capital.print'), patch.dict('os.environ',{'GITHUB_STEP_SUMMARY':''})):
            guard.start()
            self.addCleanup(guard.stop)
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.now = datetime(2026,12,13,10,tzinfo=CN)
        self.status = dict(checked=self.now.isoformat(), sources={k:'2026-12-11' for k in SOURCES})

    def test_runner_restores_prior_data_and_fails_closed(self):
        with patch('cloud_capital.refresh', return_value=self.status):
            first=publish(DATA,self.folder,self.now)
        first['snapshot']['main']['002335.SZ'][0]=123
        path=self.folder/'market.json'
        path.write_text(json.dumps(first))
        with patch('cloud_capital.refresh', return_value=self.status):
            second=publish(DATA,self.folder,self.now)
        self.assertEqual(second['snapshot']['main']['002335.SZ'][0],123)
        before=path.read_bytes()
        self.status['sources']={k:'保留上次数据' for k in SOURCES}
        with patch('cloud_capital.refresh',return_value=self.status),self.assertRaises(RuntimeError):
            publish(DATA,self.folder,self.now)
        self.assertEqual(path.read_bytes(),before)

    def test_client_atomic_and_offline(self):
        doc=dict(version=1,status=self.status,**baseline(DATA))
        with patch('cloud_capital.baseline',return_value=baseline(DATA)),patch('cloud_capital.subprocess.check_output') as get,patch.dict('os.environ',{'FINGRAPH_OFFLINE':'0','FINGRAPH_AS_OF':''}):
            get.return_value=json.dumps(doc).encode()
            sync(self.folder,self.now)
            path=self.folder/'daily/github.json'
            before=path.read_bytes()
            doc['history']['margin']['days'][-1]='2026-12-09'
            get.return_value=json.dumps(doc).encode()
            with self.assertRaises(ValueError):sync(self.folder,self.now)
            self.assertEqual(before,path.read_bytes())
            with patch.dict('os.environ',{'FINGRAPH_OFFLINE':'1'}),self.assertRaises(ValueError):
                sync(self.folder,self.now)
            self.assertEqual(get.call_count,2)

    def test_future_source_rejected(self):
        doc=dict(version=1,status=self.status,**baseline(DATA))
        doc['snapshot']['day']='2026-12-18'
        with self.assertRaises(ValueError):
            check(doc,baseline(DATA),self.now.date())
