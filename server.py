import json, time, socket, secrets, threading, webbrowser, os, subprocess
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import qrcode

os.chdir(Path(__file__).resolve().parent)
cfg=json.loads(Path('scenario.json').read_text())
steps=cfg['steps']
messages=cfg['messages']
lines=cfg['lines']
save=Path('session.json')
lock=threading.Lock()
roles={secrets.token_hex(12):r for r in ('bridge','crew','gm')}
seen={}
screen='Main'
def fresh():
    return dict(n=0,display=None,due=None,done=[],mail=[0],queue=[],rev=0,start=time.time(),paused=False)
s=json.loads(save.read_text()) if save.exists() else fresh()
history=s.pop('history',{})
def persist():
    tmp=save.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(s,history=history)))
    tmp.replace(save)
def cue(key,title='',finish='',body=None):
    s['queue'].append(dict(id=secrets.token_hex(8),key=key,title=title,finish=finish,
                           body=lines.get(key,'') if body is None else body))
def deliver(i):
    if i not in s['mail']:
        cue('incoming')
        s['mail'].append(i)
def mark(k):
    if not k or k in s['done']:return
    s['done'].append(k)
    if k=='scan4':deliver(4)
    if k in cfg['delays']:
        s['due']=[k,time.time()+cfg['delays'][k]]

def tick():
    if not s['due'] or s['paused']:return
    k,deadline=s['due']
    if time.time()<deadline:return
    s['due']=None
    if k=='repair':
        mark('alert')
        cue('alert','PROXIMITY ALERT')
    else:deliver(1 if k=='sent' else 5)
    s['rev']=secrets.token_hex(6)
    persist()

def present(title,body):
    s['display']=dict(title=title,body=body)

def scan():
    n=s['n']
    d=s['done']
    if 'return' in d:return 7
    if n>=3:return 6
    if 'wave' in d:return 5
    if 'alert' in d:return 4
    if 'repair' in d:return 3
    if 'delegates' in d:return 2
    return int('kolob' in d)
def destination(code):
    d=s['done']
    if s['n']==0 and 'delegates' not in d:
        j=int('banana' in d)
        if code==cfg['coordinates'][j]:return ['banana','delegates'][j]
    if 'return' in d and 'gift' not in d and code=='pad':return 'gift'
def advance():
    n=s['n']
    if n>=len(steps):return
    history[str(n)]=json.loads(json.dumps(s))
    s['n']=n=n+1
    if n in (1,2,4):deliver({1:2,2:3,4:6}[n])
    if n==3:
        cue('pocket','SUBSPACE CONTACT LOST','pocket')
def action(role,a):
    global s,screen
    op=a.get('op')
    q=s['queue']
    d=s['done']
    n=s['n']
    if role=='crew' and op=='leave':
        s['display']=None
        return
    if role=='bridge':
        if op=='ack' and q and q[0]['id']==a.get('id'):mark(q.pop(0)['finish'])
        return
    if a.get('rev')!=s['rev']:return
    if role=='gm':
        if op=='reset':
            s=fresh()
            history.clear()
        elif op=='restore' and str(a.get('num')) in history:
            i=a['num']
            s=json.loads(json.dumps(history[str(i)]))
            for k in list(history):
                if int(k)>=i:del history[k]
        elif op=='pause':
            if s['paused']:
                delta=time.time()-s['paused']
                s['start']+=delta
                if s['due']:s['due'][1]+=delta
            s['paused']=False if s['paused'] else time.time()
        elif op=='skip' and q:mark(q.pop(0)['finish'])
        elif op=='override' and n<len(steps):
            q.clear();s['due']=None
            mark(steps[n][2])
            advance()
        elif op=='next' and not q and not s['paused'] and n<len(steps) and steps[n][2] in d:advance()
        return
    if role!='crew' or q or s['paused'] or 'landing' in d:return
    if op=='phaser':cue('phaser')
    elif op=='scan':
        k='scan'+str(scan())
        cue(k,'Sensor sweep',k)
    elif op=='play' and a.get('num') in s['mail']:
        i=a['num']
        title,k=messages[i]
        body=('Computer • Received at 0400 hours\n\n' if i==0 else '')+lines[k]
        present(title,body)
        if k not in d:
            if i==0:cue('archive',title,body=body)
            cue(k,title,k,body)
    elif op in ('specialists','broadcast','relay'):
        k,title={'specialists':('specialists','Contact specialists'),
                 'broadcast':('sent','System-wide distress call response'),
                 'relay':('relay','Message to relay')}[op]
        if k in d or (k=='sent' and 'specialists' not in d) or (k=='relay' and ('wave' not in d or n!=2)):return
        present(title,lines[k])
        cue(k,title,k)
    elif op=='energize':
        k=destination(a.get('code'))
        if k:cue('banana' if k=='banana' else 'transport','',k)
    elif op=='land' and n==5:cue('landing','Landing sequence','landing')
