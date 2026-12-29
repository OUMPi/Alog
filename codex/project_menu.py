"""Read-only session and project choices and the exact Codex composer representation."""
import json
import re
from pathlib import Path
import sys
from urllib.parse import quote, unquote

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import model_picker
from capture import digest

# Stable identities preserve drafts from 1.1.20/21. They never make a model
# available: the host catalog alone determines which rows are registered.
_LEGACY = {'gpt-6.1-terra': 'terra', 'gpt-6.3-astra': 'astra'}
ROOTS = ('alog', 'alogproj')
COMMANDS = ('show', 'sum', 'off')
TOOL = 'search_mentions'


def code(slug):
    if slug in _LEGACY:
        return _LEGACY[slug]
    readable = re.sub('[^a-z0-9]+', '-', slug.lower()).strip('-')[:16].rstrip('-')
    return 'm-' + readable + '-' + digest(slug)[:12]


def entries(models=None):
    """Only model entries change with the catalog. ROOTS are permanent."""
    if models is None:
        models = model_picker.catalog()
    return {root + '-' + code(slug): (slug,model_picker.title(slug))
            for root in ROOTS for slug in models}


def is_entry(entry):
    return bool(re.fullmatch(r'alog(?:proj)?-(?:terra|astra|m-[a-z0-9-]{1,16}-[a-f0-9]{12})',entry))


def is_project(entry):
    return entry == 'alogproj' or entry.startswith('alogproj-')


def scope(entry):
    return 'project' if is_project(entry) else 'session'


def prefix(entry):
    return '@alogproj' if is_project(entry) else '@alog'


def display_name(entry):
    return 'AlogProj' if is_project(entry) else 'Alog'


def notice(entry):
    if entry in ROOTS:
        target = '项目' if is_project(entry) else '会话'
        return f'Tab 选{target}命令 show、sum、off。选择模型行可设置思考强度。'
    target = '本项目已有及后续主会话' if is_project(entry) else '当前会话'
    return f'单独发送强度即授权追踪{target}，脱敏处理消耗 Codex 额度。'


def action(entry, key):
    verb = key if key in COMMANDS else 'on'
    return ('project ' if is_project(entry) else '') + verb


def option(entry, key, *, model=None):
    """Render a canonical row, including the old per-model command format for saved drafts."""
    project = is_project(entry)
    target = '项目' if project else '会话'
    base = f'mcp://{entry}/{scope(entry)}'
    if key in COMMANDS:
        label = f'命令　　　{prefix(entry)} {key}'
        detail = {
            'show': f'查看{target}摘要和累计用量',
            'sum': '整合项目摘要，可能消耗 Codex 额度' if project else '从本会话记录刷新摘要，不消耗额度',
            'off': '暂停整个项目的追踪，保留历史' if project else '仅暂停当前会话，保留历史',
        }[key]
        uri = f'{base}/command/{key}'
    else:
        if not is_entry(entry):
            raise ValueError
        if model is None:
            model = entries()[entry][0]
        title = model_picker.title(model)
        if key not in model_picker.EFFORTS:
            raise ValueError
        label = f'思考强度　{key} · {title} · {target}' + ('（默认）' if key == 'medium' else '')
        detail = '发送即授权开启' + ('项目' if project else '当前会话') + '追踪，消耗 Codex 额度'
        uri = f'{base}/{model}/{key}'
    return dict(type='resource_link', name=label, description=detail, uri=uri)


def _link(entry, row):
    return f"[{row['name']}](mcp-resource://{entry}/{quote(row['uri'], safe='')})"


def command(entry, key):
    return _link(entry, option(entry, key))


def _decode(text):
    """Recognize a complete canonical row using its original identity only."""
    server = text.partition('](mcp-resource://')[2].partition('/')[0]
    if server not in ROOTS and not is_entry(server):
        return None
    uri = unquote(text.partition('](mcp-resource://')[2].partition('/')[2][:-1])
    prefix = f'mcp://{server}/{scope(server)}/'
    if not uri.startswith(prefix):
        return None
    model, _, key = uri[len(prefix):].partition('/')
    if model == 'command' and key in COMMANDS:
        return (server, None, key) if text == command(server,key) else None
    if (server in ROOTS or key not in model_picker.EFFORTS
            or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}',model)
            or server.partition('-')[2] != code(model)):
        return None
    row = option(server,key,model=model)
    if text == _link(server,row):
        return server, model, key
    if model in _LEGACY and is_project(server):
        row['name'] = f'项目 · {key} · {model_picker.title(model)}' + ('（默认）' if key == 'medium' else '')
        if text == _link(server,row):
            return server, model, key


