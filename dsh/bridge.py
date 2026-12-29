"""One user command on a single, persisted dsh v4 session."""
import json
from contextlib import contextmanager
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))
import dsh
from dsh import capture, inference, ingest, ledger, require


def current(rows, project, sid, cmd, created, boundary=None, *, allow_tail_command=False):
    head = rows[0]
    require(head['id'] == sid and head['createdAt'] == created and not head.get('origin')
            and not head.get('parentSession') and not head.get('inheritedEventCount'),
            '保存的会话与当前主会话不一致。')
    if boundary is not None:
        completed_seq, stamp, turn = boundary
        require(0 <= completed_seq < len(rows)-1, '未找到宿主确认的结束事件。')
        rows = rows[:completed_seq+2]
        tail = rows[-1]
        require(tail['seq'] == completed_seq and tail['type'] == 'turn/end'
                and tail['time'] == stamp and tail['data']['turn'] == turn
                and tail['data']['reason'] == {'kind':'completed'}, '宿主结束事件与快照不匹配。')
    # Verify continuity before normalizing the dsh event stream for Alog.
    result = [head]
    previous = created
    retained_header = None
    has_header = False
    running, seen = set(), set()
    for index, row in enumerate(rows[1:]):
        tick, tag, data = row['time'], row['type'], row['data']
        require(type(row['seq']) is int and row['seq'] == index and
                type(tick) is int and previous <= tick <= dsh.time.time()*1000+3000)
        previous = tick
        if tag == 'command/run':
            key = data['commandId']
            require(data['name'] == 'alog' and data['source'] == {'kind': 'user'}
                    and 'args' not in data and isinstance(key, str) and key and key not in seen,
                    '该会话包含其他指令或未知来源，未导入。')
            if key == cmd:
                # dsh can set the title asynchronously during the flush.
                require(all(r['type'] == 'session/title' for r in rows[index+2:]),
                        '会话仍在变化，请稍后重试。')
            seen.add(key)
            running.add(key)
        elif tag in ('model/selection', 'session/title-llm-request'):
            # Auxiliary requests are never included in a classification payload.
            dsh.routing(data if tag == 'model/selection' else data['route'])
        elif tag == 'command/done':
            require(data['commandId'] in running and data['kind'] in ('success', 'error'))
            running.remove(data['commandId'])
        else:
            if tag == 'turn/start':
                has_header = False
            elif tag == 'request/header':
                retained_header = row
                has_header = True
            elif tag == 'assistant/message':
                # dsh emits request/header only on change. The importer verifies
                # the effective provider and model against both response fields.
                if not has_header and retained_header:
                    result.append(dict(retained_header, seq=len(result)-1, time=tick))
                message = data['message']
                require(isinstance(message['content'], list))
                visible = [b for b in message['content'] if b.get('type') != 'reasoning']
                row = dict(row, data=dict(data, message=dict(message, content=visible)))
            result.append(dict(row, seq=len(result)-1))
    trailing = [row['data']['commandId'] for row in rows[1:] if row['type']=='command/run'
                and row['data']['commandId'] in running]
    if allow_tail_command and len(trailing)==1:
        require(next(row['type'] for row in reversed(rows[1:]) if row['type']!='session/title')=='command/run',
                '会话仍在变化，请稍后重试。')
    else:
        require(running == ({cmd} if cmd else set()), '无法确认当前指令已保存，请稍后重试。')
    require(any(r['type'] == 'turn/end' for r in result), '请先完成一轮纯文本对话。')
    return dsh.conversation(result, project)


def imported(project, source, sid, created, cmd=None, pin=None):
    session, pairs = current(dsh.decode(source), project, sid, cmd, created, allow_tail_command=cmd is None)
    root = dsh.destination(project, session)
    require(root.is_dir(), '请先按次授权导入本会话。')
    with ledger._lock(root/'service.lock'):
        state = ingest.read(root/'import.json', {})
        count = state.get('count')
        require(type(count) is int and 0 < count <= len(pairs) and 'pending' not in state
                and state.get('signature') == capture.digest(session,pairs[:count])
                and (pin is None or state['signature'] == pin), '已授权历史失效或导入仍在进行。')
        require(ingest.read(root/'settings.json',{}).get('session_id') == session)
        rows = ledger._journal(root)
        items, analyzed = ledger._state(rows,session)
        require(analyzed == count-1, '处理记录不完整。')
        return state['signature'], pairs[:count], items, ledger.tracks(root,list(items.values()),rows,internal=True)


