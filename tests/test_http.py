"""Local smoke test for the pairing URLs, reconnects and role boundaries."""
import json
import os
from pathlib import Path
import runpy
import shutil
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


class Devices(unittest.TestCase):
    def test_devices(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        for name in ('server.py','scenario.json','panel.html'):
            shutil.copy(ROOT/name, tmp.name)
        app = runpy.run_path(str(Path(tmp.name)/'server.py'))
        server = app['ThreadingHTTPServer'](('127.0.0.1',0),app['Handler'])
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{server.server_port}'
        urls = {r:f'{base}/{k}' for k,r in app['roles'].items()}

        def post(role, **data):
            req = Request(urls[role],json.dumps(data).encode(),headers={'Origin':base})
            with urlopen(req,timeout=3) as res:
                return json.load(res)

        for role,url in urls.items():
            with urlopen(url,timeout=3) as response:
                self.assertIn(f"const role='{role}'",response.read().decode())
            post(role)
        self.assertEqual(post('gm')['online'],['bridge','crew'])
        crew = post('crew')
        self.assertFalse(post('crew',op='override',rev=crew['rev'])['busy'])
        post('crew',op='scan',rev=crew['rev'])
        event = post('bridge')['event']
        with urlopen(urls['bridge'],timeout=3):
            self.assertEqual(post('bridge')['event'],event)
        post('bridge',op='ack',id=event['id'])
        self.assertFalse(post('crew',op='scan',rev=crew['rev'])['busy'])
