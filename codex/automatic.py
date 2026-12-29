"""Project discovery. Only a matching Desktop header can start a session worker."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import plistlib
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parent))
import capture
from ingest import read,matches_rollout,desktop_session
import ledger
import service as s
import plugin_host

def members(base,project,*,invalid=None):
    for path in sorted((base/'threads').glob('*/settings.json')):
        if path.is_symlink() or path.parent.is_symlink():
            continue
        try:
            cfg=read(path,{})
            if not isinstance(cfg,dict):
                raise ValueError('会话设置无效')
        except (OSError,ValueError):
            if invalid is not None:
                invalid.append(path)
            continue
        sid=cfg.get('session_id')
        if (capture.valid(sid) and cfg.get('project')==str(project)
                and path.parent==capture.session_folder(project,sid)):
            yield path.parent,cfg


@contextmanager
def session(base,project,sid):
    # Single-threaded controller only. Keep the installer and rollback path identical.
    root=capture.session_folder(project,sid)
    if root.parent.parent!=base or root.is_symlink() or root.parent.is_symlink():
        raise ValueError('会话目录不匹配')
    label='local.olt.'+root.name
    changes=dict(PROJECT=project,PROJECT_ROOT=base,ROOT=root,THREAD=sid,SETTINGS=root/'settings.json',
                 LABEL=label,TARGET=s.DOMAIN+'/'+label,BIN=root/'app'/s.VERSION,
                 PLIST=s.job_path(label))
    previous={k:getattr(s,k) for k in changes}
    try:
        vars(s).update(changes)
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        with ledger._lock(root/'service.lock'):
            yield
    finally:
        vars(s).update(previous)


def policy(base,project,*,consent=False):
    legacy=read(base/'settings.json',{})
    if legacy.get('enabled'):
        raise SystemExit('旧项目级采集仍在运行')
    cfg=s.project_policy(read(base/'automatic.json',{}),project)
    if not cfg and consent:
        import inference
        cfg=dict(project=str(project),egress='redact',approved_egress='redact',
                 model=inference.DEFAULT_MODEL,effort=inference.DEFAULT_EFFORT,
                 sessions='~/.codex/sessions',pattern='*/*/*/rollout-*.jsonl',sources=['vscode'])
    if not cfg:
        raise SystemExit('项目尚未授权自动追踪')
    return dict(s.policy_fields(cfg),mode='auto' if s.OWNER else 'watcher')


def start(base,project,sid,since,grant):
    with session(base,project,sid):
        old=s.existing()
        if (s.ROOT/'manual-off.json').exists():
            return False
        cfg=read(s.SETTINGS,None)
        if cfg is not None:
            if cfg.get('session_id')!=sid or not s.authorized(cfg):
                raise ValueError('授权范围变化')
            if not cfg['enabled'] and not cfg.get('project_paused'):
                return False
            changed=False
            if cfg.get('model_scope')!='session':
                for field in ('model','effort'):
                    if field in grant and cfg.get(field)!=grant[field]:
                        cfg[field]=grant[field]
                        changed=True
            if cfg['enabled'] and old and s.active():
                if old!=s.BIN or changed:
                    s.deploy(SimpleNamespace(action='upgrade',consent=False),old,cfg)
                    s.ensure_document()
                return True
            # A project grant cannot backdate a later per-session consent.
            since=max(since,cfg.get('since',since))
        else:
            cfg=s.new_settings(grant)
        cfg=dict(cfg,enabled=True,since=since)
        cfg.pop('project_paused',None)
        s.deploy(SimpleNamespace(action='resume',consent=False),old,cfg)
        s.ensure_document()
        return True


def pause(base,project,sid):
    with session(base,project,sid):
        s.check_scope()
        cfg=read(s.SETTINGS,{})
        if cfg.get('project')!=str(project) or cfg.get('session_id')!=sid:
            raise ValueError('项目不匹配')
        if cfg['enabled'] or cfg.get('project_paused'):
            s.stop(None,dict(cfg,project_paused=True))


def discover(grant,since,seen):
    sessions=Path(grant['sessions']).expanduser()
    if not sessions.is_dir():
        raise FileNotFoundError('sessions')
    for path in sessions.glob(grant['pattern']):
        try:
            if path.is_symlink() or path in seen or path.stat().st_mtime<since:
                continue
            with path.open('rb') as stream:
                line=stream.readline()
            if not line.endswith(b'\n'):
                continue
            sid=desktop_session(json.loads(line),grant)
            if sid and (not grant.get('session_filename',True) or matches_rollout(path,sid)):
                yield path,sid
            else:
                seen.add(path)
        except (FileNotFoundError,ValueError,AttributeError):
            continue


def watch(base):
    os.umask(0o077)
    state=read(base/'automatic.json',{})
    project=Path(state['project'])
    if base!=capture.folder(project):
        raise SystemExit('项目目录不匹配')
    s.OWNER=state.get('plugin_owner')
    if s.LINUX:
        import fcntl
        lock=(base/'controller.lock').open('a')
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not state.get('enabled') or not plugin_host.enabled(state):
            return
        policy(base,project)
        capture.save(base/'automatic-health.json',dict(updated=time.time(),failed=0,version=s.VERSION,pid=os.getpid()))
    seen=set()
    while read(base/'automatic.json',{})==state and state['enabled']:
        if not plugin_host.enabled(state):
            with ledger._lock(base/'automatic.lock'):
                if state==read(base/'automatic.json',{}):
                    capture.save(base/'automatic.json',dict(state,enabled=False))
            return
        failures=0
        try:
            grant=policy(base,project)
            for path,sid in discover(grant,state['since'],seen):
                try:
                    with ledger._lock(base/'automatic.lock'):
                        if read(base/'automatic.json',{})!=state:
                            return
                        start(base,project,sid,state['since'],grant)
                        seen.add(path)
                except (Exception,SystemExit):
                    failures+=1
        except (Exception,SystemExit):
            failures+=1
        capture.save(base/'automatic-health.json',dict(updated=time.time(),failed=failures,version=s.VERSION,pid=os.getpid()))
        time.sleep(8 if not failures else 30)


def controller(base,enabled,*,previous=None):
    label='local.alog.project.'+base.name
    target=s.DOMAIN+'/'+label
    path=s.job_path(label)
    binary=base/'controller'/s.VERSION
    def spec(directory):
        return dict(s.plist(),Label=label,ProgramArguments=[sys.executable,'-I','-B',str(directory/'automatic.py'),str(base)],
                    StandardErrorPath=str(base/'automatic.err'))
    if path.is_symlink() or binary.is_symlink() or binary.parent.is_symlink():
        raise SystemExit('自动追踪路径异常')
    saved=None
    if path.exists():
        saved=plistlib.loads(path.read_bytes())
        if not any(saved==spec(d) for d in binary.parent.glob('*') if d.is_dir() and not d.is_symlink()):
            raise SystemExit('同名启动项不属于本项目')
    running=s.registered(target,base,controller=True)
    if running and not path.exists():
        raise SystemExit('已有同名服务')
    if enabled:
        files=(*s.FILES,'service.py','automatic.py')
        binary.parent.mkdir(mode=0o700,exist_ok=True)
        if not binary.exists():
            with tempfile.TemporaryDirectory(dir=binary.parent) as tmp:
                for name in files:
                    (Path(tmp)/name).write_bytes((s.HERE/name).read_bytes())
                os.rename(tmp,binary)
        if not all(not (binary/name).is_symlink() and (binary/name).read_bytes()==(s.HERE/name).read_bytes() for name in files):
            raise SystemExit('自动追踪版本冲突')
        if running and saved==spec(binary) and (not s.LINUX or previous==read(base/'automatic.json',{})):
            return
    job=s.linux_service.Job(base,controller=True) if s.LINUX else None
    if job:
        job.stop()
    elif running:
        s.launch('bootout',target)
    if not enabled:
        path.unlink(missing_ok=True)
        return

    def activate(config):
        path.parent.mkdir(parents=True,exist_ok=True)
        s.atomic_bytes(path,plistlib.dumps(config))
        if job:
            version=Path(config['ProgramArguments'][3]).parent.name
            s.await_heartbeat(base/'automatic-health.json',version,lambda:job.start(config),job.pid)
        else:
            s.launch('bootstrap',s.DOMAIN,str(path))

    try:
        activate(spec(binary))
    except BaseException:
        if job:
            job.stop()
            if saved is None:
                path.unlink(missing_ok=True)
            elif running and previous and previous.get('enabled'):
                capture.save(base/'automatic.json',previous)
                activate(saved)
            else:
                s.atomic_bytes(path,plistlib.dumps(saved))
        raise


def switch(enabled,*,consent=False,selection=None):
    base,project=s.PROJECT_ROOT,s.PROJECT
    base.mkdir(mode=0o700,parents=True,exist_ok=True)
    with ledger._lock(base/'automatic.lock'):
        path=base/'automatic.json'
        try:
            prev=read(path,{})
            if not isinstance(prev,dict):
                raise ValueError('项目开关配置异常')
        except ValueError:
            if enabled:
                raise
            prev={}
        grant=s.project_policy(prev,project)
        since=prev['since'] if enabled and prev.get('enabled') and grant else time.time()
        if enabled:
            grant=policy(base,project,consent=consent)
            if selection:
                grant.update(selection)
        state=dict(enabled=enabled,project=str(project),since=since,plugin_owner=s.OWNER)
        if grant:
            state['project_consent']=grant
        # Persist a cutoff before attempting controller or per-worker cleanup.
        # A subsequent explicit session start may cross this cutoff independently.
        if not enabled:
            state['paused_at']=since
        elif 'paused_at' in prev:
            state['paused_at']=prev['paused_at']
        if enabled and not plugin_host.enabled(state):
            raise SystemExit('插件未启用')
        capture.save(path,state)
        controller_failed=False
        try:
            controller(base,enabled,previous=prev)
        except (Exception,SystemExit):
            if enabled:
                capture.save(path,prev or dict(enabled=False,project=str(project)))
                raise
            controller_failed=True
        invalid=[]
        ids={cfg['session_id'] for _,cfg in members(base,project,invalid=invalid)}
        if enabled:
            ids.add(s.THREAD)
        current=False
        failed=len(invalid)
        for sid in sorted(ids):
            try:
                if enabled:
                    started=start(base,project,sid,since,grant)
                    if sid==s.THREAD:
                        current=started
                else:
                    pause(base,project,sid)
            except (Exception,SystemExit):
                failed+=1
        if failed or controller_failed:
            problems=[]
            if controller_failed:
                problems.append('项目已暂停，控制器未正常退出')
            if failed:
                problems.append(f'有 {failed} 个会话未完成切换')
            raise SystemExit('，'.join(problems)+'，请检查后重试')
        print('项目自动追踪已开启' if enabled else '项目追踪已暂停，历史记录保留')
        if enabled:
            print('本会话已开启' if current else '本会话单独关闭')


if __name__=='__main__':
    if s.LINUX:
        s.linux_service.wait_registration()
    watch(Path(sys.argv[1]))