def located(ref, pairs):
    quote = ref.get('quote')
    role = {'用户':'user', '助手':'assistant'}.get(ref.get('role'))
    if not role or not isinstance(quote,str) or not quote:
        return None
    column = 0 if role == 'user' else 1
    preferred = ref.get('turn')
    if type(preferred) is int:
        turn = preferred + (role == 'user')
        if 1 <= turn <= len(pairs) and quote in pairs[turn-1][column][1]:
            return turn, role
    matches = [i for i,pair in enumerate(pairs,1) if quote in pair[column][1]]
    return (matches[0], role) if len(matches)==1 else None


def handoff(action, project, sid, source, cmd, created, extra):
    parent = capture.folder(project)/'dsh'
    require(parent.resolve()==parent, '项目交接目录异常。')
    if action == 'handoff include':
        require(dsh.destination(project,'dsh-'+sid).is_dir(), '请先按次授权导入本会话。')
    else:
        require(parent.is_dir(), '项目尚无已授权的交接会话。')
    index = parent/'handoff.json'
    lock = parent/'handoff.lock'
    require(not index.is_symlink() and not lock.is_symlink(), '项目交接目录异常。')
    with ledger._lock(lock):
        members = ingest.read(index,{})
        require(isinstance(members,dict) and len(members)<=32, '项目授权范围异常。')
        if action == 'handoff include':
            require(sid in members or len(members)<32, '当前项目交接最多 32 个会话。')
            signature, *_ = imported(project,source,sid,created,cmd)
            with commit_permission():
                members[sid] = dict(created=created,signature=signature)
                capture.save(index,members)
            return '已授权本会话当前已导入的历史进入项目交接。更新导入后可重新授权。'
        if action == 'handoff exclude':
            with commit_permission():
                members.pop(sid,None)
                capture.save(index,members)
            return '本会话已移出项目交接。'
        sections = {'pros':{}, 'cons':{}, 'open':{}}
        invalid = []
        for member, proof in sorted(members.items()):
            if action == 'handoff cite' and member != extra[0]:
                continue
            try:
                require(dsh.re.fullmatch(dsh._SESSION,member) and isinstance(proof,dict))
                path = source.parent.parent/member/source.name
                _,pairs,items,tracks = imported(project,path,member,proof['created'],pin=proof['signature'])
            except (ValueError, KeyError, TypeError, OSError):
                invalid.append(member)
                continue
            def add(side,title,body,refs,item=None):
                details = [body]
                if item:
                    for key,label in [('reason','理由'),('pros','适用条件与收益'),('cons','条件与代价')]:
                        if item.get(key):
                            details.append(label+'：'+'；'.join(item[key]))
                details = tuple(line[:500] for line in details if line)
                sources = sections[side].setdefault((title[:160],details),set())
                verified = [origin for ref in refs if (origin:=located(ref,pairs))]
                sources.update((member,*origin) for origin in verified)
                if not verified:
                    sources.add((member,0,''))
            keys = {ledger.synthesis.identity(item):item for item in items.values()}
            for side in ('pros','cons'):
                for block in tracks[side]:
                    for part in block['parts']:
                        candidates = [keys[k] for k in part['keys'] if k in keys]
                        add(side,block['title'],part['text'],part['refs'],candidates[0] if len(candidates)==1 else None)
            for item in items.values():
                if item['status'] in ledger._ACTIVE and item.get('useful') is not False:
                    add('open',item['topic'],item.get('gist') or '',item.get('discussion_refs',[]),item)
            if action == 'handoff cite':
                turn,role = int(extra[1]),extra[2]
                require(any((member,turn,role) in refs for section in sections.values() for refs in section.values()),
                        '当前项目交接没有这条有效引文。')
                original = pairs[turn-1][role=='assistant'][1]
                return f'{member} · 第 {turn} 轮 · {role}\n'+original[:10000]+('\n（显示前 10000 字）' if len(original)>10000 else '')
        require(action != 'handoff cite', '来源未授权、未找到或历史已失效。')
        output = []
        conflicting = {ledger.synthesis.normal(title) for title,_ in sections['pros']} & {
            ledger.synthesis.normal(title) for title,_ in sections['cons']}
        if conflicting:
            names = sorted({title for title,_ in sections['pros'] if ledger.synthesis.normal(title) in conflicting})
            output.append('各会话结论有分歧，请核对适用条件和原话：'+'、'.join(ledger.safe(name) for name in names[:30]))
        for side,title in [('pros','ACCEPTED'),('cons','DECLINED'),('open','讨论中（尚未定案）')]:
            output.append('# '+title)
            for (topic,details),refs in list(sections[side].items())[:30]:
                output.extend(['- '+ledger.safe(topic),*(f'  {ledger.safe(line)}' for line in details)])
                output.extend('  /alog handoff cite {} {} {}'.format(*ref) if ref[1] else
                              '  '+ref[0]+' · 当前无可回源引文' for ref in sorted(refs)[:8])
            if len(sections[side])>30:
                output.append('仅显示前 30 项。')
        if invalid:
            output.append('已排除失效来源：'+'、'.join(invalid))
        if not members:
            output.append('项目尚无已授权的交接会话。')
        return '\n'.join(output)


