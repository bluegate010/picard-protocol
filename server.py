"""Three-device mission host. Story decisions live in scenario.json."""
import hashlib
import json, time, socket, secrets, threading, webbrowser, os, subprocess
from copy import deepcopy
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import qrcode
from scenario_rules import validate

os.chdir(Path(__file__).resolve().parent)
cfg = json.loads(Path('scenario.json').read_text(encoding='utf8'))
validate(cfg)
scenario_id = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()
steps = cfg['stages']
indices = {step['id']: i for i, step in enumerate(steps)}
messages = cfg['messages']
events = cfg['events']
save = Path('session-v4.json')
lock = threading.Lock()
roles = {secrets.token_hex(12): r for r in ('bridge','crew','gm')}
seen = {}
playing_id = None
# Playback is transient. Never resume a flashing frame from a saved checkpoint.
alert_started = None
screen = 'Main'


def receipt(key):
    return messages[key].get('received') or time.strftime('%H%M', time.localtime(time.time()))


def fresh():
    return dict(scenario=scenario_id, n=0, display=None, timers=[], done=[], mail=list(cfg['initialMail']),
                received={k: receipt(k) for k in cfg['initialMail']},
                queue=[], rev=0, start=time.time(), paused=False, ended=False)


s = fresh()
history = {}


def persist():
    tmp = save.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(s, history=history)))
    tmp.replace(save)


def matches(rule):
    for test, value in rule.items():
        if test == 'stage' and s['n'] != indices[value]:
            return False
        if test == 'minStage' and s['n'] < indices[value]:
            return False
        keys = value if isinstance(value, list) else [value]
        if test == 'completed' and not all(k in s['done'] for k in keys):
            return False
        if test == 'notCompleted' and any(k in s['done'] for k in keys):
            return False
    return True


def available(section):
    return [item for item in cfg[section] if matches(item['when'])]


def sensor_event():
    return next(r['event'] for r in cfg['sensors']['rules'] if matches(r['when']))


def cue(key, title='', finish=False, body=None):
    event = events[key]
    if 'endingAfter' in event:
        s['endingAt'] = time.time() + event['endingAfter']
    audio = event.get('audio', key)
    s['queue'].append(dict(
        id=secrets.token_hex(8), key=audio, title=title, frameAlert=event.get('frameAlert', False),
        finish=key if finish else '', body=cfg['lines'].get(audio,'') if body is None else body,
        display=event.get('display'), mute=event.get('mute',False), tone=event.get('tone', events.get(audio, {}).get('tone'))))


def mark(key):
    if key and key not in s['done']:
        s['done'].append(key)
        run(events[key].get('onComplete', []))


def run(actions):
    for action in actions:
        if 'deliver' in action:
            key = action['deliver']
            if key not in s['mail']:
                if action.get('autoplay'):
                    s['display'] = None
                    cue(key, messages[key]['title'], True)
                else:
                    cue(cfg['notification'])
                s['mail'].append(key)
                s['received'][key] = receipt(key)
        elif 'cue' in action:
            cue(action['cue'], action.get('title',''), action.get('finish',False))
        elif 'mark' in action:
            mark(action['mark'])
        elif 'display' in action:
            s['display'] = action['display']
        elif 'after' in action:
            deadline = (s['paused'] or time.time()) + action['after']
            s['timers'].append(dict(due=deadline, label=action['label'], actions=action['actions'],
                                    reserveAudio=action.get('reserveAudio', False)))
            s['timers'].sort(key=lambda timer: timer['due'])
        elif 'end' in action:
            s['ended'] = True


if save.exists():
    saved = json.loads(save.read_text())
    if saved.get('scenario') == scenario_id:
        s = saved
        history = s.pop('history', {})
    else:
        print('Scenario changed. Starting a fresh rehearsal.')
        run(steps[0].get('onEnter', []))
else:
    run(steps[0].get('onEnter', []))


def tick():
    if s['paused']:
        return
    while s['timers'] and s['timers'][0]['due'] <= time.time():
        run(s['timers'].pop(0)['actions'])


def chart_state():
    chart = cfg['views'].get('chart')
    if chart:
        return next(item for item in chart['states'] if matches(item['when']))
    return {}


def advance():
    n = s['n']
    history[str(n)] = deepcopy(s)
    previous = chart_state().get('mode')
    s['n'] += 1
    run(steps[n+1].get('onEnter', []))
    s['transition'] = dict(previous=previous, started=time.time())


def gm(op, a):
    global s
    n = s['n']
    gate = steps[n].get('requires')
    if op == 'reset':
        s = fresh()
        history.clear()
        run(steps[0].get("onEnter", []))
    elif op == 'restore' and type(a.get('num')) is int and str(a['num']) in history:
        i = a['num']
        s = deepcopy(history[str(i)])
        for k in list(history):
            if int(k) >= i:
                del history[k]
    elif op == 'pause':
        now = time.time()
        if s['paused']:
            delta = now - s['paused']
            s['start'] += delta
            for timer in s['timers']:
                timer['due'] += delta
        s['paused'] = False if s['paused'] else now
    elif op == 'skip' and s['queue']:
        mark(s['queue'].pop(0)['finish'])
    elif op == 'override' and gate:
        s['queue'].clear()
        s['timers'].clear()
        mark(gate)
        advance()
    elif op == 'next' and not s['queue'] and not s['paused'] and gate in s['done']:
        advance()


