"""Run the same rehearsal against 3.1 and the declarative engine."""
import json
import os
import time
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class Mission(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        for name in ('scenario.json', 'server.py'):
            shutil.copy(ROOT / name, tmp.name)
        self.clock = patch('time.time', return_value=1000)
        self.now = self.clock.start()
        self.addCleanup(self.clock.stop)
        self.load(Path(tmp.name) / 'server.py')

    def load(self, path):
        self.call = runpy.run_path(str(path))['state']

    def send(self, op='', role='crew', **args):
        rev = self.call(role, {})['rev']
        return self.call(role, dict(op=op, rev=rev, **args))

    def drain(self, *keys):
        for key in keys:
            e = self.send(role='bridge')['event']
            self.assertTrue(e, key)
            self.assertEqual(e['key'], key)
            if key in ('incoming', 'banana'):
                self.assertEqual(e['display'], 'audioOnly')
            if key == 'transport':
                self.assertEqual(e['tone'], 'rise')
            if key == 'armed':
                self.assertEqual(e['body'], 'Landing sequence armed. Awaiting confirmation.')
            self.send('ack', 'bridge', id=e['id'])
        self.assertFalse(self.send(role='bridge')['event'])

    def test_flight(self):
        def play(i, *keys):
            self.send('play', num=i)
            self.drain(*keys)

        def scan(i, *extra):
            self.send('scan')
            self.drain('scan'+str(i), *extra)

        def advance(n, cue='incoming'):
            self.assertEqual(self.send('next', 'gm')['n'], n)
            self.drain(cue)

        def chart():
            return self.send(role='bridge')['chart']

        self.assertEqual(chart()['mode'], 'offline')

        coords = [['banana','742-961',False],['delegates','874-296',False]]
        self.assertEqual(self.send(role='gm')['coordinates'], coords)
        for role in ('crew','bridge'):
            self.assertNotIn('coordinates', self.send(role=role))

        def buttons():
            return {b['op']: b for b in self.send()['buttons']}

        self.assertNotIn('specialists', buttons())
        self.assertNotIn('broadcast', buttons())
        self.send('specialists')
        self.send('broadcast')
        self.send('relay')
        self.send('land')
        self.send('energize', code='874296')
        self.drain()
        scan(0)
        self.assertEqual(self.send()['mail'][0], [0, '0400 • Outpost M', True])
        self.assertFalse(self.send('play', num=0)['mail'][0][2])
        bridge = self.send(role='bridge')
        self.assertEqual(bridge['event']['key'], 'distress')
        self.assertEqual(bridge['display']['body'], bridge['event']['body'])
        self.assertNotIn('specialists', buttons())
        self.assertTrue(self.send(role='bridge')['event']['body'].startswith('Any Federation vessel'))
        self.drain('distress')
        self.assertNotIn('specialists', buttons())
        self.assertNotIn('broadcast', buttons())
        self.send('broadcast')
        self.drain()
        self.assertTrue(self.send()['sweep'])
        self.assertFalse(self.send('scan')['sweep'])
        self.assertNotIn('broadcast', buttons())
        self.assertEqual(self.send(role='bridge')['event']['body'],
                         json.loads(Path('scenario.json').read_text())['lines']['scankolob'])
        self.drain('scankolob')
        self.assertFalse(self.send()['sweep'])
        self.assertEqual(buttons()['broadcast']['label'], 'Hail Kolob Prime')
        self.assertEqual(buttons()['broadcast']['style'], 'flash')
        play(0)
        self.send('broadcast')
        self.assertNotIn('broadcast', buttons())
        self.drain('sent')
        self.now.return_value += 4
        self.drain()
        self.send('pause','gm')
        self.now.return_value += 60
        self.drain()
        self.send('pause','gm')
        self.now.return_value += 1
        self.drain('incoming')
        stamp = time.strftime('%H%M', time.localtime(self.now.return_value))
        self.now.return_value += 120
        self.assertEqual(self.send()['mail'][1][1], stamp+' • Kolob Prime')
        self.assertNotIn('specialists', buttons())
        self.send('play', num=1)
        self.assertNotIn('specialists', buttons())
        self.drain('kolob')
        self.assertEqual(buttons()['specialists']['style'], 'bright')
        self.assertFalse(self.send('energize', code='742961')['valid'])
        self.drain()
        self.send('specialists')
        self.assertNotIn('specialists', buttons())
        self.drain('specialists')
        scan(1)
        for code, key in [('742961','banana'),('874296','transport')]:
            self.assertTrue(self.send(code=code)['valid'])
            self.send('energize', code=code)
            self.assertEqual(self.send(role='gm')['coordinates'], coords)
            self.drain(key)
            coords[0][2] = True
        self.assertEqual(self.send(role='gm')['coordinates'], [])
        scan(2)
        advance(1)
        play(2, 'components')
        self.assertEqual(self.send(role='gm')['nextLabel'], 'Geordi confirms repair')
        self.assertEqual(self.send('next','gm')['n'], 2)
        self.now.return_value += 10
        self.assertEqual(self.send(role='gm')['countdowns'], [])
        self.drain('transport')
        self.assertTrue(self.send('phaser')['busy'])
        self.now.return_value += 2.99
        self.drain()
        self.assertEqual(len(self.send()['mail']), 3)
        self.now.return_value += .01
        self.assertTrue(self.send()['mail'][3][2])
        self.drain('incoming')
        self.now.return_value += 15
        self.drain()
        self.assertTrue(self.send()['mail'][3][2])
        self.assertEqual(chart()['mode'], 'offline')
        play(3, 'repair')
        self.assertFalse(self.send()['mail'][3][2])
        play(3)
        self.assertEqual(chart()['mode'], 'online')
        scan(3)
        self.now.return_value += 5
        alert = self.send(role='bridge')['event']
        self.assertTrue(alert['frameAlert'])
        self.assertEqual(chart()['mode'], 'online')
        self.assertNotIn('alertElapsed',self.send())
        self.send(role='bridge', playing=alert['id'])
        self.assertIn('alertElapsed',self.send())
        self.assertEqual(chart()['mode'], 'online')
        self.assertNotIn('alertElapsed',self.send(role='gm'))
        self.send(role='bridge', playing='')
        self.assertNotIn('alertElapsed',self.send())
        self.drain('alert')
        self.assertNotIn('alertElapsed',self.send())
        self.assertEqual(chart()['status'], 'Proximity alert')
        self.assertEqual(chart()['mode'], 'wave')
        self.assertIsNone(self.send(role='bridge')['display'])
        self.assertEqual(chart()['readings'][-1][1], 'Scan required')
        self.assertTrue(self.send()['sweep'])
        self.assertFalse(self.send('scan')['sweep'])
        self.drain('scan4')
        self.assertEqual(chart()['readings'][-1][1], 'Unknown')
        self.now.return_value += 0.75
        self.drain()
        self.assertEqual(len(self.send()['mail']), 4)
        self.now.return_value += 0.25
        self.drain('incoming')
        self.assertFalse(self.send()['sweep'])
        scan(4)
        play(4, 'wave')
        self.assertEqual(chart()['readings'][-1][1], 'Plasma wave')
        scan(5)
        self.assertEqual(buttons()['relay']['label'], 'Send confirmation to relay')
        self.assertNotEqual(buttons()['relay']['style'], 'flash')
        self.send('relay')
        self.drain('relay')
        self.now.return_value += 2
        self.drain('incoming')
        play(5, 'farewell')
        advance(3, 'pocket')
        bridge = self.send(role='bridge')
        self.assertTrue(bridge['lost'])
        self.assertEqual(bridge['previousMode'], 'wave')
        self.assertEqual(bridge['stageAge'], 0)
        self.now.return_value += 2
        self.load(Path('server.py').resolve())
        self.assertEqual(self.send(role='bridge')['stageAge'], 2)
        self.now.return_value += 3
        self.assertGreater(self.send(role='bridge')['stageAge'], 4)
        self.assertEqual(chart()['mode'],'absent')
        self.assertIsNone(self.send(role='bridge')['display'])
        scan(6)
        advance(4)
        self.assertEqual(self.send(role='bridge')['previousMode'], 'absent')
        self.assertFalse(self.send(code='832276')['valid'])
        self.assertEqual(self.send(role='gm')['coordinates'], [])
        self.send('play', num=6)
        self.assertEqual(self.send(role='gm')['coordinates'], [])
        self.assertEqual(chart()['mode'], 'absent')
        self.drain('return')
        self.assertEqual(chart()['mode'], 'array')
        self.send('leave')
        self.assertIsNone(self.send(role='bridge')['display'])
        scan(7)
        self.assertEqual([m[1][7:] for m in self.send()['mail']],
                         ['Outpost M','Kolob Prime'] + ['Relay']*4 + ['[Unidentified]'])
        self.assertEqual(self.send(role='gm')['coordinates'], [['gift','832-276',False]])
        self.assertFalse(self.send()['pad'])
        self.assertFalse(self.send()['guideTransport'])
        for code in ('pad','327693','874296','832275'):
            self.assertFalse(self.send('energize',code=code)['valid'])
            self.drain()
        self.assertTrue(self.send(code='832276')['valid'])
        self.send('energize',code='832276')
        self.drain('transport')
        self.assertTrue(self.send()['transportComplete'])
        self.assertFalse(self.send()['guideTransport'])
        self.assertEqual(self.send(role='gm')['coordinates'], [])
        self.assertEqual(self.send('next','gm')['n'],5)
        self.assertIn('land', buttons())
        self.drain('armed')
        self.assertFalse(self.send()['locked'])
        landing_controls = self.send()['buttons']
        def assert_locked(crew):
            self.assertTrue(crew['locked'])
            self.assertEqual(crew['buttons'], landing_controls)

        assert_locked(self.send('land'))
        landing = self.send(role='bridge')['event']
        self.assertFalse(self.send(role='gm')['clipPlaying'])
        self.send(role='bridge',clip=landing['id'])
        self.assertTrue(self.send(role='gm')['clipPlaying'])
        self.now.return_value += 6.99
        self.assertFalse(self.send(role='bridge')['showEnding'])
        self.now.return_value += 0.01
        bridge = self.send(role='bridge')
        self.assertTrue(bridge['showEnding'])
        self.assertEqual(bridge['event']['id'],landing['id'])
        assert_locked(self.send())
        self.drain('landing')
        assert_locked(self.send())
        self.assertFalse(self.send(role='gm')['clipPlaying'])
        self.send('restore','gm',num=4)
        self.assertFalse(self.send(role='bridge')['showEnding'])
        self.send('next','gm')
        self.drain('armed')
        self.send('land')
        self.send('skip','gm')
        self.assertFalse(self.send(role='bridge')['showEnding'])
        self.now.return_value += 7
        self.assertTrue(self.send(role='bridge')['showEnding'])
        self.assertTrue(self.send()['locked'])
        self.send('scan')
        self.drain()
        self.assertTrue(self.send()['ended'])
        self.send('restore','gm',num=2)
        self.assertEqual(chart()['mode'],'wave')
        self.send('reset','gm')
        self.assertEqual(chart()['mode'],'offline')

    def test_controls(self):
        self.assertEqual(self.send('next','gm')['n'],0)
        self.send('phaser')
        self.load(Path('server.py').resolve())
        self.assertTrue(self.send()['busy'])
        self.send('skip','gm')
        self.drain()
        self.assertEqual(self.send('override','gm')['n'],1)
        self.assertEqual(self.send('restore','gm',num=0)['n'],0)
        self.drain()
        self.assertFalse(self.send('reset','gm')['ready'])


class Engine(unittest.TestCase):
    def setUp(self):
        import json
        self.cfg = json.loads((ROOT/'scenario.json').read_text())

    def test_validation(self):
        from scenario_rules import validate
        from copy import deepcopy
        for group, field, value in [
            ('routes', 'event', 'missing'), ('buttons', 'when', {'stage':'absent'}),
            ('stages','requires','absent'), ('buttons','when',{'typo':'wave'}),
            ('stages','onEnter',[{'deliver':'absent'}]),
            ('stages','onEnter',[{'after':-5,'actions':[],'label':'bad'}]),
        ]:
            with self.subTest(group=group, field=field):
                bad = deepcopy(self.cfg)
                bad[group][0][field] = value
                with self.assertRaises(ValueError):
                    validate(bad)

    def test_custom_scenario(self):
        import json
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        path = Path(tmp.name)
        shutil.copy(ROOT/'server.py', path)
        self.cfg['stages'][0]['onEnter'] = [
            dict(after=4,label='Later',actions=[dict(end=True)]),
            dict(after=2,label='First',actions=[dict(mark='custom')])]
        self.cfg['events']['custom'] = dict(onComplete=[dict(display=dict(title='New',body='Text'))])
        (path/'scenario.json').write_text(json.dumps(self.cfg))
        with patch('time.time', return_value=100) as clock:
            state = runpy.run_path(str(path/'server.py'))['state']
            self.assertEqual(state('gm',{})['countdowns'],[['First',2],['Later',4]])
            rev = state('gm',dict(op='pause',rev=0))['rev']
            clock.return_value += 10
            state = runpy.run_path(str(path/'server.py'))['state']
            state('gm',dict(op='pause',rev=rev))
            clock.return_value += 2
            self.assertEqual(state('bridge',{})['display']['title'],'New')
            self.assertEqual(state('gm',{})['countdowns'],[['Later',2]])
            clock.return_value += 2
            self.assertTrue(state('crew',{})['ended'])
