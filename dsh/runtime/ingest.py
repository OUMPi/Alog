"""Isolated dsh snapshot consumer. No background subscription."""
import json
import re
from uuid import uuid4
import time
from capture import collecting,digest,save,valid

# Only incomplete pairs wait longer than the normal reorder window. Never rewind
# the committed boundary or send an old exchange to the model for diagnosis.
REORDER_SECONDS=3
RECOVERY_SECONDS=12
NOTICE_SECONDS=120

def read(path,default):
    return json.loads(path.read_bytes()) if path.exists() else default

def _claim(directory):
    """A concurrent duplicate must not be removed with a receipt we already read."""
    rows=[]
    for path in list(directory.glob('*.json')):
        if not path.name.startswith('processing-'):
            try:
                path=path.rename(directory/('processing-'+uuid4().hex+'.json'))
            except FileNotFoundError:
                continue
        rows.append((path,json.loads(path.read_bytes())))
    return rows


def _assistant(state,e):
    # A late Stop from a different turn cannot answer the latest prompt, even
    # if its hook process started later. Empty Stops may still be completed.
    anchor=state.get('anchor')
    prev=state['last']
    if e['ts']<state['boundary']:
        state['gap']+=1
        return
    expected=anchor or (prev and prev['turn']) or state.get('empty_turn')
    if expected and expected!=e['turn']:
        # Two different answers with no observed user boundary are ambiguous.
        state.update(last=None,empty_turn=None,ambiguous=True)
        state['gap']+=1
        return
    if state.get('ambiguous'):
        state['gap']+=1
        return
    if not e['text'].strip():
        if not prev:
            state['empty_turn']=e['turn']
        return
    if state.get('followup') and state['followup']==digest(e['text'].strip()):
        # A delayed second channel may redeliver the pre-clarification answer.
        return
    if prev:
        # Keep the configured source preference for competing representations.
        preferred='hook' if state.get('prefer_hook') else 'watcher'
        rank=lambda item:(item['source']==preferred,item['ts'])
        if rank(e)<rank(prev):
            return
        if rank(e)==rank(prev) and e['text']!=prev['text']:
            state.update(last=None,empty_turn=None,ambiguous=True)
            state['gap']+=1
            return
    state.update(last=e,empty_turn=None)


def _notice(state,reason,stamp):
    state['last_issue']=dict(reason=reason,at=stamp)
    state['attention_until']=stamp+NOTICE_SECONDS


def _waiting_for_reply(state,e):
    """A missing final can still arrive from the other collector in order."""
    expected=state.get('anchor') or state.get('empty_turn')
    return bool(expected and e['role']=='user' and e['turn'] and e['turn']!=expected
                and not state['last'] and not state.get('ambiguous')
                and e['ts']>=state['boundary'] and e['id'] not in state['seen']
                and e['text'].strip() and not is_control(e['text']))


def is_control(text):
    # The v4 reader handles real command/run records before pairing.
    return text.strip().lower() in ('@alog','@alogproj','@alog project','/alog')


_PLUGIN_LINK=re.compile(r'\[@?([^\]\n]+)\]\(plugin://[^()\s]+\)')


def _display_duplicate(state,event):
    # Match a rich mention only to the other collector's plain representation.
    # Keep different plugin links, changed conditions and original quotes intact.
    text=event['text'].strip()
    plain=_PLUGIN_LINK.sub(r'@\1',text)
    if '@' not in plain:
        return False
    peer='hook' if event['source']=='watcher' else 'watcher'
    key=(event['session'],event['turn'],'mention',plain)
    rich=text!=plain
    marker=digest(*key,event['source'],rich)
    if marker in state['seen'] or digest(*key,peer,not rich) in state['seen']:
        return True
    state['seen']=(state['seen']+[marker])[-256:]
    return False


