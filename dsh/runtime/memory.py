"""Bounded project context and replayable, source-bound summary revisions."""
import hashlib
import re
import unicodedata

LIMIT = 8


def normal(text):
    return ''.join(unicodedata.normalize('NFKC', text).casefold().split())


def anchor(*values):
    return hashlib.sha256(repr(values).encode()).hexdigest()[:24]


def prompt_version(prompt):
    return hashlib.sha256(prompt.encode()).hexdigest()[:16]


def identity(item):
    return anchor(item['session'], item['id'], item['status'], item['archived_at'])


def _terms(text):
    terms = set(re.findall(r'[a-z0-9][a-z0-9_.-]+', text.casefold()))
    for run in re.findall(r'[\u3400-\u9fff]+', text):
        terms.update(run[i:i+2] for i in range(len(run)-1))
    return terms


def recall(data, assistant, user, *, names=None):
    """Return short read-only references and a private map of their dependencies."""
    candidates = []
    question, answer = _terms(user), _terms(assistant)
    request, response = normal(user), normal(assistant)
    for track in ('pros', 'cons'):
        for block in data[track]:
            for part in block['parts']:
                title, facet = block['title'], part['facet']
                terms = _terms(title+' '+facet+' '+part['text'])
                score = 4*len(terms & question) + len(terms & answer)
                # Direct references outrank any number of generic bigram hits.
                subjects = [(names or {})[key] for key in part['keys'] if key in (names or {})]
                direct = any(term and term in request for term in (normal(title), normal(facet)))
                named = any(normal(name) in request or pid.casefold() in question
                            for name,pid in subjects)
                prompted = any(normal(name) in response for name,_ in subjects)
                candidates.append(((named,direct,prompted,score),part['stamp'],track,title,part))
    recent = sorted(candidates, key=lambda x:x[1], reverse=True)
    ranked = sorted(recent, key=lambda x:x[0], reverse=True)
    records, lookup = [], {}
    if data['overview']:
        records.append(dict(id='R0',status='overview',topic='项目概述',text=data['overview'][:240]))
        lookup['R0'] = ('overview', data.get('_overview_keys',[]))
    # Reserve room for recent decisions after exact mentions in the user's turn.
    chosen = [candidate for candidate in ranked if candidate[0][0]][:LIMIT]
    chosen.extend(candidate for candidate in recent[:2] if candidate not in chosen)
    chosen = chosen[:LIMIT]
    for candidate in ranked:
        if len(chosen)>=LIMIT:
            break
        if any(candidate[0]) and candidate not in chosen:
            chosen.append(candidate)
    for n,(_,_,side,title,part) in enumerate(chosen,1):
        rid = 'R'+str(n)
        records.append(dict(id=rid,status='accepted' if side=='pros' else 'declined',
                            topic=title[:64],facet=part['facet'][:32],text=part['text'][:240]))
        lookup[rid] = (side,part['keys'])
    return records,lookup


def bind(edits, lookup, verified, current, *, replaced=None):
    """Resolve response-local aliases. Never grant the model direct access to ledger IDs."""
    valid = {side:{key for block in current[side] for part in block["parts"] for key in part["keys"]}
             for side in ("pros","cons")}
    aliases = lookup.copy()
    replaced = replaced or {}
    for index,item in verified.items():
        side = 'pros' if item['status']=='accepted' else 'cons'
        if identity(item) in valid[side]:
            aliases['N'+str(index)] = (side,[identity(item)])
    bound = []
    claimed = set()
    for edit in edits or []:
        side = {'accepted':'pros','declined':'cons','overview':'overview'}.get(edit['side'])
        refs = edit['sources']
        if not side or not refs or any(r not in aliases for r in refs):
            continue
        allowed = ('pros','overview') if side=='overview' else (side,)
        if any(aliases[r][0] not in allowed for r in refs):
            continue
        if not any(r.startswith('N') for r in refs):
            continue
        cited = set(k for r in refs for k in aliases[r][1])
        allowed_loss = {replaced[r] for r in refs if r in replaced}
        keys = list(dict.fromkeys(k for r in refs for k in aliases[r][1]
                                  if k in valid["pros" if aliases[r][0]=="overview" else aliases[r][0]]))
        # A replacement N can retire its own old fact. An unrelated N cannot
        # rescue a rewrite whose recalled source disappeared this turn.
        if cited.difference(keys, allowed_loss):
            continue
        if not keys or (side!='overview' and claimed.intersection(keys)):
            continue
        if side!='overview':
            claimed.update(keys)
        bound.append(dict(side=side,keys=keys,title=edit['title'],facet=edit['facet'],
                          text=edit['text'],base='R0' in refs))
    return bound


def revise(data, rows):
    """Apply valid rewrites to the current facts, never to old generated prose."""
    facts = {}
    for side in ('pros','cons'):
        for block in data[side]:
            for part in block['parts']:
                facts[part['keys'][0]] = (side,block['title'],part)
    # Replay only revisions for which every supporting fact is still current.
    owners = {}
    intro = None
    for row in rows:
        for edit in row.get('revisions',[]):
            keys = edit['keys']
            side = edit['side']
            expected = 'pros' if side=='overview' else side
            if any(k not in facts or facts[k][0]!=expected for k in keys):
                continue
            if side=='overview':
                intro = edit
                continue
            for k in keys:
                old = owners.get(k)
                if old:
                    for old_key in old['keys']:
                        owners.pop(old_key,None)
            owners.update((k,edit) for k in keys)

    def sources(keys):
        refs = []
        for k in keys:
            for ref in facts[k][2]['refs']:
                if ref not in refs:
                    refs.append(ref)
        return refs

    if intro:
        data['overview'] = intro['text']
        data['_overview_keys'] = intro['keys']
        refs = data.get('overviewRefs',[]) if intro['base'] else []
        data['overviewRefs'] = refs + [r for r in sources(intro['keys']) if r not in refs]
    groups = {'pros':{}, 'cons':{}}
    done = set()
    for k,(side,title,part) in facts.items():
        if k in done:
            continue
        edit = owners.get(k)
        if edit:
            keys = edit['keys']
            done.update(keys)
            title = edit['title']
            part = dict(text=edit['text'],facet=edit['facet'],keys=keys,refs=sources(keys),
                        stamp=max(facts[key][2]['stamp'] for key in keys))
        groups[side].setdefault(normal(title),dict(title=title,parts=[]))['parts'].append(part)
    for side,blocks in groups.items():
        data[side] = list(blocks.values())
        for block in data[side]:
            block['text'] = ''.join(p['text'] for p in block['parts'])
    return data