@contextmanager
def commit_permission():
    print('{"kind":"commit"}', flush=True)
    require(sys.stdin.readline(16) == 'commit\n', '提交权限已撤回。')
    yield


def main(action, file, cwd, sid, cmd, created, *extra):
    require(not capture.restricted_client() and action in ('check', 'show', 'import --consent', 'track ingest',
                                                'handoff include', 'handoff exclude', 'handoff show', 'handoff cite'))
    project = Path(cwd).resolve(strict=True)
    require(str(project) == cwd and project.is_dir(), '无法确认当前项目目录。')
    if action.startswith('handoff '):
        return handoff(action, project, sid, Path(file), cmd, int(created), extra)
    boundary = tuple(map(int,extra)) if action == 'track ingest' else None
    rows = dsh.decode(Path(file))
    session, pairs = current(rows, project, sid, cmd or None, int(created), boundary)
    if action == 'check':
        last = next(row for row in reversed(rows[1:]) if row['type']=='turn/end')
        return dict(text=f'本地检查通过，共 {len(pairs)} 轮。未导入，未调用模型。使用 /alog 查看授权说明。',
                    boundary=[last['seq'],last['time'],last['data']['turn']])
    if action in ('import --consent', 'track ingest'):
        root, added = dsh.apply_session(project, session, pairs, commit_permission)
        msg = f'新增 {added} 轮，累计 {len(pairs)} 轮。'
    else:
        root = dsh.destination(project, session)
        missing = '已保存的历史和当前会话不一致，请回到原会话用 /alog check 核对。'
        require(root.is_dir(), '本会话尚未导入。可先用 /alog check 在本机核对。')
        with ledger._lock(root/'service.lock'):
            state = ingest.read(root/'import.json', {})
            count = state.get('count', 0)
            require('pending' not in state,
                    '上次导入尚未完成。请保留原会话，用 /alog check 核对后重新授权导入。')
            require(type(count) is int and 0 < count <= len(pairs) and 'pending' not in state
                    and state.get('signature') == capture.digest(session, pairs[:count])
                    and (root/'Alog.md').is_file(), missing)
            require(ingest.read(root/'settings.json',{}).get('session_id')==session,missing)
            items, analyzed = ledger._state(ledger._journal(root),session)
            require(analyzed == count-1, '处理记录不完整，请保留原会话并核对导入进度。')
            statuses = [i['status'] for i in items.values()
                        if i.get('useful') is not False and not i.get('superseded_by')]
            pending=sum(status in ledger._ACTIVE for status in statuses)
            msg = (f'已导入 {count} 轮，当前共 {len(pairs)} 轮。'
                   f'已分析 {analyzed} 组，讨论中 {pending} 项，'
                   f'采纳 {statuses.count("accepted")} 项，否决 {statuses.count("rejected")} 项。')
            if count<len(pairs):
                msg+='新轮次尚未导入，请用 /alog check 核对后按次授权。'
            elif count==1:
                msg+='等待下一轮用户反馈。'
    if (root/'Alog.pending.md').exists():
        msg += '另有待合并更新 Alog.pending.md。'
    return msg + '\n~/' + str((root/'Alog.md').relative_to(Path.home()))


if __name__ == '__main__':
    os.umask(0o077)
    try:
        result = main(*sys.argv[1:])
        response = dict(ok=True, **(result if isinstance(result,dict) else dict(text=result)))
    except inference.InferenceError as exc:
        response = dict(ok=False, text=('模型返回的分类格式不合要求，请检查模型后重试。' if exc.code == 'invalid_output'
            else '当前 dsh 接口未完成分类，请检查模型、连接或额度后重试。未切换接口。'))
    except FileNotFoundError:
        response = dict(ok=False, text='找不到已保存的会话或必要文件，请确认使用本机默认 v4 存储。')
    except Exception as exc:
        response = dict(ok=False, text=str(exc) if type(exc) is ValueError else '读取或处理未完成，请核对会话和本机目录。')
    print(json.dumps(response, ensure_ascii=False))
