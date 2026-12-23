"""Local smoke test for the pairing URLs, reconnects and role boundaries."""
import json
import os
import re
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
        for name in ('server.py','scenario.json','panel.html','debug.html','theme.css'):
            shutil.copy(ROOT/name, tmp.name)
        app = runpy.run_path(str(Path(tmp.name)/'server.py'))
        server = app['ThreadingHTTPServer'](('127.0.0.1',0),app['Handler'])
        base = f'http://127.0.0.1:{server.server_port}'
        server.setup = app['pairing_page'](base)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with urlopen(base+'/setup',timeout=3) as response:
            pairing = response.read().decode()
            self.assertIn('href="/debug"',pairing)
            self.assertNotIn('ENABLE SOUND',pairing)
            self.assertIn('href="/'+next(k for k,r in app['roles'].items() if r=='bridge')+'">OPEN BRIDGE',pairing)
            self.assertEqual(pairing.count('<svg'),2)
        with urlopen(base+'/debug',timeout=3) as response:
            frames = re.findall(r'<iframe [^>]*src="(/[^"]+)"',response.read().decode())
        self.assertEqual(len(frames),3)
        urls = dict(zip(('bridge','crew','gm'),[base+path for path in frames]))
        self.assertEqual(urls,{r:f'{base}/{k}' for k,r in app['roles'].items()})

        def post(role, **data):
            req = Request(urls[role],json.dumps(data).encode(),headers={'Origin':base})
            with urlopen(req,timeout=3) as res:
                return json.load(res)

        with urlopen(base+'/theme.css',timeout=3) as response:
            self.assertEqual(response.headers.get_content_type(), 'text/css')
            self.assertIn(b'data:font/woff;base64,',response.read())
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
