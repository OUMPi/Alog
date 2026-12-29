"""Durable inbox for one saved dsh session."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

BASE=Path.home()/".open-loop-tracker"

def digest(*parts):
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False).encode()).hexdigest()

def folder(project):
    return BASE/"projects"/digest(str(project))[:16]

def save(path,value):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    # Encode once. On failure keep the previous receipt and remove only
    # the temporary file allocated for this write.
    raw=json.dumps(value,ensure_ascii=False).encode("utf-8")
    f=tempfile.NamedTemporaryFile(dir=path.parent,delete=False)
    try:
        with f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name,path)
    except BaseException:
        Path(f.name).unlink(missing_ok=True)
        raise

def valid(sid):
    return isinstance(sid,str) and re.fullmatch(r'[a-zA-Z0-9_-]{1,96}',sid)

def enqueue(root,sid,turn,role,text,stamp,source):
    if not valid(sid) or not isinstance(text,str):
        return
    if role=='delegation':
        if source!='watcher' or text or not valid(turn):
            return
    elif role not in ('user','assistant'):
        return
    turn=str(turn or '')
    ident=digest(sid,turn,role,text if role=='user' else '',stamp if not turn else '')
    # Separate sources keep their own timestamps. Consumer merges by id.
    receipt=dict(session=sid,turn=turn,role=role,text=text,ts=stamp,source=source,id=ident)
    suffix='-'+digest(text)[:16] if role=='assistant' else ''
    save(root/'incoming'/sid/(ident+'-'+source+suffix+'.json'),receipt)

def restricted_client(*names):
    """Reject explicit restricted integration identifiers, never message content."""
    if os.getenv('CLAUDECODE') or os.getenv('CLAUDE_CODE_ENTRYPOINT'):
        return True
    for name in (*names,os.getenv('CODEX_INTERNAL_ORIGINATOR_OVERRIDE')):
        if isinstance(name,str) and re.search(r'anthropic|claude',name,re.I):
            return True
    return False



def collecting(root,cfg):
    return cfg.get('enabled') is True and cfg.get('egress') == cfg.get('approved_egress') == 'redact'