def historical_control(text):
    """This predicate may suppress pairing. It must never authorize a call."""
    return len(text) <= 512 and _decode(text) is not None


def choice(text):
    decoded = _decode(text)
    if not decoded:
        return None
    server, model, key = decoded
    if model is not None:
        if key not in model_picker.catalog().get(model, ()):
            return None
    elif server not in ROOTS and server.partition('-')[2] not in _LEGACY.values() and server not in entries():
        return None
    return action(server,key), model, key


def search(entry, query):
    if not isinstance(query, str) or len(query) > 160:
        raise ValueError
    words = query.lower().split()
    if words and words[0].removeprefix('@') in (entry, prefix(entry)[1:]):
        words.pop(0)
    if entry in ROOTS:
        if words:
            words[0] = words[0].removeprefix('/')
        rows = []
        for key in COMMANDS:
            row = option(entry, key)
            if all(w in f"命令 command {key} {row['description'].lower()}" for w in words):
                rows.append(row)
        return rows
    models = model_picker.catalog()
    pair = entries(models).get(entry)
    if not pair:
        return []
    model, title = pair
    return [option(entry, level, model=model) for level in models[model]
            if all(w in f'思考强度 effort {title.lower()} {model} {level}' for w in words)]


def request(entry, method, params):
    if entry not in ROOTS and not is_entry(entry):
        raise ValueError
    hint = ('项目命令' if is_project(entry) else '会话命令') if entry in ROOTS else '思考强度'
    if method == 'initialize':
        ext = {'openai/mentions': dict(searchTool=TOOL, searchHint=hint)}
        title = display_name(entry)
        if entry not in ROOTS:
            title += ' · ' + entries().get(entry, (None, '模型不可用'))[1]
        return dict(protocolVersion='2025-11-25',
                    capabilities=dict(tools={}, resources={}, extensions=ext, experimental=ext),
                    serverInfo=dict(name=entry, version=Path(__file__).with_name('VERSION').read_text().strip(),
                                    title=title))
    if method == 'tools/list':
        link = dict(type='object', properties={'type': {'const':'resource_link'},
                    'name':{'type':'string'},'description':{'type':'string'}, 'uri':{'type':'string','format':'uri'}},
                    required=['type','name','uri'])
        return dict(tools=[dict(name=TOOL, description=f'只读搜索{hint}。' + notice(entry),
            _meta={'ui':{'visibility':['app']}},
            inputSchema=dict(type='object', properties={'query':{'type':'string'}}, required=['query']),
            outputSchema=dict(type='object', properties={'items':dict(type='array', items=link)},
                              required=['items'], additionalProperties=False),
            annotations=dict(readOnlyHint=True, destructiveHint=False, openWorldHint=False))])
    if method == 'tools/call' and params.get('name') == TOOL:
        rows = search(entry, params['arguments']['query'])
        return dict(content=[], structuredContent=dict(items=rows))
    if method == 'resources/read':
        for row in search(entry, ''):
            if row['uri'] == params['uri']:
                key = row['uri'].rsplit('/', 1)[1]
                return dict(contents=[dict(uri=row['uri'], mimeType='text/plain',
                    text=row['name'] + '。' + row['description'] + '。'
                    f'仅当用户单独发送这一条选项时，调用 Alog control 一次，action 为 {action(entry,key)}。'
                    '有附文、引用、疑问、否定或其他选项时不执行。')])
        raise ValueError
    if method == 'ping':
        return {}
    if method == 'resources/list':
        return dict(resources=[])
    if method == 'resources/templates/list':
        return dict(resourceTemplates=[])
    raise NotImplementedError


def serve(entry, stream):
    for raw in stream:
        out = dict(jsonrpc='2.0', id=None)
        try:
            msg = json.loads(raw)
            if not isinstance(msg, dict) or 'id' not in msg:
                continue
            out['id'] = msg['id']
            out['result'] = request(entry, msg['method'], msg.get('params') or {})
        except NotImplementedError:
            out['error'] = dict(code=-32601, message='Unsupported request')
        except (KeyError, TypeError, ValueError, AttributeError):
            out['error'] = dict(code=-32602, message='Invalid request')
        print(json.dumps(out, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    import os
    import signal
    import boundaries
    import capture

    entry = sys.argv[1]
    if entry != 'alogproj' and not is_entry(entry):
        raise SystemExit(1)
    os.umask(0o077)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with boundaries.listen(capture.BASE):
        serve(entry, boundaries.lines(sys.stdin.buffer))
