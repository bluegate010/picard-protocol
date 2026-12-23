"""Validate the mission before opening a listener or pairing devices."""
import math
import re


def check(ok, message):
    if not ok:
        raise ValueError('scenario.json: ' + message)


def validate(cfg):
    try:
        _validate(cfg)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f'scenario.json: missing or malformed field {exc}') from exc


def _validate(cfg):
    events = cfg['events']
    stages = cfg['stages']
    ids = [s['id'] for s in stages]
    check(ids and len(ids) == len(set(ids)), 'missing or duplicate stage')
    check(all(isinstance(k,str) and k for k in ids), 'invalid stage ID')

    def event(k):
        check(k in events, f'unknown event {k}')

    def condition(rule):
        for test, value in rule.items():
            if test in ('stage','minStage'):
                check(value in ids, f'unknown stage {value}')
            else:
                check(test in ('completed','notCompleted'), f'unknown condition {test}')
                for k in value if isinstance(value,list) else [value]:
                    event(k)

    def text(obj, *fields):
        for field in fields:
            check(isinstance(obj[field],str), f'invalid {field}')

    def actions(items):
        check(isinstance(items,list), 'actions must be a list')
        for a in items:
            ops = set(a) & {'deliver','cue','mark','display','after','end'}
            check(len(ops)==1, f'expected one action in {a}')
            op = ops.pop()
            allowed = {'cue':{'title','finish'}, 'after':{'label','actions','reserveAudio'}, 'deliver':{'autoplay'}}.get(op,set())
            check(not set(a)-{op}-allowed, f'unexpected field in {a}')
            val = a[op]
            if op == 'deliver':
                check(type(a.get('autoplay',False)) is bool, 'autoplay must be boolean')
                check(val in cfg['messages'], f'unknown message {val}')
            elif op in ('mark','cue'):
                event(val)
                check(type(a.get('finish',False)) is bool, 'finish must be boolean')
                if 'title' in a:
                    text(a,'title')
            elif op == 'display' and val is not None:
                text(val,'title','body')
            elif op == 'after':
                check(type(val) in (float,int) and math.isfinite(val) and val>0, 'invalid timer')
                check(type(a.get('reserveAudio',False)) is bool, 'reserveAudio must be boolean')
                text(a,'label')
                actions(a['actions'])
            elif op == 'end':
                check(val is True, 'end must be true')

    event(cfg['notification'])
    for k in cfg['initialMail']:
        check(k in cfg['messages'], f'unknown initial message {k}')
    for k,m in cfg['messages'].items():
        event(k)
        text(m,'title')
        text(cfg['lines'],k)
        if 'received' in m:
            check(re.fullmatch(r'(?:[01][0-9]|2[0-3])[0-5][0-9]',m['received']), f'invalid receipt time for {k}')
        if 'prefix' in m:
            text(m,'prefix')
        if 'intro' in m:
            event(m['intro'])
    for k,v in events.items():
        check(not set(v)-{'display','audio','mute','tone','onComplete','frameAlert','endingAfter'}, f'unknown event field on {k}')
        check(v.get('display') in (None,'pinned','overlay','audioOnly'), f'invalid display on {k}')
        check(v.get('tone') in (None,'shortDown','longDown','warning','rise'), f'invalid tone on {k}')
        check(type(v.get('mute',False)) is bool, f'invalid mute on {k}')
        check(type(v.get('frameAlert',False)) is bool, f'invalid frameAlert on {k}')
        if 'endingAfter' in v:
            delay = v['endingAfter']
            check(type(delay) in (int,float) and math.isfinite(delay) and delay >= 0, 'invalid ending delay')
        actions(v.get('onComplete',[]))
    for clip in [cfg['ambient'], *events, *(v.get('audio',k) for k,v in events.items())]:
        check(re.fullmatch(r'[A-Za-z0-9_-]+',clip), f'invalid clip {clip}')
    for k in cfg['lines']:
        text(cfg['lines'], k)
    for i,stage in enumerate(stages):
        text(stage,'title','note')
        if 'nextLabel' in stage:
            text(stage,'nextLabel')
        if i < len(stages)-1:
            event(stage['requires'])
        else:
            check('requires' not in stage, 'final stage cannot advance')
        actions(stage.get('onEnter',[]))
    sensors = cfg['sensors']
    text(sensors,'label')
    flashes = sensors['flashWhen']
    for rule in flashes if isinstance(flashes,list) else [flashes]:
        condition(rule)
    check(sensors['rules'][-1]['when']=={}, 'last sensor rule must be unconditional')
    for item in sensors['rules'] + cfg['routes'] + cfg['buttons']:
        condition(item['when'])
        event(item['event'])
    for r in cfg['routes']:
        condition(r.get('gmWhen',{}))
        check(type(r.get('guide',False)) is bool, 'invalid route guidance')
        check(type(r.get('showComplete',False)) is bool, 'invalid route completion flag')
        if r['code']=='pad':
            text(r,'label')
        else:
            check(re.fullmatch('[0-9]{6}',r['code']), 'expected six-digit coordinates')
    reserved = set('enable home comms transport pad play scan energize leave reset restore override'.split())
    for b in cfg['buttons']:
        op = b['op']
        check(re.fullmatch('[a-z][a-z0-9_-]*',op) and op not in reserved, f'invalid or duplicate button {op}')
        reserved.add(op)
        text(b,'label','title')
        check(b['location'] in ('main','comms','footer') and b['style'] in ('flash','bright','red','blue','violet',''), f'invalid button {op}')
        check(type(b['pin']) is bool and type(b['finish']) is bool, f'invalid flags for {op}')
        if b['pin']:
            text(cfg['lines'],b['event'])
    views = cfg['views']
    for k in ('lost','inhibit'):
        condition(views[k]['when'])
    text(views['inhibit'],'text')
    for k in ('lost','ending'):
        text(views[k],'title','body')

    if 'chart' in views:
        chart = views['chart']
        text(chart['labels'], 'system','planet','ship','outpost','relay')
        check(chart['states'][-1]['when'] == {}, 'last chart state must be unconditional')
        for item in chart['states']:
            condition(item['when'])
            text(item,'status')
            check(item['mode'] in ('offline','online','wave','absent','array'), 'unknown chart mode')
            rows = item['readings']
            check(isinstance(rows,list) and len(rows)==3, 'chart needs three readings')
            for row in rows:
                check(isinstance(row,list) and len(row)==2 and all(isinstance(t,str) for t in row),
                      'each chart reading needs a label and value')