def audio_reserved():
    return any(t.get('reserveAudio') for t in s['timers'])


def action(role, a):
    op = a.get('op')
    q = s['queue']
    if role == 'crew' and op == 'leave':
        s['display'] = None
        return
    if role == 'bridge':
        if op == 'ack' and q and q[0]['id'] == a.get('id'):
            mark(q.pop(0)['finish'])
        return
    if a.get('rev') != s['rev']:
        return
    if role == 'gm':
        gm(op, a)
        return
    if role != 'crew' or q or audio_reserved() or s['paused'] or s['ended']:
        return
    if op == 'scan':
        cue(sensor_event(), cfg['sensors']['label'], True)
    elif op == 'play':
        i = a.get('num')
        if type(i) is not int or not 0 <= i < len(s['mail']):
            return
        key = s['mail'][i]
        message = messages[key]
        title = message['title']
        body = message.get('prefix','') + cfg['lines'][key]
        s['display'] = dict(title=title, body=body)
        if key not in s['done']:
            if 'intro' in message:
                cue(message['intro'], title)
            cue(key, title, True)
    elif op == 'energize':
        for route in available('routes'):
            if route['code'] == a.get('code'):
                cue(route['event'], finish=True)
                break
    else:
        for button in available('buttons'):
            if button['op'] == op:
                key = button['event']
                if button['pin']:
                    s['display'] = dict(title=button['title'], body=cfg['lines'][key])
                cue(key, button['title'], button['finish'])
                break


def state(role, a):
    global screen, alert_started, playing_id
    if s['timers'] and not s['paused'] and s['timers'][0]['due'] <= time.time():
        tick()
        s['rev'] = secrets.token_hex(6)
        persist()
    seen[role] = time.time()
    if role == 'crew':
        screen = a.get('screen','Main')
    if a.get('op'):
        before = deepcopy(s)
        action(role, a)
        if before != s:
            s['rev'] = secrets.token_hex(6)
            persist()
    n, q, done = s['n'], s['queue'], s['done']
    if role == 'bridge' and 'clip' in a:
        playing_id = a['clip']
    if not q or q[0]['id'] != playing_id:
        playing_id = None
    if not q or not q[0].get('frameAlert'):
        alert_started = None
    elif role == 'bridge' and 'playing' in a:
        if a['playing'] != q[0]['id']:
            alert_started = None
        elif alert_started is None:
            alert_started = time.monotonic()
    views = cfg['views']
    out = dict(rev=s['rev'], paused=bool(s['paused']), busy=bool(q), ended=s['ended'],
               ending=views['ending'])
    if role == 'bridge':
        out['showEnding'] = time.time() >= s['endingAt'] if 'endingAt' in s else s['ended']
        if 'chart' in views:
            chart = views['chart']
            current = chart_state()
            if 'transition' in s:
                transition = s['transition']
                out['previousMode'] = transition['previous']
                out['stageAge'] = max(0, time.time()-transition['started'])
            out['chart'] = dict(labels=chart['labels'], mode=current['mode'],
                                status=current['status'], readings=current['readings'])
        out.update(event=q[0] if q else None, display=s['display'],
                   lost=matches(views['lost']['when']), lostView=views['lost'],
                   ambient=cfg['ambient'], clips=sorted({v.get('audio',k) for k,v in events.items()}))
    elif role == 'crew':
        out['busy'] = bool(q) or audio_reserved()
        routes = available('routes')
        pad = next((r['label'] for r in routes if r['code']=='pad'), '')
        # Lock navigation as soon as the closing clip starts, before its acknowledgment.
        pending = {clip['finish'] for clip in q}
        transport_complete = any((r['code']=='pad' or r.get('showComplete')) and r['event'] in done
                                 for r in cfg['routes'])
        flashes = cfg['sensors']['flashWhen']
        sweep = any(matches(rule) for rule in flashes) if isinstance(flashes,list) else matches(flashes)
        finishing = q and events.get(q[0]['finish'], {}).get('onComplete', [])
        if alert_started is not None and time.time()-seen.get('bridge',0) < 2:
            out['alertElapsed'] = time.monotonic()-alert_started
        locked = s['ended'] or any(a.get('end') for a in finishing)
        out.update(locked=locked,
                   mail=[[i, s['received'][k] + ' • ' + messages[k]['title'],
                          k not in done and k not in pending] for i,k in enumerate(s['mail'])],
                   buttons=[{k:b[k] for k in ('op','label','location','style')} for b in available('buttons')
                            if locked or b['event'] not in pending],
                   warning=views['inhibit']['text'] if matches(views['inhibit']['when']) else '',
                   pad=pad, transportComplete=transport_complete and not routes,
                   guideTransport=any(r.get('guide') and r['event'] not in pending for r in routes),
                   valid=any(r['code']==a.get('code') for r in routes),
                   target=[r['event'] for r in routes], sweep=sweep and sensor_event() not in pending,
                   sensorLabel=cfg['sensors']['label'])
    else:
        now = s['paused'] or time.time()
        step = steps[n]
        gate = step.get('requires','')
        # Show the whole stage's numeric routes, including the next locked one.
        out['coordinates'] = [
            [r['event'], r['code'][:3] + '-' + r['code'][3:], r['event'] in done]
            for r in cfg['routes'] if r['code'] != 'pad'
            and r['when'].get('stage') == step['id'] and gate not in done
            and matches(r.get('gmWhen',{}))
        ]
        out['nextLabel'] = step.get('nextLabel',step['title'])
        out['clipPlaying'] = bool(playing_id and time.time()-seen.get('bridge',0) < 2)
        out.update(countdowns=[[t['label'],max(0,round(t['due']-now,1))] for t in s['timers']],
                   n=n, total=len(steps)-1, step=[step['title'],step['note'],gate],
                   ready=gate in done, screen=screen, online=[r for r in ['bridge','crew'] if time.time()-seen.get(r,0)<5],
                   elapsed=int(now-s['start']), history=[[i,steps[int(i)]['title']] for i in history])
    return out


