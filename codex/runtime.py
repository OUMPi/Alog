"""One background worker per enabled thread, on macOS or Linux."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
import inference
from inference import exclude
import plugin_host
import ledger
import memory
import panel
from threading import Thread
from capture import save,digest,session_folder,collecting
from ingest import consume,read,scan,matches_rollout

VERSION=(Path(__file__).parent/'VERSION').read_text().strip()


class AwaitReview(Exception):
    pass


def review(root,cfg,sid,data):
    # One private ticket per session. Never hold a worker or a ledger lock while waiting.
    path=root/'outbox'/(digest(sid)+'.json')
    prompt=inference.PROMPT
    payload=inference.prepare(data,redact=cfg['egress']=='redact')
    ticket=dict(model=cfg['model'],effort=cfg.get('effort',inference.DEFAULT_EFFORT),prompt=prompt,payload=payload)
    key=digest(sid,cfg['since'],ticket)
    prior=read(path,{})
    if prior.get('id')==key:
        if prior.get('action')=='skip':
            path.unlink()
            return None
        if prior.get('action')=='send' and all(prior.get(k)==v for k,v in ticket.items()):
            path.unlink()
            return data
        if prior.get('action')=='wait' and all(prior.get(k)==v for k,v in ticket.items()):
            raise AwaitReview()
    save(path,dict(ticket,id=key,action='wait'))
    raise AwaitReview()


def coverage(root,pending,now=None):
    now=time.time() if now is None else now
    totals=dict.fromkeys(('processed','hook','watcher','users','skipped','supplements','recovered'),0)
    records={p.stem:read(p,{}) for p in (root/'pairs').glob('*.json')}
    scans=[read(p,{}) for p in (root/'cursors').glob('*.json')]
    watch={}
    for scan_state in scans:
        sid=scan_state.get('session')
        if sid:
            watch[sid]=watch.get(sid,0)+scan_state.get('users',0)
    for rec in records.values():
        for k in totals:
            totals[k]+=rec.get(k,0)
    gap=sum(r.get('gap',0) for r in records.values())
    for sid,n in watch.items():
        if not pending.get(sid):
            gap+=max(0,n-records.get(sid,{}).get('users',0))
    # Historical counters diagnose coverage, never the live state of the panel.
    notice=None
    for sid,rec in records.items():
        issue=rec.get('last_issue',{})
        if (issue.get('at',0)<=now<rec.get('attention_until',0)
                and not rec.get('waiting_for') and not pending.get(sid)):
            notice=issue.get('reason')
    return dict(totals,notice=notice,gap=gap,source_gap=sum(r.get('source_gap',0) for r in records.values()),unknown=sum(r.get('unknown',0) for r in [*scans,*records.values()]),
                held=sum(1 for _ in (root/'held').glob('*/*.json')),
                last_success=max((r.get('last_success') or 0 for r in records.values()),default=0))


def _authorized(root,cfg,sid):
    current=read(root/'settings.json',{})
    if (not plugin_host.enabled(current) or current.get('session_id',sid)!=sid or cfg.get('session_id',sid)!=sid
        or not current.get('enabled') or not collecting(root,current)
        or any(current.get(key)!=cfg.get(key) for key in
               ('project','since','exclude','review_before_send','model','effort','mode')) or
        cfg['egress'] not in ('redact','allowed') or
        current.get('approved_egress')!=cfg['egress'] or current.get('egress')!=cfg['egress']):
        raise PermissionError('processing disabled')
    return current


@contextmanager
def _commit_guard(root,cfg,sid):
    # Never wait for shutdown while holding the per-session state lock.
    # A busy policy writer wins. The input remains pending for revalidation.
    paths=[root/'service.lock']
    if root.parent.name=='threads':
        paths.insert(0,root.parent.parent/'automatic.lock')
    with ExitStack() as stack:
        for path in paths:
            lock=stack.enter_context(path.open('a'))
            fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        _authorized(root,cfg,sid)
        yield


def classify_once(root,cfg,data,sid=None):
    current=_authorized(root,cfg,sid)
    data=exclude(data,current.get('exclude',[]))
    if current.get('review_before_send'):
        if review(root,cfg,sid,data) is None:
            return {'ops':[], 'skipped_review':True}
        _authorized(root,cfg,sid)
    metrics={}
    try:
        result=inference.infer(data,metrics=metrics,redact=cfg['egress']=='redact')
        try:
            _authorized(root,cfg,sid)
        except PermissionError:
            metrics['status']='discarded'
            raise
        return result
    finally:
        counts={k:v for k,v in {**metrics,**metrics.get('usage',{})}.items() if isinstance(v,(int,float))}
        counts.update(version=VERSION,schema_version=2,prompt_version=memory.prompt_version(inference.PROMPT),
                      model=cfg['model'],effort=metrics.get('effort',cfg.get('effort',inference.DEFAULT_EFFORT)),status=metrics.get('status','failed'),
                      redaction_version='redact-v1' if cfg['egress']=='redact' else 'allowed')
        try:
            with (root/'usage.jsonl').open('a') as f:
                f.write(json.dumps(counts)+'\n')
        except OSError:
            print('用量记录写入失败',file=sys.stderr)


def preview_server(root):
    # Keep an open session tab connected across upgrades. Authorization remains
    # bound to this root and port, and the server rotates its bearer key.
    try:
        previous=read(root/'health.json',{})
    except (ValueError,OSError):
        previous={}
    port=previous.get('preview_port') if isinstance(previous,dict) else None
    if type(port)==int and 1024<=port<=65535:
        try:
            return panel.make_server(root,port)
        except OSError:
            pass
    return panel.make_server(root,0)


def run(root):
    os.umask(0o077)
    lock=(root/'runtime.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    cfg=read(root/'settings.json',{})
    thread=cfg['session_id']
    if root!=session_folder(cfg['project'],thread):
        raise ValueError('会话目录与配置不一致')
    if not collecting(root,cfg):
        return
    os.environ[inference.MODEL_ENV]=cfg['model']
    os.environ[inference.EFFORT_ENV]=cfg.get('effort',inference.DEFAULT_EFFORT)
    os.environ['OLT_REDACTION_VERSION']='redact-v1' if cfg['egress']=='redact' else cfg['egress']
    os.environ['OLT_CHILD']='1'
    ledger.rebuild(root)
    # A failed preview must never stop recording.
    port=None
    try:
        server=preview_server(root)
        Thread(target=server.serve_forever,daemon=True).start()
        port=server.server_port
    except OSError:
        print('预览不可用，文档仍正常保存',file=sys.stderr)
    jobs={}
    failed={}
    retry_at={}
    attempts={}
    cache={}
    errors=set()
    sessions=Path(cfg['sessions']).expanduser()
    pattern=cfg['pattern']
    if pattern=='*/*/*/rollout-*.jsonl' and cfg.get('session_filename',True):
        pattern=f'*/*/*/rollout-*-{thread}*.jsonl'
    pool=ThreadPoolExecutor(max_workers=1)
    def process(sid):
        return consume(root,sid,lambda data:classify_once(root,cfg,data,sid),
                       commit_guard=lambda:_commit_guard(root,cfg,sid))
    waiting=set()
    idle=0
    paused=cfg['egress']=='local-only' or cfg.get('approved_egress')!=cfg['egress']
    while True:
        current=read(root/'settings.json',{})
        if (not current.get('enabled') or not collecting(root,current)
                or any(current.get(k)!=cfg.get(k) for k in ('session_id','project','since','mode','plugin_owner'))):
            return
        if not plugin_host.enabled(cfg):
            # A native uninstall must also stop file-based fallback.
            with ledger._lock(root/'service.lock'):
                current=read(root/'settings.json',{})
                if current==cfg and not plugin_host.enabled(current):
                    save(root/'settings.json',dict(cfg,enabled=False,plugin_paused=True))
                    panel.revoke(root)
            return
        if cfg['mode']!='hook':
            if not sessions.is_dir():
                errors.add('sessions')
            else:
                errors.discard('sessions')
            for path in sessions.glob(pattern):
                if cfg.get('session_filename',True) and not matches_rollout(path,thread):
                    continue
                try:
                    st=path.stat()
                    sig=(st.st_size,st.st_mtime_ns)
                    if st.st_mtime<cfg['since'] or cache.get(path)==sig:
                        continue
                    scan(path,root,cfg)
                    cache[path]=sig
                    errors.discard(path)
                except FileNotFoundError:
                    continue
                except Exception:
                    errors.add(path)
        for sid,job in list(jobs.items()):
            if job.done():
                del jobs[sid]
                err=job.exception()
                if isinstance(err,AwaitReview):
                    waiting.add(sid)
                    continue
                if err:
                    code=getattr(err,'code',type(err).__name__)
                    failed[sid]=code
                    attempts[sid]=attempts.get(sid,0)+1
                    if code in ('cli_failed','timeout','cli_start') and attempts[sid] <= 2:
                        retry_at[sid]=time.time()+30*attempts[sid]
                else:
                    attempts.pop(sid,None)
        for sid,stamp in list(retry_at.items()):
            if time.time()>=stamp:
                failed.pop(sid,None)
                del retry_at[sid]
        queued=0
        pending={}
        for folder in (root/'incoming').glob('*'):
            if folder.name!=thread:
                errors.add('foreign inbox')
                continue
            count=sum(1 for _ in folder.glob('*.json'))
            queued+=count
            pending[folder.name]=count
            if folder.name in waiting:
                if read(root/'outbox'/(digest(folder.name)+'.json'),{}).get('action')=='wait':
                    continue
                waiting.remove(folder.name)
            if count and not paused and folder.name not in jobs and folder.name not in failed:
                jobs[folder.name]=pool.submit(process,folder.name)
        totals=coverage(root,pending)
        msg='等待本会话的新消息'
        if totals['hook'] or totals['watcher']:
            msg=f"Hook {totals['hook']} · 日志 {totals['watcher']} · 跳过 {totals['skipped']}"
        if totals['notice']:
            msg='最近一条消息未能可靠配对'
        if errors:
            msg='暂时无法正常采集本机会话'
        if failed:
            msg='待恢复：'+','.join(sorted(set(failed.values())))+'，处理后重新启动'
        if retry_at:
            msg='等待有限重试 · '+','.join(sorted(set(failed.values())))
        if paused:
            msg='外发未启用，排队事件不会自动提交'
        save(root/'health.json',dict(totals,pid=os.getpid(),preview_port=port,mode=cfg['mode'],model=cfg['model'],effort=os.environ[inference.EFFORT_ENV],version=VERSION,review=len(waiting),queued=queued,failed=len(failed)+len(errors)+int(paused),
             retrying=bool(retry_at) and not errors and not paused,
             message=msg,updated=datetime.now().astimezone().isoformat(timespec='seconds')))
        idle=0 if jobs or (queued and not paused and not failed and not waiting) else min(3,idle+1)
        time.sleep(2+idle*2)

if __name__=='__main__':
    if sys.platform=='linux':
        from linux_service import wait_registration
        wait_registration()
    run(Path(sys.argv[1]))