def _advance(root,state,e,model,clock,commit_guard=None):
    import ledger
    role,turn=e['role'],e['turn']
    ident=e['id']
    if role=='user':
        # One logical submission can have two representations (e.g. a skill mention).
        # Never pair a second channel's copy as a new question.
        if turn and state.get('prefer_hook'):
            origins=state.setdefault('prompt_sources',{})
            later=(state['last'] and state['last']['turn']==turn and state['last']['ts']<e['ts'])
            if origins.setdefault(turn,e['source'])!=e['source'] and not later:
                return
            while len(origins)>128:
                del origins[next(iter(origins))]
            if _display_duplicate(state,e):
                return
        # Trim transport whitespace for deduplication only, never alter the
        # original quote or the event key used for existing ledger entries.
        normalized=digest(e['session'],turn,role,e['text'].strip(),'')
        if normalized in state['seen']:
            return
    if ident in state['seen']:
        if role=='assistant' and (state.get('empty_turn')==turn or
                                  (state.get('anchor')==turn and state.get('followup')) or
                                  (state['last'] and state['last']['turn']==turn)):
            _assistant(state,e)
        return
    if role=='delegation':
        # A new, host-identified turn supersedes an earlier answer. A late
        # marker cannot reopen an interrupt, a committed reply or a control.
        previous=state['last']
        if (e['source']=='watcher' and valid(turn) and not e['text']
                and e['ts']>state['boundary'] and turn!=state.get('anchor')
                and turn not in state.get('control_turns',[])
                and (not previous or e['ts']>previous['ts'] and previous['turn']!=turn)):
            state.pop('followup',None)
            state.pop('waiting_for',None)
            state.update(boundary=e['ts'],anchor=turn,last=None,empty_turn=None,ambiguous=False)
    elif role in ('assistant','user') and not turn:
        state['unknown']+=1
        _notice(state,'format',e['ts'])
        state.update(last=None,anchor=None,empty_turn=None,ambiguous=True,
                     boundary=max(state['boundary'],e['ts']))
    elif role=='user' and is_control(e['text']):
        state['users']+=1
        state['skipped']+=1
        state['control_turns']=(state.get('control_turns',[])+[turn])[-32:]
        if normalized!=ident:
            state['seen'].append(normalized)
    elif role=='assistant':
        if turn not in state.get('control_turns',[]):
            _assistant(state,e)
    elif role=='user':
        state['users']+=1
        prev=state['last']
        if e['ts']<state['boundary']:
            state['gap']+=1
            state['skipped']+=1
        elif turn==state.get('anchor') or (prev and prev['turn']==turn):
            # Steering and question replies share the active turn. Invalidate
            # its earlier answer, but admit a subsequent final with the same ID.
            if prev:
                state['followup']=digest(prev['text'].strip())
            state['supplements']=state.get('supplements',0)+1
            state['skipped']+=1
            state.update(boundary=e['ts'],anchor=turn,last=None,empty_turn=None,ambiguous=False)
        else:
            if prev and prev['turn']!=turn and prev['ts']<e['ts'] and e['text'].strip():
                ledger.process(root,e['session'],ident,prev['text'],e['text'],model,commit_guard=commit_guard)
                state['processed']+=1
                state['last_success']=clock()
                if state.get('waiting_for')==digest(turn):
                    state['recovered']=state.get('recovered',0)+1
                state.pop('attention_until',None)
            else:
                state['skipped']+=1
                if state.get('empty_turn') or prev or (state.get('anchor') and state['anchor']!=turn):
                    state['gap']+=1
                    _notice(state,'unpaired' if e['text'].strip() else 'format',e['ts'])
            state.pop('waiting_for',None)
            state.pop('followup',None)
            state.update(boundary=e['ts'],anchor=turn,last=None,empty_turn=None,ambiguous=False)
        if normalized!=ident:
            state['seen'].append(normalized)
    elif role in ('interrupt','end') and e['ts']>=state['boundary']:
        if role=='end':
            ledger.close(root,e['session'],ident)
        for key in ('followup','waiting_for','attention_until'):
            state.pop(key,None)
        state.update(boundary=e['ts'],anchor=None,last=None,empty_turn=None,ambiguous=True)
    state['seen']=(state['seen']+[ident])[-256:]


def _coverage(state,e):
    # Compare only complete turns across collectors. Retain hashes, no text.
    # A late counterpart repairs its own slot; unrelated sessions cannot mask it.
    if e['role'] not in ('user','assistant') or not e['turn']:
        return
    turns=state.setdefault('coverage',{})
    key=digest(e['turn'])
    mask=1 if e['source']=='hook' else 2
    if e['role']=='assistant':
        mask<<=2
    turns[key]=turns.get(key,0)|mask
    if len(turns)>128:
        del turns[next(iter(turns))]
    current=digest(state.get('anchor'))
    state['source_gap']=sum(((bits&3) in (1,2))+((bits>>2) in (1,2))
                            for turn,bits in turns.items() if turn!=current)


