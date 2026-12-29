"""One-use control intent, bound to a trusted user submission, never a transcript."""
from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import re
import time

from capture import digest, save, valid
import boundaries

ACTIONS = ('on', 'off', 'show', 'sum', 'project on', 'project off', 'project show', 'project sum')
MAX_AGE = boundaries.MAX_AGE
HISTORY_LIMIT = 128
MENTION = re.compile(
    r'(?:(?P<project>@alogproj|\[@?alogproj\]\(plugin://alogproj@alog-local\))'
    r'|[$@]alog|\[@?alog\]\(plugin://alog@alog-local\))'
    r'(?:[ \t]+(?P<suffix>.*))?', re.I)
PROJECT_COMMANDS = {
    '': ('project on', False), 'on': ('project on', False),
    '授权并开启': ('project on', True), 'off': ('project off', False),
    'show': ('project show', False), 'sum': ('project sum', False),
}


def parse(text):
    if not isinstance(text, str) or len(text) > 512:
        return None
    if text.lstrip().startswith('[') and '](mcp-resource://' in text:
        from project_menu import choice, COMMANDS
        item = choice(text.strip())
        if not item:
            return None
        action, model, key = item
        if key in COMMANDS:
            return action, False
        return action, False, dict(model=model, effort=key)
    if len(text) > 200:
        return None
    match = MENTION.fullmatch(text.strip())
    if not match:
        return None
    tail = ' '.join((match['suffix'] or '').lower().split())
    if match['project']:
        return PROJECT_COMMANDS.get(tail)
    # Read existing messages and legacy plugin mentions without generating them.
    verb, _, suffix = tail.partition(' ')
    if verb == 'project':
        return PROJECT_COMMANDS.get(suffix)
    if tail == '授权并开启':
        return 'on', True
    if tail in ('', 'on', 'show', 'sum', 'off'):
        return tail or 'on', False


def _ticket(base, sid):
    return base / 'commands' / (digest(sid) + '.json')


@contextmanager
def _exclusive(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (path.parent / 'control.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _retired(ticket):
    # Keep no project, action, consent or user text after consumption/cancellation.
    history = ticket.get('retired', [])
    if ticket.get('turn'):
        history = [*history, digest(ticket['turn'])]
    return {'retired': history[-HISTORY_LIMIT:]}


def observe(base, sid, event):
    name = event['hook_event_name']
    intent = parse(event.get('prompt')) if name == 'UserPromptSubmit' else None
    if not valid(sid):
        return
    path = _ticket(base, sid)
    turn = event.get('turn_id')
    cwd = event.get('cwd')
    if not (intent and valid(turn) and isinstance(cwd, str) and Path(cwd).is_absolute()):
        boundaries.observe(base, sid, turn, name)
        if not path.is_file():
            return
        with _exclusive(path):
            current = json.loads(path.read_bytes()) if path.is_file() else {}
            if current.get('turn') and (name in ('SessionEnd','UserPromptSubmit')
                                        or not valid(turn) or current['turn'] == turn):
                save(path, _retired(current))
        return
    incoming = dict(turn=turn, project=str(Path(cwd).resolve()), action=intent[0], consent=intent[1])
    if '](mcp-resource://' in event['prompt']:
        incoming['menu'] = digest(event['prompt'].strip())
    if len(intent) == 3:
        incoming['preset'] = intent[2]
    with _exclusive(path):
        current = json.loads(path.read_bytes()) if path.is_file() else {}
        if current.get('turn') == turn:
            # Repeated deliveries cannot extend a lease. A change of consent,
            # scope or action invalidates the entire turn, including retries.
            if any(current.get(k) != incoming.get(k) for k in set(incoming) | {'preset','menu'}):
                save(path, _retired(current))
                boundaries.observe(base, sid, turn, 'conflict')
            return
        history = _retired(current)
        if digest(turn) not in history['retired']:
            # Hook delivery has no reliable ordering clock. Never evict a
            # pending pause for an overlapping start. A fresh turn may retry
            # once the pause has been handled, cancelled or expired.
            if (current.get('action') in ('off','project off')
                    and incoming['action'] in ('on','project on')
                    and 0 <= time.time()-current['issued'] <= MAX_AGE):
                retired = [*current.get('retired',()), digest(turn)]
                save(path,dict(current,retired=retired[-HISTORY_LIMIT:]))
                return
            boundaries.observe(base, sid, turn, 'command')
            save(path, dict(history, **incoming, issued=time.time()))


def claim(base, sid, action, turn=None, started=None, *, inspect_only=False):
    if not valid(sid) or not valid(turn) or action not in ACTIONS:
        return None
    path = _ticket(base, sid)
    if not path.is_file():
        return None
    with _exclusive(path):
        if not path.is_file():
            return None
        ticket = json.loads(path.read_bytes())
        if ticket.get('action') != action or ticket.get('turn') != turn:
            return None
        if not inspect_only:
            save(path, _retired(ticket))
        if not 0 <= time.time() - ticket['issued'] <= MAX_AGE:
            return None
        if boundaries.cancelled(base, sid, turn, started,
                                allow_witness='menu' in ticket or action == 'project on'):
            return None
        if not inspect_only:
            boundaries.observe(base, sid, turn, 'consumed')
        return ticket
