"""Hook entry point and durable local event inbox. No model calls."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    sys.modules['capture']=sys.modules[__name__]

EVENTS={"UserPromptSubmit":"user","Stop":"assistant","SessionEnd":"end",
        "Interrupt":"interrupt","SessionStart":"start"}
BASE=Path.home()/".open-loop-tracker"

def digest(*parts):
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False).encode()).hexdigest()

def folder(project):
    return BASE/"projects"/digest(str(project))[:16]

def session_folder(project,sid):
    if not valid(sid):
        raise ValueError('缺少有效的会话标识')
    return folder(project)/'threads'/digest(str(project),sid)[:32]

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
    elif role not in EVENTS.values():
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
    """A persisted project pause also covers workers whose shutdown failed."""
    if cfg.get('enabled',True) is not True:
        return False
    if root.parent.name=='threads':
        path=root.parent.parent/'automatic.json'
        if path.exists():
            state=json.loads(path.read_bytes())
            if 'paused_at' in state and cfg.get('since',0)<=state['paused_at']:
                return False
    return True


def hook(e):
    project=e.get("cwd")
    name=e.get("hook_event_name")
    if (not project or name not in EVENTS or e.get('agent_type') or e.get('agent_id')
        or restricted_client(e.get('originator'),e.get('model'),e.get('provider'))
        or os.getenv("OLT_CHILD") or os.getenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE")=="codex_exec"):
        return
    sid=e.get('session_id')
    if not valid(sid):
        return
    # Only an explicit user command may arm the plugin's control tool.
    # The hook never starts inference, edits an installation or writes to chat.
    if name in ('UserPromptSubmit','Stop','Interrupt','SessionEnd'):
        import commands
        commands.observe(BASE,sid,e)
    root=session_folder(project,sid)
    settings=root/"settings.json"
    if not settings.is_file() or settings.is_symlink() or root.is_symlink() or root.parent.is_symlink():
        return
    cfg=json.loads(settings.read_bytes())
    if (cfg.get("session_id")!=sid or cfg["project"]!=project or cfg.get('enabled') is not True
            or cfg['mode']=='watcher' or not collecting(root,cfg)):
        return
    if cfg.get('plugin_owner'):
        import plugin_host
        if not plugin_host.enabled(cfg):
            return
    role=EVENTS[name]
    text=e.get('prompt') if role=='user' else e.get('last_assistant_message') if role=='assistant' else ''
    enqueue(root,e.get('session_id'),e.get('turn_id'),role,text or '',time.time(),'hook')

if __name__=='__main__':
    os.umask(0o077)
    try:
        event=json.load(sys.stdin)
        hook(event)
        if event.get("hook_event_name")=="Stop":
            print("{}")
    except Exception:
        sys.exit(1)