def consume(root,sid,model,clock=time.time,*,commit_guard=None):
    if not valid(sid):
        raise ValueError('wrong session')
    settings=root/'settings.json'
    cfg=read(settings,{})
    if cfg.get('session_id',sid)!=sid:
        raise ValueError('跨会话收件')
    since=cfg.get('since',0)
    directory=root/'incoming'/sid
    cursor=root/'pairs'/(sid+'.json')
    state=read(cursor,dict(seen=[],last=None,processed=0,users=0,hook=0,watcher=0,skipped=0))
    state.setdefault('gap',0)
    state.setdefault('unknown',0)
    state.setdefault('last_success',None)
    state.setdefault('source_gap',0)
    state.setdefault('boundary',since)
    if state.get('since',since)!=since or state['last'] and state['last']['ts']<since:
        for key in ('followup','waiting_for','attention_until'):
            state.pop(key,None)
        state.update(last=None,anchor=None,ambiguous=False,empty_turn=None,boundary=since,coverage={},source_gap=0)
        save(cursor,dict(state,since=since))
    state.update(session=sid,since=since,prefer_hook=bool(cfg.get('plugin_owner')))
    if not collecting(root,cfg):
        return state
    rows=_claim(directory)
    # Use log timestamps when available, regardless of hook delivery order.
    native={}
    # Multiple answers in the same turn share an event ID, not a timestamp.
    # Keep exact versions apart. Use a cross-source timestamp for differing
    # wording only when the log contains a single candidate for that role.
    def version(e):
        return (e['turn'],e['role'],e['text'].strip())
    alternatives={}
    hook_versions={}
    boundaries={}
    for _,r in rows:
        if r['role'] in ('user','assistant'):
            boundaries.setdefault((r['turn'],r['role']),set()).add(r['ts'])
        if r['source']=='watcher':
            native[version(r)]=r['ts']
            alternatives.setdefault((r['turn'],r['role']),set()).add(r['ts'])
        else:
            hook_versions.setdefault((r['turn'],r['role']),set()).add(version(r))
    preferred='hook' if state['prefer_hook'] else 'watcher'
    def timestamp(e):
        if e['source']!='hook' or not e['turn']:
            return e['ts']
        if version(e) in native:
            stamp=native[version(e)]
            if e['role']=='user' and any(e['ts']<t<=stamp for t in boundaries.get((e['turn'],'assistant'),())):
                return e['ts']
            return stamp
        possible=alternatives.get((e['turn'],e['role']),set())
        if len(possible)==1 and len(hook_versions[(e['turn'],e['role'])])==1 and (
                e['role']=='assistant' or e['role']=='user' and state['prefer_hook']):
            other=next(iter(possible))
            # A steering prompt separates answers, and a final answer separates
            # prompts. Either boundary rules out borrowing the other timestamp.
            opposite='user' if e['role']=='assistant' else 'assistant'
            lo,hi=sorted((other,e['ts']))
            if not any(lo<t<=hi for t in boundaries.get((e['turn'],opposite),())):
                return other
        return e['ts']
    def order(pair):
        event=pair[1]
        stamp=timestamp(event)
        return (stamp,event['role']!='delegation',event['source']!=preferred,event['ts'])
    rows.sort(key=order)
    for path,e in rows:
        if sid!=e['session']:
            raise ValueError('wrong session')
        stamp=timestamp(e)
        if min(e['ts'],stamp)<since:
            held=root/'held'/sid
            held.mkdir(mode=0o700,parents=True,exist_ok=True)
            path.rename(held/path.name)
            continue
        age=clock()-stamp
        if age<REORDER_SECONDS:
            break
        # A slow previous call may have straddled an off/on cycle.
        current=read(settings,{})
        if (not collecting(root,current) or current.get('since',0)!=since
                or current.get('session_id',sid)!=sid or current.get('project')!=cfg.get('project')):
            break
        event=dict(e,ts=stamp)
        if cfg.get('mode')=='auto' and age<RECOVERY_SECONDS and _waiting_for_reply(state,event):
            if state.get('waiting_for')!=digest(e['turn']):
                state['waiting_for']=digest(e['turn'])
                save(cursor,state)
            break
        role=e['role']
        state[e['source']]+=1
        breakdown=state.setdefault('by_role',{}).setdefault(e['source'],{})
        breakdown[role]=breakdown.get(role,0)+1
        # Hook and log timestamps may differ. Use log order, preserve Hook wording.
        _advance(root,state,event,model,clock,commit_guard)
        if cfg.get('mode')=='auto':
            _coverage(state,e)
        save(cursor,state)
        path.unlink(missing_ok=True)
    return state