def state(role,a):
    global screen
    tick()
    seen[role]=time.time()
    if role=='crew':screen=a.get('screen','Main')
    if a.get('op'):
        before=json.dumps(s)
        action(role,a)
        if before!=json.dumps(s):
            s['rev']=secrets.token_hex(6)
            persist()
    n=s['n']
    q=s['queue']
    d=s['done']
    out=dict(rev=s['rev'],paused=bool(s['paused']),busy=bool(q),ended='landing' in d)
    if role=='bridge':
        out.update(event=q[0] if q else None,display=s['display'],lost=n>=3 and 'return' not in d)
    elif role=='crew':
        out.update(mail=[[i,messages[i][0],messages[i][1] not in d] for i in s['mail']],
          aligned=True,organic='wave' in d,pad=bool(destination('pad')),valid=bool(destination(a.get('code'))),
          target=sum(k in d for k in ['banana','delegates','gift']),sweep='alert' in d and 'scan4' not in d,
          specialists='specialists' not in d,broadcast='specialists' in d and 'sent' not in d,
          relay='wave' in d and n==2 and 'relay' not in d,land=n==5)
    else:
        out.update(countdown=[s['due'][0],max(0,round(s['due'][1]-(s['paused'] or time.time()),1))] if s['due'] else None,n=n,step=steps[n] if n<len(steps) else ['Await landing','Crew engages landing sequence.',''],
          ready=n<len(steps) and steps[n][2] in d,screen=screen,online=[r for r in ['bridge','crew'] if time.time()-seen.get(r,0)<5],
          elapsed=int((s['paused'] or time.time())-s['start']),history=[[i,steps[int(i)][0]] for i in history])
    return out
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        if self.path=='/setup' and self.client_address[0]=='127.0.0.1':return self.send(setup.encode(),'text/html')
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
    setup='<body style="background:#101423;color:#ffc27a;text-align:center;font:21px system-ui"><h2>03 / PRIVATE PAIRING</h2>'
    for token,role in roles.items():
        url=base+'/'+token
        print(role,url,flush=True)
        if role=='bridge':
            bridge=url
            continue
        qr=qrcode.QRCode(border=4)
        qr.add_data(url)
        grid=qr.get_matrix()
        setup+=f'<div style="display:inline-block;margin:18px">{role.upper()}<br><svg width="290" height="290" viewBox="0 0 {len(grid)} {len(grid)}" shape-rendering="crispEdges"><rect width="100%" height="100%" fill="white"/>'
        setup+=''.join(f'<rect x="{x}" y="{y}" width="1" height="1"/>' for y,row in enumerate(grid) for x,v in enumerate(row) if v)+'</svg></div>'
    setup+=f'<p><a style="color:white" href="{bridge}">OPEN BRIDGE  →  ENABLE SOUND</a></p>'
    webbrowser.open(f'http://127.0.0.1:{server.server_port}/setup')
    server.serve_forever()