def pairing_page(base):
    setup='<body style="background:#101423;color:#ffc27a;text-align:center;font:21px system-ui"><h2>04 / PRIVATE PAIRING</h2>'
    for token,role in roles.items():
        url=base+'/'+token
        if role=='bridge':
            bridge='/'+token
            continue
        qr=qrcode.QRCode(border=4)
        qr.add_data(url)
        grid=qr.get_matrix()
        setup+=f'<div style="display:inline-block;margin:18px">{role.upper()}<br><svg width="290" height="290" viewBox="0 0 {len(grid)} {len(grid)}" shape-rendering="crispEdges"><rect width="100%" height="100%" fill="white"/>'
        setup+=''.join(f'<rect x="{x}" y="{y}" width="1" height="1"/>' for y,row in enumerate(grid) for x,v in enumerate(row) if v)+'</svg></div>'
    setup+=f'<p><a style="color:white" href="{bridge}">OPEN BRIDGE</a></p>'
    return setup + '<p><a style="color:#abcaff" href="/debug">DEBUG • OPEN ALL THREE VIEWS</a></p>'


def debug_page():
    page = Path('debug.html').read_text(encoding='utf8')
    for token, role in roles.items():
        page = page.replace(f'__{role}__', token)
    return page


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        if self.path == '/theme.css':
            return self.send(Path('theme.css').read_bytes(), 'text/css; charset=utf-8')
        if self.path in ('/setup', '/debug'):
            if self.client_address[0] != '127.0.0.1':
                return self.send_error(404)
            page = self.server.setup if self.path == '/setup' else debug_page()
            return self.send(page.encode(), 'text/html; charset=utf-8')
        token,_,part=self.path[1:].partition('/')
        role=roles.get(token)
        if not role:return self.send_error(404)
        if not part:return self.send(Path('panel.html').read_text().replace('__ROLE__',role).encode(),'text/html')
        if role=='bridge' and part.startswith('audio/') and Path(part).parent==Path('audio') and Path(part).suffix=='.mp3' and Path(part).is_file():
            return self.send(Path(part).read_bytes(),'audio/mpeg')
        self.send_error(404)
    def do_POST(self):
        role=roles.get(self.path[1:])
        if not role or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
        try:
            size=int(self.headers['Content-Length'])
            if not 0<size<2048:raise ValueError
            a=json.loads(self.rfile.read(size))
            with lock:data=json.dumps(state(role,a)).encode()
        except (ValueError,TypeError,KeyError,AttributeError):return self.send_error(400)
        self.send(data,'application/json')
    def send(self,data,mime):
        self.send_response(200)
        self.send_header('Content-Type',mime)
        if self.path in ('/setup', '/debug'):
            self.send_header('Content-Security-Policy', "frame-ancestors 'none'")
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)
if __name__=='__main__':
    ip='127.0.0.1'
    for dev in ['en0','en1','en2']:
        try:ip=subprocess.check_output(['/usr/sbin/ipconfig','getifaddr',dev],text=True).strip()
        except OSError:continue
        if ip:break
    if not ip or ip=='127.0.0.1':ip=socket.gethostbyname(socket.gethostname())
    server=ThreadingHTTPServer(('',0),Handler)
    base=f'http://{ip}:{server.server_port}'
    for token, role in roles.items():
        print(role, base+'/'+token, flush=True)
    server.setup = pairing_page(base)
    webbrowser.open(f'http://127.0.0.1:{server.server_port}/setup')
    server.serve_forever()
