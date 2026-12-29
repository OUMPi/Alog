"""Local issue ledger. The append-only journal is the source of truth."""

import difflib
import memory as synthesis
import fcntl
import json
import os
import re
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from evidence import (_normal, _quote, _decision_evidence, _shared_evidence,
                      _parallel_choice, adjacent_reason, Subjects, withdrawal, previous_withdrawal,
                      focused_change, needs_focus, names_reversal, replacement_reference,
                      local_withdrawal, relative_confirmation, adjacent_choice_evidence, named_return_evidence)

LIMIT = 20
TTL = 12
_ACTIVE = {"open", "inferred"}
_REPORTS = {"decisions": "accepted", "mistakes": "rejected", "parked": "parked"}


def _session_id(sid):
    if not isinstance(sid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", sid):
        raise ValueError("会话编号无效")
    return sid


def _event_id(event_id):
    if not isinstance(event_id, str) or not event_id.strip():
        raise ValueError("事件编号无效")
    return event_id


def _init(root):
    root = Path(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    (root / "state").mkdir(mode=0o700, exist_ok=True)
    return root


@contextmanager
def _lock(path):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def _scope(root):
    settings = root / "settings.json"
    return json.loads(settings.read_bytes()).get("session_id") if settings.exists() else None


# A single commit may reuse its immutable rows only while projecting them.
_projection_input = ContextVar("projection_input", default=None)


def _read_journal(root):
    with _lock(root / ".ledger.lock"):
        try:
            return (root / "ledger.jsonl").read_bytes()
        except FileNotFoundError:
            return b""


def _journal(root, raw=None):
    if raw is None:
        raw = _read_journal(root)
    prior = _projection_input.get()
    if prior and root == prior[0] and raw == prior[1]:
        rows = prior[2]
    else:
        # A crash can leave the final transaction without its newline.
        # Stream complete UTF-8 records. Avoid a second journal-sized
        # Unicode string and a list of copies of every line.
        from io import BytesIO
        rows = [json.loads(line.decode('utf-8')) for line in BytesIO(raw) if line.endswith(b'\n')]
    sid = _scope(root)
    if sid and any(r['session']!=sid or any(c['session']!=sid for c in r['changes']) for r in rows):
        raise ValueError('账本含其他会话记录')
    return rows


def _append(root, row):
    raw = _encoded(dict(schema_version=2, **row)) + b"\n"
    path = root / "ledger.jsonl"
    with _lock(root / ".ledger.lock"):
        descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(descriptor, "r+b") as handle:
            end = handle.seek(0, os.SEEK_END)
            if end:
                handle.seek(end - 1)
                if handle.read(1) != b"\n":
                    handle.seek(0)
                    end = handle.read().rfind(b"\n") + 1
                    handle.truncate(end)
            handle.seek(end)
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
    return raw


def _state(rows, sid):
    items = {}
    turn = 0
    for row in rows:
        if row["session"] == sid:
            turn = row["turn"]
            items.update((item["id"], item) for item in row["changes"])
    return items, turn


def _atomic(path, raw):
    try:
        if path.read_bytes() == raw:
            return
    except FileNotFoundError:
        pass
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def _flat(items):
    return sorted(items.values(), key=lambda item: int(item["id"][1:]))


_SPECIAL = re.compile(r"([\\`*_{}\[\]<>|!])")


def safe(value):
    line = " ".join(value.split())
    return _SPECIAL.sub(r"\\\1", line) if _SPECIAL.search(line) else line


def _report_item(item):
    lines = [f'### {safe(item["topic"])} · {item["session"]} / {item["id"]}']
    if item.get("archived_at"):
        lines.append(f'- **归档日期** {safe(item["archived_at"][:10])}')
    basis = {"explicit": "用户明示", "inferred": "上下文推定", "manual": "人工确认", "none": "无"}
    lines.append(f'- **依据类型** {basis[item["basis"]]}')
    for key, label in (("pros", "收益"), ("cons", "代价与风险"), ("reason", "判定原因")):
        if item[key]:
            lines.append(f'- **{label}** ' + "；".join(safe(value) for value in item[key]))
    for key, label in (("evidence", "用户原话"), ("assistant_excerpt", "助手摘录"),
                       ("user_excerpt", "用户摘录"), ("park_reason", "搁置原因"),
                       ("supersedes_topic", "替代"), ("superseded_by", "替代此项的编号")):
        if item.get(key) and (key != "user_excerpt" or item[key] != item.get("evidence")):
            lines.append(f'- **{label}** {safe(item[key])}')
    for feedback in item["feedback"]:
        if feedback["action"] == "revisit" and feedback["note"]:
            lines.append(f'- **回访结果** {safe(feedback["note"])}')
    return "\n".join(lines)


def rebuild(root):
    root = _init(root)
    with _lock(root / ".projection.lock"):
        states = {}
        rows = _journal(root)
        for row in rows:
            items = states.setdefault(row["session"], {})
            items.update((item["id"], item) for item in row["changes"])
        flat = []
        for sid, items in sorted(states.items()):
            ordered = _flat(items)
            _atomic(root / "state" / f"{sid}.json", _encoded(ordered) + b"\n")
            flat.extend(ordered)
        for name, status in _REPORTS.items():
            title = {"decisions": "已采纳", "mistakes": "已否决", "parked": "已搁置"}[name]
            sections = [f"# {title}"] + [_report_item(item) for item in flat if item["status"] == status]
            _atomic(root / f"{name}.md", ("\n\n".join(sections) + "\n").encode())
        data = tracks(root, flat, rows)
        _atomic(root / 'tracks.json', _encoded(data))
        for key in ('pros', 'cons'):
            _atomic(root / (key + '.md'), track_markdown(data, key).encode())
        pending=discussion(flat)
        if pending and (root/'settings.json').exists():
            import inference
            try:
                cfg=json.loads((root/'settings.json').read_bytes())
                pending=inference.exclude(pending,cfg.get('exclude',[]))
            except (ValueError,OSError,AttributeError):
                pending=[]
        save_document(root, data, discussion=pending)
        briefs = reading(root, rows, flat)
        _atomic(root / "summary.json", _encoded(briefs))
        _atomic(root / "summary.md", markdown(briefs).encode())
    return flat


def snapshot(root):
    root = Path(root)
    if not (root / "ledger.jsonl").exists():
        return []
    states = {}
    for row in _journal(root):
        items = states.setdefault(row["session"], {})
        items.update((item["id"], item) for item in row["changes"])
    return [item for _, items in sorted(states.items()) for item in _flat(items)]


def _excerpt(text, topic):
    normalized = _normal(topic)
    for segment in re.findall(r"[^。！？!?\n]+[。！？!?\n]?", text):
        if normalized in _normal(segment):
            match = _quote(segment, topic)
            start = max(0, segment.find(match) - 45) if match else 0
            return segment[start:start + 160].strip()
    return None


def _merge(existing, supplied):
    if not isinstance(supplied, list) or any(not isinstance(value, str) for value in supplied):
        raise ValueError("议题条目无效")
    values = {_normal(value): value for value in existing}
    for value in supplied:
        if normalized := _normal(value):
            values.setdefault(normalized, value.strip())
    return list(values.values())[-3:]


def _change_status(item, status, basis, stamp, evidence=None, pending_action=None):
    item.update(status=status, basis=basis, evidence=evidence, pending_action=pending_action,
                park_reason=None, archived_at=stamp if status in {"accepted", "rejected"} else None)


def _park(item, reason, stamp):
    item.update(status="parked", park_reason=reason, archived_at=stamp, updated=stamp)


def _ops(result):
    if not isinstance(result, dict) or not isinstance(result.get("ops"), list):
        raise ValueError("模型操作列表无效")
    for op in result["ops"]:
        if not isinstance(op, dict) or op.get("op") not in {"open", "update", "accept", "reject"}:
            raise ValueError("议题操作无效")
        if not isinstance(op.get("topic"), str) or not _normal(op["topic"]):
            raise ValueError("议题名称无效")
        if op.get("basis", "none") not in {"explicit", "inferred", "none"}:
            raise ValueError("议题依据无效")
        for key in ("evidence", "supersedes", "target_id"):
            if op.get(key) is not None and not isinstance(op[key], str):
                raise ValueError("议题引用无效")
    return result["ops"]


def _prior(items, reference):
    # A paraphrased subject can still name the exact old choice in a verified quote.
    if not reference:
        return None
    if reference in items:
        return items[reference]
    exact = [i for i in items.values() if _normal(i['topic']) == _normal(reference)]
    if len(exact)==1:
        return exact[0]
    current = [i for i in exact if i['status']=='accepted' and not i['superseded_by']
               and i.get('useful') is not False]
    if len(current)==1:
        return current[0]
    if len(_normal(reference))<2:
        return None
    matches = [i for i in items.values() if i['status']=='accepted' and not i['superseded_by']
               and i.get('useful') is not False and any(_quote(text,reference) for text in
               (i.get('evidence') or '', (i.get('memory') or {}).get('text',''),i['topic']))]
    return matches[0] if len(matches)==1 else None


def _detach_prior(items, item):
    previous = items.get(item.get('supersedes'))
    if previous and previous.get('superseded_by') == item['id']:
        previous['superseded_by'] = None
    item.update(supersedes=None, supersedes_topic=None)


def _withdraw(items, item, user, stamp, turn):
    # Undoing the replacement does not ratify a superseded design.
    old=item
    visited={item['id']}
    while old.get('supersedes') in items:
        prior=items[old['supersedes']]
        if prior['id'] in visited or prior.get('superseded_by') != old['id']:
            break
        visited.add(prior['id'])
        if prior['status']=='accepted':
            _park(prior,'后续决定已撤回，原方案尚未重新确认',stamp)
        old=prior
    _detach_prior(items,item)
    for field in ('source','memory','support','rationale','gist'):
        item.pop(field,None)
    _change_status(item,'open','none',stamp)
    item.update(updated=stamp,last_turn=turn,idle_turns=0,reason=[],user_excerpt=user,
                assistant_excerpt=None,gist='用户已撤回原决定，等待重新确认。',
                discussion_refs=[dict(role='用户',quote=user,time=stamp,turn=turn,session=item['session'])],
                feedback=[*item['feedback'],dict(action='reopen',note=user,updated=stamp,
                                                  origin='user',turn=turn)])


def _return_predecessor(items, topic, target):
    """Resolve a named return through a unique live decision's recorded lineage."""
    name = _normal(topic)
    candidates = []
    for current in items.values():
        if (current.get('superseded_by') or current['status'] != 'accepted'
                or current['basis'] != 'explicit' or current.get('useful') is False):
            continue
        matching_ids = set()
        successor = current
        while predecessor := items.get(successor.get('supersedes')):
            if (predecessor.get('superseded_by') != successor['id']
                    or predecessor['status'] not in ('accepted', 'rejected')
                    or predecessor['basis'] != 'explicit' or predecessor.get('useful') is False):
                break
            if _normal(predecessor['topic']) == name:
                matching_ids.add(predecessor['id'])
            successor = predecessor
        if matching_ids:
            candidates.append((current, matching_ids))
    if len(candidates) == 1:
        current, matching_ids = candidates[0]
        if not target or target in matching_ids:
            return current
    return None


def _mentions_predecessor(user, assistant, previous, reference, *, except_topic=None):
    name = previous['topic'] if previous else reference
    return any(_quote(text, value) for text in (user, assistant) for value in (name, reference)
               if not re.fullmatch(r'P[0-9]+', value)
               and (except_topic is None or _normal(value) != _normal(except_topic)))


def _step(items, sid, turn, stamp, assistant, user, ops, *, focus=None):
    next_id = max((int(pid[1:]) for pid in items), default=0) + 1
    topics = {_normal(item["topic"]): item for item in items.values()}
    touched = set()
    replacements = []
    verified = {}
    current_topics = (i['topic'] for i in items.values()
                      if not i.get('superseded_by') and i.get('useful') is not False)
    operation_topics = [op['topic'] for op in ops]
    subjects = Subjects(user, [*current_topics, *operation_topics])
    excluded = _shared_evidence(ops, subjects, user)
    for op_index,op in enumerate(ops,1):
        kind = op["op"]
        topic = op["topic"].strip()
        target = op.get("target_id")
        item = items.get(target) if target else topics.get(_normal(topic))
        if target and item and _normal(topic) != _normal(item['topic']):
            # A conflicting model ID cannot reassign the user's utterance.
            continue
        reference = op.get('supersedes') if kind=='accept' else None
        prior = _prior(items,reference)
        if not reference and kind == 'accept':
            prior = replacement_reference(user, topic, items.values())
            if prior:
                reference = prior['topic']
        proof = (_decision_evidence(user, op.get("evidence"), kind, topic, reference, subjects)
                 if op_index not in excluded and kind in ("accept", "reject")
                 and op.get("basis") == "explicit" else None)
        if focus is not None and focus is item and kind in ('accept', 'reject'):
            # The whole anchored utterance was independently validated.
            quote = op["evidence"]
            start = user.index(quote)
            proof = dict(quote=quote, start=start, end=start+len(quote), sentence=quote)
        historical = item and item.get('superseded_by')
        relative = kind == 'accept' and relative_confirmation(
            proof['quote'] if proof else op.get('evidence') or '')
        if relative or (kind == 'accept' and proof and (historical or reference)):
            names = [row['topic'] for row in items.values()] + operation_topics
        if relative and (not proof or not adjacent_choice_evidence(
                assistant, user, topic, proof, names, op.get('reason', []))):
            continue
        parallel = reference and proof and _parallel_choice(
            user, assistant, prior['topic'] if prior else reference, proof['sentence'])
        if parallel:
            prior = reference = None
        returned = None
        if kind == 'accept' and proof and not parallel and (historical or reference):
            if relative or named_return_evidence(topic, proof, names):
                returned = _return_predecessor(items, topic, target if historical else None)
        if returned and (not reference or prior is returned):
            prior = returned
            reference = reference or returned['topic']
            item, target = None, None
        else:
            returned = None
            if proof and (historical or reference or parallel) and relative:
                continue
            if historical:
                # A superseded row carries the original decision and stays intact.
                if (not proof or not prior or prior is item or prior.get('superseded_by')
                        or prior.get('useful') is False
                        or not _mentions_predecessor(user, assistant, prior, reference, except_topic=topic)):
                    continue
                item, target = None, None
        opposite = item and item['status'] == {'accept':'rejected', 'reject':'accepted'}.get(kind)
        if opposite and proof and item['basis'] != 'manual':
            named = names_reversal(proof['sentence'], item['topic'], kind, subjects)
            current = [i for i in items.values() if _normal(i['topic']) == _normal(item['topic'])
                       and not i.get('superseded_by')]
            if (item.get('superseded_by') or item.get('useful') is False
                    or (focus is not item and (not named or len(current) != 1))):
                # Never create a second copy of the very same unresolved subject.
                continue
            else:
                prior, reference = item, item['topic']
                origin = prior.get('source')
                if origin and origin.get('turn') and origin.get('quote'):
                    proof['antecedent'] = dict(topic=prior['topic'], turn=origin['turn'],
                                               quote=origin['quote'])
                item, target = None, None
        elif opposite and item['basis'] == 'manual':
            continue
        if (not target and item and item['status']=='accepted' and reference
                and proof
                and (_quote(user,reference) or _quote(assistant,reference))):
            # Keep the old decision intact even when both topics have the same name.
            item = None
        if item is None:
            if target or kind == "update":
                raise ValueError("议题编号无效")
            pid = f"P{next_id}"
            next_id += 1
            item = dict(session=sid, id=pid, topic=topic, status="open", basis="none",
                        pros=[], cons=[], reason=[], evidence=None, pending_action=None,
                        park_reason=None, supersedes=None, supersedes_topic=None,
                        superseded_by=None, assistant_excerpt=None, user_excerpt=None,
                        idle_turns=0, last_turn=turn, created=stamp, updated=stamp, archived_at=None,
                        useful=None, feedback=[])
            items[pid] = item
            topics[_normal(topic)] = item
        if item["status"] in ("accepted","rejected") and (
                kind in ("open","update") or op.get("basis")!="explicit"
                or not proof):
            continue
        if item["id"] in touched:
            raise ValueError("本轮重复处理同一议题")
        touched.add(item["id"])
        for key in ("pros", "cons"):
            item[key] = _merge(item[key], op.get(key, []))
        item.update(last_turn=turn, idle_turns=0, updated=stamp)
        for key, text in (("assistant_excerpt", assistant), ("user_excerpt", user)):
            item[key] = _excerpt(text, item["topic"]) or item[key]
        reasons = op.get("reason", [])
        basis = op.get("basis", "none")
        if kind in {"accept", "reject"}:
            evidence = proof["quote"] if proof else None
            if evidence:
                verified[op_index] = item
                item.pop("gist",None)
                item.pop("discussion_refs",None)
                item["reason"] = _merge([], reasons)
                _change_status(item, "accepted" if kind == "accept" else "rejected", basis, stamp, evidence)
                item["user_excerpt"] = evidence
                item["source"] = dict(**proof, role="用户", time=stamp, session=sid,
                                      turn=turn, time_kind="archived")
                item.pop('rationale', None)
                rationale = adjacent_reason(user, proof['end'], reasons)
                if rationale:
                    item['rationale'] = dict(**rationale, role='用户', session=sid,
                                             turn=turn, time=stamp, time_kind='archived')
                elif focus is not None or returned is not None or relative:
                    item['reason'] = []
                item["memory"] = None
                item["support"] = None
                memory = op.get("memory")
                if isinstance(memory, dict) and all(isinstance(memory.get(k), str) and memory[k].strip()
                                                    for k in ("title", "facet", "text")):
                    item["memory"] = {k:memory[k].strip() for k in ("title","facet","text")}
                    quote = memory.get("assistant_quote")
                    if isinstance(quote, str) and quote.strip() and quote in assistant:
                        item["support"] = dict(quote=quote, role="助手", time=stamp, session=sid,
                                               turn=turn, start=assistant.index(quote))
                if reference:
                    replacements.append((item, reference, prior, returned is not None))
            elif item["status"] in {"accepted", "rejected"}:
                continue
            elif basis == "inferred":
                item["reason"] = _merge([], reasons)
                _change_status(item, "inferred", basis, stamp, pending_action=kind)
            else:
                item["reason"] = _merge(item["reason"], reasons)
                _change_status(item, "open", "none", stamp, pending_action=kind)
                if basis == "explicit":
                    item["reason"] = _merge(item["reason"], ["用户原话未核实，待确认"])
        else:
            if item["status"] == "parked":
                _change_status(item, "open", "none", stamp)
            if item["status"] in _ACTIVE:
                if op.get("memory") and op["memory"].get("text"):
                    item["gist"] = op["memory"]["text"][:150]
                    # Keep only direct, attributable excerpts from the same turn.
                    refs=[]
                    quote=op["memory"].get("assistant_quote")
                    if isinstance(quote,str) and quote.strip() and quote in assistant and len(quote)<=120:
                        refs.append(dict(role='助手',quote=quote,start=assistant.index(quote)))
                    if len(ops)==1 and user.strip() and len(user)<=160:
                        refs.append(dict(role='用户',quote=user,start=0))
                    item["discussion_refs"]=[dict(r,session=sid,turn=turn,time=stamp) for r in refs]
                else:
                    item.pop("gist",None)
                    item.pop("discussion_refs",None)
                    if len(ops)==1 and len(user)<=160 and _quote(user,item["topic"]):
                        item["discussion_refs"]=[dict(role="用户",quote=user,start=0,session=sid,
                                                        turn=turn,time=stamp)]
                item["reason"] = _merge(item["reason"], reasons)
    for item, reference, previous, returned in replacements:
        name = previous["topic"] if previous else reference
        if previous and (previous.get('superseded_by') or previous.get('useful') is False):
            continue
        if previous is item or (previous is not focus and not returned
                                and not _mentions_predecessor(user, assistant, previous, reference)):
            continue
        item.update(supersedes=previous["id"] if previous else name,
                    supersedes_topic=name if reference in items else reference)
        if previous:
            previous.update(superseded_by=item["id"], updated=stamp)
            if previous["status"] in _ACTIVE:
                _park(previous, "已有替代方案", stamp)
    for item in items.values():
        if item["status"] in _ACTIVE:
            item["idle_turns"] = turn - item["last_turn"]
            if item["idle_turns"] >= TTL:
                _park(item, f"连续{TTL}轮未触及", stamp)
    _limit(items, stamp)
    return verified


def _limit(items, stamp):
    active = [item for item in items.values() if item["status"] in _ACTIVE]
    active.sort(key=lambda item: (item["last_turn"], item["updated"], int(item["id"][1:])))
    for item in active[:max(0, len(active) - LIMIT)]:
        _park(item, "温层容量已满", stamp)


def _apply(root, sid, event_id, kind, operation, extra=None, commit_guard=None):
    root = _init(root)
    _session_id(sid)
    scope = _scope(root)
    if scope and sid != scope:
        raise ValueError('当前会话与账本不匹配')
    _event_id(event_id)
    with _lock(root / "state" / f"{sid}.lock"):
        source = _read_journal(root)
        rows = _journal(root, source)
        items, turn = _state(rows, sid)
        added = b""
        seen = any(row["session"] == sid and row["kind"] == kind and row["event_id"] == event_id
                   for row in rows)
        if not seen:
            # Transitions replace nested values. Keep the immutable journal's
            # lists and source records shared until a field is replaced.
            previous, items = items, {pid: item.copy() for pid, item in items.items()}
            stamp = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            turn = operation(items, turn, stamp, rows) if kind=="pair" else operation(items, turn, stamp)
            changes = [item for pid, item in items.items() if item != previous.get(pid)]
            from contextlib import nullcontext
            with commit_guard() if commit_guard else nullcontext():
                added = _append(root, dict(session=sid, event_id=event_id, kind=kind, turn=turn, changes=changes, **(extra or {})))
        # A retry also repairs projections after a commit followed by an I/O error.
        # Compare exact bytes under the projection lock, even for retries.
        # A torn tail or a different writer requires a full decode.
        prior = None
        if source.endswith(b"\n"):
            projected = rows + [json.loads(added)] if added else rows
            prior = (root, source + added, projected)
        token = _projection_input.set(prior)
        try:
            rebuild(root)
        finally:
            _projection_input.reset(token)
        return _flat(items)


def process(root, sid, event_id, assistant, user, model, *, commit_guard=None):
    import inference
    extra = dict(model=os.environ.get(inference.MODEL_ENV, "unknown"),
                 effort=os.environ.get(inference.EFFORT_ENV, inference.DEFAULT_EFFORT),
                 prompt_version=synthesis.prompt_version(inference.PROMPT),
                 redaction_version=os.environ.get("OLT_REDACTION_VERSION", "unknown"))
    def operation(items, turn, stamp, rows):
        ordered = _flat(items)
        text = assistant + "\n" + user
        normalized = _normal(text)
        ids = re.compile(r"(?<![a-zA-Z0-9])P[1-9][0-9]*(?![a-zA-Z0-9])",re.I)
        user_ids = {pid.upper() for pid in ids.findall(user)}
        mentioned_ids = user_ids | {pid.upper() for pid in ids.findall(assistant)}
        request = _normal(user)
        mentioned = [item for item in ordered if item["status"] in _ACTIVE | {"parked"}
                     and (item["id"] in mentioned_ids or _normal(item["topic"]) in normalized)]
        # The user's focus takes priority over an assistant's long enumeration.
        mentioned.sort(key=lambda i:(i["id"] in user_ids, _normal(i["topic"]) in request,
                                     i["id"] in mentioned_ids), reverse=True)
        mentioned_ids = {item["id"] for item in mentioned}
        active = [item for item in ordered if item["status"] in _ACTIVE and item["id"] not in mentioned_ids]
        active.sort(key=lambda item: item["idle_turns"])
        summaries = []
        for item in (mentioned + active)[:LIMIT]:
            count = 1 if item["idle_turns"] >= 5 else 3
            summaries.append(dict(id=item["id"], topic=item["topic"], idle_turns=item["idle_turns"],
                                  pros=item["pros"][-count:], cons=item["cons"][-count:]))
            if item["status"]=="inferred":
                summaries[-1]["status"]="inferred"
            if item.get("gist"):
                summaries[-1]["gist"] = item["gist"]
        scoped = [row for row in rows if row["session"] == sid]
        current = tracks(Path(root), ordered, scoped, internal=True)
        names = {synthesis.identity(item): (item['topic'], item['id']) for item in ordered
                 if item['status'] in ('accepted', 'rejected')}
        recalled, lookup = synthesis.recall(current,assistant,user,names=names)
        data = dict(open_items=summaries+recalled, assistant=assistant, user=user)
        result = model(data)
        reopened = None if result.get('skipped_review') else withdrawal(ordered, user)
        if reopened is None and scoped and not result.get('skipped_review'):
            prior=previous_withdrawal(user,assistant,ordered,scoped[-1],_ops(result))
            reopened=items.get(prior)
        focus, retained = None, []
        if reopened is None and not result.get('skipped_review'):
            reopened, retained = local_withdrawal(ordered, user, _ops(result))
        if reopened is None and not result.get('skipped_review'):
            change = focused_change(ordered, assistant, user, _ops(result))
            if change:
                focus, action, quote, reasons = change
                focus = items[focus['id']]
                if action == 'withdraw':
                    reopened = focus
                else:
                    result = dict(ops=[dict(op=action, topic=focus['topic'], target_id=focus['id'],
                                            basis='explicit', evidence=quote, reason=reasons)])
            elif needs_focus(user):
                result = dict(ops=[dict(op, basis='inferred') if op['op'] in ('accept', 'reject')
                                   else op for op in _ops(result)])
        if reopened is not None:
            _withdraw(items,reopened,user,stamp,turn+1)
            result = dict(ops=retained)
        verified = _step(items, sid, turn + 1, stamp, assistant, user, _ops(result), focus=focus)
        unverified = {_normal(op["topic"]) for i,op in enumerate(result["ops"], 1)
                      if i not in verified and op["op"] in ("accept","reject")
                      and op.get("basis") == "explicit"}
        if verified and result.get("synthesis"):
            # R references may span several facts. Retain only those still valid
            # after this turn, before binding the new revision for replay.
            after = tracks(Path(root), _flat(items), scoped, internal=True)
            # bind rejects any edit citing an unverified N. Also veto an
            # unverified subject named in prose with incomplete citations.
            edits = [edit for edit in result["synthesis"] if not any(
                name in _normal(edit[field]) for name in unverified for field in ("title","text","facet"))]
            replaced = {'N'+str(n): synthesis.identity(items[item['supersedes']])
                        for n,item in verified.items() if item.get('supersedes') in items}
            revisions = synthesis.bind(edits,lookup,verified,after,replaced=replaced)
            if revisions:
                extra["revisions"] = revisions
        if not unverified and result.get("brief") and result["ops"]:
            ids = [i["id"] for i in items.values() if i["last_turn"] == turn + 1]
            extra["brief"] = dict(result["brief"], ids=ids, updated=stamp)
        return turn + 1

    return _apply(root, sid, event_id, "pair", operation, extra, commit_guard)


def close(root, sid, event_id):
    def operation(items, turn, stamp):
        for item in items.values():
            if item["status"] in _ACTIVE:
                _park(item, "会话收尾", stamp)
        return turn

    return _apply(root, sid, event_id, "close", operation)


def correct(root, sid, pid, action, note=""):
    if action not in {"accept", "reject", "park", "reopen", "useless", "useful", "revisit"}:
        raise ValueError("人工操作无效")
    if not isinstance(note, str):
        raise ValueError("人工备注无效")

    def operation(items, turn, stamp):
        if pid not in items:
            raise ValueError("议题编号无效")
        item = items[pid]
        feedback = dict(action=action, note=note.strip(), updated=stamp)
        item["feedback"] = [*item["feedback"], feedback]
        item["updated"] = stamp
        if action in {"useful", "useless"}:
            item["useful"] = action == "useful"
        elif action == "park":
            _park(item, note.strip() or "人工搁置", stamp)
        elif action != "revisit":
            status = {"accept": "accepted", "reject": "rejected", "reopen": "open"}[action]
            evidence = item["evidence"] if item["status"] == status else None
            if status != item["status"]:
                _detach_prior(items, item)
                for field in ("source", "memory", "support", "rationale", "gist", "discussion_refs"):
                    item.pop(field, None)
                item.update(user_excerpt=None, reason=[])
            _change_status(item, status, "manual", stamp, evidence)
            item.update(last_turn=turn, idle_turns=0)
            if note.strip():
                item["reason"] = _merge(item["reason"], [note])
            _limit(items, stamp)
        return turn

    return _apply(root, sid, uuid4().hex, "correction", operation)


def reading(root, rows, flat):
    """Project short paragraphs. Keep source events intact, omit stale and dismissed notes."""
    lookup = {(i['session'], i['id']): i for i in flat}
    history = root / 'review.json'
    try:
        local = json.loads(history.read_bytes()) if history.exists() else []
    except (ValueError, OSError):
        local = []
    notes = [n for n in (local if isinstance(local, list) else []) if isinstance(n, dict)
             and all(isinstance(n.get(k), str) for k in ('session','title','story','updated'))
             and all(k in n and (isinstance(n[k], str) or n[k] is None) for k in ('pros','cons'))
             and isinstance(n.get('ids'),list) and all(isinstance(i,str) for i in n['ids'])]
    notes += [dict(r['brief'], session=r['session']) for r in rows if r.get('brief')]
    selected = []
    seen = set()
    for note in reversed(notes):
        sid = note['session']
        refs = [lookup.get((sid, pid)) for pid in note['ids']]
        if not refs or not all(refs):
            continue
        if any(i.get('useful') is False for i in refs):
            continue
        if any(f['updated'] > note['updated'] and f['action'] in ('accept','reject','park','reopen')
               for i in refs for f in i['feedback']):
            continue
        signature = (sid, _normal(note['story']), note['pros'], note['cons'])
        if signature in seen:
            continue
        seen.add(signature)
        selected.append(note)
    return selected[::-1]


def markdown(notes):
    lines = ['# 对话摘要', '']
    previous = None
    for n in notes:
        if n['session'] != previous:
            lines.extend(['## 会话 ' + n['session'][-8:], ''])
            previous = n['session']
        for label, text in [('### ',n['title']),('',n['story']),('**Pros**　',n['pros']),('**Cons**　',n['cons'])]:
            if text:
                lines.extend([label + re.sub(r'([\\`*_{}\[\]<>|!#])',r'\\\1',text), ''])
    return '\n'.join(lines)


def tracks(root, items, rows=None, *, internal=False):
    """Build both reading views from current decisions and optional reviewed copy."""
    try:
        review = json.loads((root / 'project-review.json').read_bytes())
    except (ValueError, OSError):
        review = {}
    if not isinstance(review, dict):
        review = {}
    index = {(i['session'], i['id']): i for i in items}
    result = {'pros': [], 'cons': []}
    used = set()

    def side(item):
        if not item or item['useful'] is False:
            return None
        new = index.get((item['session'], item['superseded_by']))
        replaced = new and new['status'] in ('accepted', 'rejected') and new['useful'] is not False
        if item['status'] == 'rejected':
            return None if replaced else 'cons'
        if item['status'] == 'accepted':
            if replaced and new['status'] == 'rejected':
                return None
            return 'cons' if replaced else 'pros'

    def sources(item):
        if item['basis'] == 'manual':
            action = next((f for f in reversed(item['feedback']) if f['action'] in ('accept','reject')),None)
            return [dict(quote=action['note'], role='人工修订', time=action['updated'],
                         session=item['session'])] if action and action['note'] else []
        if not item.get('evidence'):
            return []
        origin = item.get('source') or dict(quote=item['evidence'], role='用户',
                    time=item['archived_at'], session=item['session'], turn=item['last_turn'])
        return [r for r in (item.get('support'), origin, item.get('rationale')) if r]

    def reviewed(entry):
        refs = entry.get('refs')
        return [r for r in refs if isinstance(r,dict) and isinstance(r.get('quote'),str)
                and r['quote'] and r.get('role') in ('用户','助手')
                and isinstance(r.get('time'),str)] if isinstance(refs,list) else []

    # Legacy notes lack revision pins. Their only safe implicit binding is
    # the first decision on that ID. Never overwrite a review file on rebuild.
    rows = rows if rows is not None else _journal(root)
    first = {}
    for row in rows if review else ():
        for change in row['changes']:
            if change['status'] in ('accepted','rejected'):
                first.setdefault((row['session'],change['id']), synthesis.identity(change))

    def current(note, keys):
        pins = note.get('revisions')
        if pins is not None and not isinstance(pins, dict):
            return False
        return all(side(index.get(k)) == note['side'] and index[k]['basis'] != 'manual'
                   and synthesis.identity(index[k]) == (
                       pins.get(k[1]) if pins is not None else first.get(k))
                   for k in keys)

    reviewed_keys = []
    notes = review.get('entries')
    overview_valid = True
    for note in notes if isinstance(notes, list) else []:
        if not isinstance(note, dict) or not all(isinstance(note.get(k), str)
                for k in ('session', 'title', 'text', 'side')):
            continue
        ids = note.get('ids')
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            continue
        keys = [(note['session'], pid) for pid in ids]
        if note['side'] not in result or not current(note,keys):
            overview_valid = False
            continue
        refs = reviewed(note) or [r for k in keys for r in sources(index[k])]
        binding = (note['session'], ids, note['title'], note['text'], refs)
        if 'revisions' in note:
            binding += ([synthesis.identity(index[k]) for k in keys],)
        result[note['side']].append(dict(title=note['title'], text=note['text'], refs=refs,
                                         facet=note.get('facet') or note['title'],
                                         stamp=max(index[k]['archived_at'] for k in keys),
                                         key=synthesis.anchor(*binding)))
        if note['side']=='pros':
            reviewed_keys.append(result['pros'][-1]['key'])
        used.update(keys)

    for item in sorted(items, key=lambda i: i['updated'], reverse=True):
        track = side(item)
        successor = index.get((item['session'], item['superseded_by']))
        historical_rejection = (item['status'] == 'rejected' and item['useful'] is not False
                                and successor and successor['status'] == 'accepted'
                                and successor['useful'] is not False and bool(sources(item)))
        if historical_rejection:
            track = 'cons'
        if not track or (item['session'], item['id']) in used:
            continue
        title = item['topic']
        decision = next((f for f in reversed(item['feedback'])
                         if f['action'] in ('reject', 'accept', 'reopen', 'park')), {})
        note = decision.get('note') if item['basis'] == 'manual' else ''
        if track == 'pros':
            parts = [note] if note else item['pros'][:2]
            if item['cons']:
                parts = parts + ['代价与风险包括' + '、'.join(s.rstrip('。') for s in item['cons'])]

        elif item['status'] == 'accepted':
            replacement=index[item['session'],item['superseded_by']]
            title = replacement.get('supersedes_topic') or title
            reasons = replacement['reason']
            preferred = [reason for reason in reasons if reason.startswith('用户理由：')] or reasons
            parts = [re.sub('^(用户理由|助手分析)：','',reason) for reason in preferred[:2]]
            if not parts:
                parts = ['替代方案为「'+replacement['topic']+'」'] if replacement['topic']!=item['topic'] else ['原方案已被替换']
        else:
            parts = [note] if note else (item['cons'] if item['basis'] == 'manual' else
                                         item['reason'] or item['cons'])[:2]
        text = '。'.join(dict.fromkeys(s.strip().rstrip('。') for s in parts if s))
        memory = item.get('memory') if item['basis'] == 'explicit' else None
        refs = sources(item)
        if track == 'cons' and item['status'] == 'accepted':
            refs = sources(item) + sources(replacement)
            memory = None
        source = (item.get('source') or {}).get('quote')
        if not text and source:
            text = source.rstrip('。')
            reason = (item.get('rationale') or {}).get('quote')
            if reason:
                text += '。理由：' + reason.rstrip('。')
        if memory:
            entry = dict(memory, refs=refs)
        else:
            entry = dict(title=title, text=text + '。' if text else '', refs=refs, facet=title)
        key = synthesis.identity(item)
        if historical_rejection:
            entry['text'] = '曾否决，后续已重新采纳。' + (entry['text'] or item.get('evidence') or '')
            key = synthesis.anchor(key, synthesis.identity(successor), 'historical rejection')
        if track == 'cons' and item['status'] == 'accepted':
            key = synthesis.anchor(key, synthesis.identity(replacement))
        entry.update(stamp=item["archived_at"],key=key)
        if entry not in result[track]:
            result[track].append(entry)
    intro = review.get('overview')
    overview = intro.strip() if overview_valid and isinstance(intro, str) else ''
    result['overview'] = overview
    if overview:
        result['_overview_keys'] = reviewed_keys
    if overview and reviewed(review):
        result['overviewRefs'] = reviewed(review)
    # Group by display title only after resolving identities and explicit
    # replacements. Two independent choices can have the same title and facet.
    for track in ('pros', 'cons'):
        result[track] = [dict(title=entry['title'], parts=[dict(
            text=entry['text'], refs=entry['refs'], facet=entry['facet'],
            stamp=entry['stamp'], keys=[entry['key']])]) for entry in result[track]]
    synthesis.revise(result,rows)
    if not internal:
        evolution = decision_evolution(index)
        if evolution:
            result['evolution'] = evolution
        result.pop('_overview_keys',None)
        for side in ('pros','cons'):
            for block in result[side]:
                for part in block['parts']:
                    for field in ('keys','stamp','facet'):
                        part.pop(field,None)
    return result


def decision_evolution(index):
    """Follow reciprocal decision links within one session, separately from both tracks."""
    def citeable(ref, session):
        return (isinstance(ref, dict) and ref.get('session') == session
                and isinstance(ref.get('turn'), int) and ref['turn'] > 0
                and all(isinstance(ref.get(key), str) and ref[key]
                        for key in ('quote', 'time', 'role')))

    decisions = {key: item for key, item in index.items()
                 if item['status'] in ('accepted', 'rejected') and item['basis'] == 'explicit'
                 and item.get('useful') is not False and citeable(item.get('source'), key[0])}
    chains = []
    for (session, _), current in decisions.items():
        if current.get('superseded_by'):
            continue
        chain = [current]
        while previous := decisions.get((session, chain[-1].get('supersedes'))):
            newer = chain[-1]
            if (previous.get('superseded_by') != newer['id']
                    or previous['source']['turn'] >= newer['source']['turn']):
                break
            chain.append(previous)
        if len(chain) == 1:
            continue
        steps = []
        for item in reversed(chain):
            source, reason = item['source'], item.get('rationale')
            if not citeable(reason, session) or reason['turn'] != source['turn']:
                reason = None
            steps.append(dict(topic=item['topic'], status=item['status'],
                              source=source, rationale=reason))
        chains.append(dict(title=current['topic'], steps=steps))
    return chains


def track_markdown(data, key, *, shared=None):
    lines = ['# ACCEPTED' if key == 'pros' else '# DECLINED']
    citations = [] if shared is None else shared
    # Current sources are flat records. Index by the displayed fields and
    # compare the full record inside each bucket, including any legacy fields.
    def bucket(ref):
        return ref['role'], ref['time'], ref['quote']
    positions = {}
    for number, ref in enumerate(citations, 1):
        positions.setdefault(bucket(ref), []).append(number)

    def annotated(text, refs):
        marks = []
        for ref in refs:
            candidates = positions.setdefault(bucket(ref), [])
            for number in candidates:
                if citations[number-1] == ref:
                    break
            else:
                citations.append(ref)
                number = len(citations)
                candidates.append(number)
            marks.append(f'[^{number}]')
        return safe(text) + ''.join(marks)
    if key == 'pros' and data['overview']:
        lines.append(safe(data['overview']))
    for entry in data[key]:
        lines.append('### ' + safe(entry['title']))
        lines.append(''.join(annotated(p['text'],p['refs']) for p in entry['parts']))
    if shared is not None:
        return '\n\n'.join(lines)
    lines.extend(_footnotes(citations))
    return '\n\n'.join(lines) + '\n'


def _footnotes(citations):
    for i,ref in enumerate(citations,1):
        origin = (' · '+safe(ref['session'])+(' · 第'+str(ref['turn'])+'轮' if ref.get('turn') else '')) if ref.get('project_source') else ''
        yield f"[^{i}]: {safe(ref['role'])}{origin} · {safe(ref['time'][:10])} · {safe(ref['quote'])}"


def discussion(items):
    """Local reading aid only. Never feed pending work to project synthesis."""
    import inference
    def redact(text):
        return inference.PRIVATE_PATTERN.sub('[已脱敏]',text)
    entries=[]
    for item in items:
        if item['status'] not in _ACTIVE or item.get('useful') is False:
            continue
        entries.append(dict(title=redact(item['topic']),text=redact(item.get('gist') or ''),
                            refs=[dict(r,quote=redact(r['quote'])) for r in item.get('discussion_refs',[])]))
    return entries


def document(data, *, discussion=()):
    refs = []
    sections = [track_markdown(data, side, shared=refs) for side in ('pros','cons')]
    if data.get('evolution'):
        lines = ['# 决定演变']
        for chain in data['evolution']:
            lines.append('### ' + safe(chain['title']))
            steps = []
            for number, step in enumerate(chain['steps'], 1):
                source = step['source']
                status = '采纳' if step['status'] == 'accepted' else '否决'
                stage = '当前' if number == len(chain['steps']) else '历史'
                text = f"{number}. 第{source['turn']}轮 · {stage}{status} · {safe(step['topic'])}"
                refs.append(dict(source, project_source=True))
                text += f" · {safe(source['quote'])}[^{len(refs)}]"
                rationale = step['rationale']
                if rationale:
                    refs.append(dict(rationale, project_source=True))
                    text += f" · 理由：{safe(rationale['quote'])}[^{len(refs)}]"
                steps.append(text)
            lines.append('\n'.join(steps))
        sections.append('\n\n'.join(lines))
    if discussion:
        lines=['# 讨论中（尚未定案）']
        for row in discussion:
            title='### '+safe(row['title'])
            if row['text']:
                title+='\n\n'+safe(row['text'])
            for ref in row['refs']:
                refs.append(dict(ref,project_source=True))
                title+=f'[^{len(refs)}]'
            lines.append(title)
        sections.append('\n\n'.join(lines))
    return ('\n\n'.join([*sections, *_footnotes(refs)]) + '\n').encode()


class _LineMatcher(difflib.SequenceMatcher):
    """Exact line matching, including the many repeated Markdown separators.

    Use one character per distinct line so str.find can skip entire ranges.
    Keep SequenceMatcher's recursion, tie order and opcodes. No junk heuristic
    may discard blank lines or change the boundaries of a manual edit.
    """
    def __init__(self, original, changed):
        if len(original) + len(changed) > 0x110000:
            # Arbitrary input remains supported beyond the character alphabet.
            super().__init__(None, original, changed, autojunk=False)
            return
        codes = {}
        def encode(lines):
            return ''.join(codes.setdefault(line, chr(len(codes))) for line in lines)
        super().__init__(None, encode(original), encode(changed), autojunk=False)

        # Renumbering footnotes often changes every fourth line. A line
        # absent from the other document breaks every possible match.
        self._runs = [0] * (len(self.a) + 1)
        for i in reversed(range(len(self.a))):
            if self.a[i] in self.b2j:
                self._runs[i] = self._runs[i+1] + 1

    def find_longest_match(self, alo=0, ahi=None, blo=0, bhi=None):
        a, b = self.a, self.b
        if not isinstance(a, str):
            return super().find_longest_match(alo, ahi, blo, bhi)
        ahi = len(a) if ahi is None else ahi
        bhi = len(b) if bhi is None else bhi
        left, right, size = alo, blo, 0
        limit = min(bhi-blo, max(self._runs[alo:ahi], default=0))
        # The earliest equal-length match wins. Search only for a longer
        # run, retrying this same start if a later occurrence could beat it.
        for i in range(alo, ahi):
            if i + size >= ahi or size >= limit:
                break
            if self._runs[i] <= size:
                continue
            start = blo
            while i + size < ahi and start + size < bhi:
                j = b.find(a[i:i+size+1], start, bhi)
                if j < 0:
                    break
                left, right = i, j
                size += 1
                while i+size < ahi and j+size < bhi and a[i+size] == b[j+size]:
                    size += 1
                start = j+1
        return difflib.Match(left, right, size)


def _merge_document(base, local, new):
    """Apply independent line edits. Overlap leaves the editor's version untouched."""
    if local == base or local == new:
        return new
    if base is None:
        return None
    if new == base:
        return local
    original = base.splitlines(keepends=True)
    edits = {}
    for raw in (local, new):
        lines = raw.splitlines(keepends=True)
        for op, start, end, a, b in _LineMatcher(original,lines).get_opcodes():
            if op == 'equal':
                continue
            block = lines[a:b]
            key = (start,end)
            if key in edits and edits[key] != block:
                return None
            edits[key] = block
    result = []
    pos = 0
    for (start,end), block in sorted(edits.items()):
        if start < pos:
            return None
        result.extend(original[pos:start])
        result.extend(block)
        pos = end
    return b''.join(result + original[pos:])


def save_document(root, data, stem='Alog', *, discussion=()):
    def read_if_present(file):
        try:
            return file.read_bytes()
        except FileNotFoundError:
            return None

    path = root/(stem+'.md')
    base = root/'.alog-base'
    pending = root/(stem+'.pending.md')
    if stem=='Alog' and not path.exists() and not base.exists() and (root/'YLog.md').is_file():
        # Keep the old file intact, including any local edits, on the first upgrade.
        _atomic(path,(root/'YLog.md').read_bytes())
        if (root/'.ylog-base').exists():
            _atomic(base,(root/'.ylog-base').read_bytes())
    new = document(data, discussion=discussion)
    old = read_if_present(base)
    local = read_if_present(path)
    merged = new if local is None else _merge_document(old,local,new)
    if merged is None or read_if_present(path) != local:
        _atomic(pending,new)
        return
    if merged != local:
        _atomic(path,merged)
    if new != old:
        _atomic(base,new)
    pending.unlink(missing_ok=True)
