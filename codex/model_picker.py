"""Model and effort selection for one authenticated Alog control call."""
import json
import os
from pathlib import Path
import re
import time

import capture
import inference

EFFORTS = ('medium','minimal','low','high','xhigh','max','ultra','persistent')
DEFAULT = inference.DEFAULT_MODEL


def catalog_path():
    return Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')/'models_cache.json'


def read_catalog():
    """None means the cache cannot be read. A valid list can contain zero eligible models."""
    path = catalog_path()
    try:
        if path.is_symlink() or path.stat().st_size > 16*1024*1024:
            raise ValueError()
        models = json.loads(path.read_bytes())['models']
        if not isinstance(models,list):
            raise ValueError()
    except (OSError, KeyError, ValueError, TypeError):
        return None
    rows = {}
    for entry in models:
        if not isinstance(entry,dict) or entry.get('visibility') != 'list':
            continue
        slug = entry.get('slug')
        if (not isinstance(slug,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}',slug)
                or capture.restricted_client(slug,entry.get('display_name')) or slug in rows):
            continue
        levels = entry.get('supported_reasoning_levels')
        if not isinstance(levels,list):
            continue
        allowed = tuple(x for x in EFFORTS if any(isinstance(l,dict) and l.get('effort')==x for l in levels))
        if allowed:
            rows[slug] = allowed
    if DEFAULT in rows:
        return {DEFAULT:rows.pop(DEFAULT), **rows}
    return rows


def catalog():
    rows = read_catalog()
    # Do not reintroduce a model that the current catalog hides or no longer lists.
    return {} if rows is None else rows


def title(slug):
    # Only use validated identifiers in links, executable arguments and manifests.
    match = re.fullmatch(r'gpt-([0-9.]+)-([A-Za-z]+)',slug)
    if match:
        return 'GPT-' + match[1] + ' ' + match[2].capitalize()
    return slug.replace('gpt-', 'GPT-', 1)


def validate(model, effort):
    if not isinstance(model,str) or effort not in catalog().get(model,()):
        raise ValueError('模型或思考强度已不可用，请重新选择')
    return dict(model=model,effort=effort)


def choose(scope, ask):
    rows = catalog()
    labels = {}
    for slug in rows:
        label = ('默认 · ' if slug == DEFAULT else '') + title(slug)
        labels[label if label not in labels else label+' · '+slug] = slug
    if not labels:
        raise ValueError('没有可用的分类模型')
    chosen = ask(f'Alog · {scope} · 1/2  选择模型', '模型', list(labels))
    if chosen not in labels:
        return None
    model = labels[chosen]
    levels = {('默认 · medium' if e=='medium' else e):e for e in rows[model]}
    notice = ('。提交即授权并开启当前项目追踪，覆盖已有及后续主会话，单独暂停的会话除外。'
              '使用当前 Codex 登录处理脱敏片段，消耗额度。' if scope == '项目默认' else '')
    level = ask(f'Alog · {scope} · 2/2  {chosen} · 选择思考强度{notice}', '思考强度', list(levels))
    if level not in levels:
        return None
    return validate(model,levels[level])


def pending_path(project,sid,action):
    # A first-use disclosure can only be accepted from the same chat and scope.
    return capture.BASE/'commands'/(capture.digest(str(project),sid,action)+'.choice.json')


def pending(path):
    if not path.is_file() or path.is_symlink():
        return None
    saved = json.loads(path.read_bytes())
    path.unlink()
    if not 0 <= time.time()-saved['issued'] <= 600:
        raise ValueError('模型选择已过期')
    return validate(saved['model'],saved['effort'])
