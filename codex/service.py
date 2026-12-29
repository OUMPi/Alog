"""Session-scoped installer. Only this installation's files are managed."""
import argparse
import fcntl
import re
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time

if __name__=='__main__':
    # The project controller binds the installer to one session at a time.
    sys.modules['service']=sys.modules[__name__]
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from capture import folder,save,EVENTS,session_folder,valid,restricted_client
import plugin_host
from plugin_host import MARKETNAME,MARKET
VERSION=(HERE/'VERSION').read_text().strip()
if not re.fullmatch(r'\d+\.\d+\.\d+',VERSION):
    raise ValueError('版本格式无效')
# The plugin and its session worker ship together.
BUNDLE_VERSION=VERSION
FILES=('VERSION','LICENSE.md','plugin_host.py','memory.py','capture.py','commands.py','model_picker.py','project_menu.py','boundaries.py','ingest.py','runtime.py','linux_service.py','ledger.py','evidence.py','inference.py','panel.py','panel.html')
OWNER=plugin_host.binding(HERE)
PROJECT=Path.cwd().resolve() if (HERE/'plugin.json').is_file() else HERE.parent
PROJECT_ROOT=folder(PROJECT)
THREAD=os.getenv('CODEX_THREAD_ID') or os.getenv('CODEX_SESSION_ID')
# Tooling and plugin packaging may run outside Desktop. Never choose another live session.
ROOT=session_folder(PROJECT,THREAD) if valid(THREAD) else PROJECT_ROOT/'threads'/'unbound'
LABEL='local.olt.'+ROOT.name
LINUX=sys.platform=='linux'
import linux_service

def job_path(label):
    directory=linux_service.directory() if LINUX else Path.home()/'Library/LaunchAgents'
    return directory/(label+'.plist')

PLIST=job_path(LABEL)
DOMAIN='gui/'+str(os.getuid())
TARGET=DOMAIN+'/'+LABEL
BIN=ROOT/'app'/VERSION
SETTINGS=ROOT/'settings.json'
CLI=shutil.which('codex') or '/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex'

def build_market(market,name,*,models=None):
    return plugin_host.build(market,name,HERE,VERSION,FILES,models=models)


def plist(directory=None):
    paths=[str(Path(CLI).parent),str(Path(sys.executable).parent),'/usr/bin','/bin','/usr/sbin','/sbin']
    return dict(Label=LABEL,ProgramArguments=[sys.executable,'-I','-B',str((directory or BIN)/'runtime.py'),str(ROOT)],
        EnvironmentVariables={'PATH':':'.join(paths)},RunAtLoad=True,KeepAlive={'SuccessfulExit':False},
        StandardErrorPath=str(ROOT/'runtime.err'),ThrottleInterval=60,Umask=63)

def launch(*args):
    if LINUX:
        job=linux_service.Job(ROOT)
        if args==('bootout',TARGET):
            return job.stop()
        if args==('bootstrap',DOMAIN,str(PLIST)):
            directory=existing()
            if not directory:
                raise SystemExit('会话启动配置缺失')
            return job.start(plist(directory))
        if args==('kickstart','-k',TARGET):
            directory=existing()
            if directory!=BIN:
                raise SystemExit('请先升级本会话')
            job.stop()
            try:
                start_worker()
            except BaseException:
                job.stop()
                raise
            return
        raise ValueError('未知后台操作')
    if sys.platform!='darwin':
        raise SystemExit('此系统尚不支持后台服务')
    return launch_mac(*args)


def launch_mac(*args):
    # launchd can briefly retain the old label after bootout has returned.
    for delay in (0, .25, .5, 1):
        if delay:
            time.sleep(delay)
        proc=subprocess.run(['/bin/launchctl',*args],capture_output=True)
        if proc.returncode==0:
            return
        if args[0]!='bootstrap' or proc.returncode!=5 or active():
            break
    proc.check_returncode()

def registered(target,root,*,controller=False):
    if LINUX:
        return linux_service.Job(root,controller=controller).active()
    return (sys.platform=='darwin' and
        subprocess.run(['/bin/launchctl','print',target],capture_output=True).returncode==0)


def active():
    return registered(TARGET,ROOT)

def status():
    print('本会话数据目录',ROOT)
    if not SETTINGS.exists():
        print('本会话未开启')
        return
    cfg=json.loads(SETTINGS.read_bytes())
    if (ROOT/'Alog.md').is_file():
        print('会话文档',ROOT/'Alog.md')
    elif (ROOT/'YLog.md').is_file():
        print('会话文档',ROOT/'YLog.md')
    if (ROOT/'Alog.pending.md').is_file():
        print('待合并更新',ROOT/'Alog.pending.md')
    running=active()
    print('后台已注册' if running else '后台未运行','· 模式',cfg['mode'],'· 外发',cfg['egress'])
    if not cfg['enabled'] or not running:
        print('采集已停用' if not cfg['enabled'] else '未接收到后台运行状态')
        return
    health=ROOT/'health.json'
    if health.exists():
        h=json.loads(health.read_bytes())
        print('上次心跳', {k:h.get(k) for k in ('version','model','effort','updated','queued','failed','gap','unknown','held','source_gap','last_success','review')})
        if time.time()-health.stat().st_mtime>15:
            print('心跳已过期，请检查后台状态')

def check_scope():
    if SETTINGS.is_symlink() or ROOT.is_symlink() or ROOT.parent.is_symlink() or PROJECT_ROOT.is_symlink():
        raise SystemExit('会话数据路径异常，未修改')


def existing():
    check_scope()
    if PLIST.is_symlink() or (ROOT/'app').is_symlink():
        raise SystemExit('配置路径异常，未修改')
    if not PLIST.exists():
        return None
    try:
        raw=plistlib.loads(PLIST.read_bytes())
    except (OSError,ValueError,plistlib.InvalidFileException):
        raise SystemExit('启动配置无法读取，未修改') from None
    for directory in (BIN,*(ROOT/'app').glob('*')):
        if (re.fullmatch(r'\d+\.\d+\.\d+',directory.name) and not directory.is_symlink()
            and raw==plist(directory)):
            return directory
    raise SystemExit('现有启动配置不同，未修改')

def atomic_bytes(path,body):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)

def wait_for_queue():
    # The on command itself may be the last message still being processed.
    hp=ROOT/'health.json'
    for attempt in range(61):
        h=json.loads(hp.read_bytes()) if hp.exists() else {}
        if not h.get('queued') and not any((ROOT/'incoming'/THREAD).glob('*.json')):
            return
        if attempt==60 or h.get('failed') or h.get('review') or not active():
            break
        time.sleep(.5)
    raise SystemExit('本会话仍有待处理事件，保留原后台。请检查 service.py status。')


def ensure_document():
    # Repair a missing view without sending data to the model or changing the journal.
    path=ROOT/'Alog.md'
    if not path.exists():
        import ledger
        ledger.rebuild(ROOT)
    if not path.is_file() or path.is_symlink():
        raise SystemExit('会话文档路径异常，请检查本会话数据目录')


def await_heartbeat(path,version,launch_job,worker_pid=None):
    # The worker atomically replaces its heartbeat. Keep the old inode open:
    # mtime can lag the system clock or stay equal across two rapid restarts.
    previous=path.open('rb') if path.is_file() else None
    try:
        launch_job()
        for _ in range(60):
            pid=worker_pid() if worker_pid else None
            if worker_pid and not pid:
                break
            if path.is_file() and (not previous or not os.path.samestat(path.stat(),os.fstat(previous.fileno()))):
                row=json.loads(path.read_bytes())
                if row.get('version')==version and (not pid or row.get('pid')==pid):
                    return
            time.sleep(.2)
        raise SystemExit('后台未就绪，请检查数据目录中的账本、错误日志和权限后重试')
    finally:
        if previous:
            previous.close()


def start_worker(version=VERSION):
    await_heartbeat(ROOT/'health.json',version,lambda:launch('bootstrap',DOMAIN,str(PLIST)),
                    linux_service.Job(ROOT).pid if LINUX else None)


def deploy(args,old,cfg):
    import inference
    if cfg is None:
        if args.action!='install' or not args.consent:
            raise SystemExit('首次启用需核对项目和外发范围，参阅 README 的 install --consent')
        cfg=dict(project=str(PROJECT),session_id=THREAD,mode=args.mode,enabled=True,
            since=time.time(),review_before_send=getattr(args,'review',False),egress='redact',model=inference.DEFAULT_MODEL,sessions='~/.codex/sessions',
            pattern='*/*/*/rollout-*.jsonl',sources=['vscode'],
            items=dict(UserMessage='user',AgentMessage='assistant'))
    elif not cfg['enabled']:
        if args.action not in ('resume','install'):
            raise SystemExit('当前已停用，请用 resume 主动恢复')
        cfg=dict(cfg,enabled=True,since=time.time())
    if getattr(args,'selection',None):
        cfg=dict(cfg,**args.selection,model_scope='session')
    if cfg.get('session_id')!=THREAD:
        raise SystemExit('会话不匹配')
    if cfg['egress'] not in ('redact','allowed','local-only'):
        raise SystemExit('未知外发策略')
    # An old installation has already been authorised for this exact project.
    if cfg.get('approved_egress','redact')!=cfg['egress']:
        if cfg['egress']!='local-only' and not args.consent:
            raise SystemExit('外发策略变化，需重新授权')
        cfg=dict(cfg,since=time.time())
    if OWNER:
        cfg=dict(cfg,plugin_owner=OWNER,mode='auto' if args.action!='install' else args.mode)
    if not plugin_host.enabled(cfg):
        raise SystemExit('Alog 插件未启用或安装不完整')
    cfg.pop('plugin_paused',None)
    cfg.pop('port',None)
    cfg=dict(cfg,approved_egress=cfg['egress'],effort=cfg.get('effort',inference.DEFAULT_EFFORT))
    if old and old!=BIN:
        if tuple(map(int,old.name.split('.'))) >= tuple(map(int,VERSION.split('.'))):
            raise SystemExit('已安装的后台版本更新，拒绝降级')
        if args.action not in ('resume','upgrade'):
            raise SystemExit('已安装旧版，请使用 @Alog 升级本会话')
    if BIN.is_symlink() or (BIN.exists() and not all(
        (BIN/n).is_file() and not (BIN/n).is_symlink() and
        (BIN/n).read_bytes()==(HERE/n).read_bytes() for n in FILES)):
        raise SystemExit('同版本文件不同，拒绝覆盖')
    running=active()
    if running and not old:
        raise SystemExit('已有同名启动服务，未修改')
    previous=SETTINGS.read_bytes() if SETTINGS.exists() else None
    prevplist=PLIST.read_bytes() if old else None
    if running and old==BIN and cfg==json.loads(previous or b'{}'):
        hp=ROOT/'health.json'
        if not hp.exists() or time.time()-hp.stat().st_mtime>15:
            raise SystemExit('启动项存在但无新心跳，请用 doctor.py 检查')
        return
    prior=json.loads(previous or b'{}')
    changed=any(prior.get(k)!=cfg.get(k) for k in ('model','effort'))
    if running and (old!=BIN or changed) and prior.get('enabled'):
        wait_for_queue()
    BIN.parent.mkdir(parents=True,exist_ok=True)
    if not BIN.exists():
        with tempfile.TemporaryDirectory(dir=BIN.parent) as stage:
            for name in FILES:
                shutil.copyfile(HERE/name,Path(stage)/name)
                if name.endswith('.py'):
                    compile((Path(stage)/name).read_bytes(),name,'exec')
            os.rename(stage,BIN)
    PLIST.parent.mkdir(exist_ok=True,parents=True)
    if running:
        launch('bootout',TARGET)
        for _ in range(40):
            if not active():
                break
            time.sleep(.1)
    try:
        save(SETTINGS,cfg)
        atomic_bytes(PLIST,plistlib.dumps(plist()))
        start_worker()
    except BaseException:
        if LINUX or active():
            launch('bootout',TARGET)
        for path,body in ((SETTINGS,previous),(PLIST,prevplist)):
            if body is None:
                path.unlink(missing_ok=True)
            else:
                atomic_bytes(path,body)
        if running:
            if LINUX:
                start_worker(old.name)
            else:
                launch('bootstrap',DOMAIN,str(PLIST))
        raise

def manage_records(action,cfg,destination,confirm):
    # Keep settings, installed code, trust, and Codex's own transcripts out of this operation.
    if cfg['enabled'] or active():
        raise SystemExit('请先运行 remove 停止采集，再管理本会话记录')
    records={'YLog.md','YLog.pending.md','.ylog-base','Alog.md','Alog.pending.md','.alog-base','ledger.jsonl','project-review.json','review.json','state','tracks.json','summary.json',
             'pros.md','cons.md','decisions.md','mistakes.md','parked.md','summary.md','usage.jsonl',
             'pairs','cursors','incoming','held','outbox','health.json','runtime.err'}
    if action=='clear-held':
        records={'held'}
    paths=[ROOT/n for n in sorted(records) if (ROOT/n).exists()]
    if any(p.is_symlink() or (p.is_dir() and any(q.is_symlink() for q in p.rglob('*'))) for p in paths):
        raise SystemExit('记录目录含符号链接，已停止')
    if action=='export':
        if not destination:
            raise SystemExit('请用 --destination 指定新的本机私有目录')
        dst=Path(destination).expanduser().resolve()
        if dst==ROOT or ROOT in dst.parents:
            raise SystemExit('请选择数据目录外的新位置')
        dst.mkdir(mode=0o700)
        for p in paths:
            if p.is_dir():
                shutil.copytree(p,dst/p.name)
            else:
                shutil.copyfile(p,dst/p.name)
        print('已导出本会话记录，包含原文片段，请妥善保管')
        return
    if confirm!=ROOT.name:
        raise SystemExit('确认范围后用 --confirm 加 status 显示的数据目录末段')
    for p in paths:
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
    print('已清除指定记录。历史备份、独立导出及 Codex 原始会话未改动。')


def policy_fields(cfg):
    keys=('project','approved_egress','egress','mode','model','effort','sessions','pattern','sources',
          'items','review_before_send','exclude','session_filename')
    return {k:cfg[k] for k in keys if k in cfg}


def authorized(cfg):
    return (cfg.get('project')==str(PROJECT) and cfg.get('egress') in ('redact','allowed','local-only')
            and cfg.get('approved_egress')==cfg.get('egress'))


def project_policy(state,project):
    # A legacy session-consent.json does not identify the consent scope.
    # Only the explicit project command can populate project_consent.
    if not isinstance(state,dict) or state.get('project')!=str(project):
        return {}
    policy=state.get('project_consent')
    if (not isinstance(policy,dict) or policy.get('project')!=str(project)
            or policy.get('egress') not in ('redact','allowed')
            or policy.get('approved_egress')!=policy.get('egress')):
        return {}
    return policy_fields(policy)


def new_settings(policy):
    if not authorized(policy):
        raise SystemExit('授权范围不匹配')
    return dict(policy_fields(policy),session_id=THREAD,enabled=True,since=time.time())


def import_history(source,dest,sid):
    # Only the matching thread's events and verified local edits may cross the boundary.
    if not valid(sid) or dest==source:
        raise ValueError('无效迁移目标')
    if any((dest/name).exists() for name in ('ledger.jsonl','review.json','project-review.json')):
        raise SystemExit('目标已有记录，拒绝覆盖')
    path=source/'ledger.jsonl'
    raw=path.read_bytes() if path.exists() else b''
    if raw and not raw.endswith(b'\n'):
        raise SystemExit('旧账本末尾不完整，未导入')
    def belongs(value):
        if isinstance(value,dict):
            return value.get('session',sid)==sid and all(belongs(v) for v in value.values())
        if isinstance(value,list):
            return all(belongs(v) for v in value)
        return True
    rows=[r for r in map(json.loads,raw.splitlines()) if r['session']==sid]
    if not belongs(rows):
        raise SystemExit('记录含跨会话引用，未导入')
    notes={}
    for name in ('review.json','project-review.json'):
        if not (source/name).exists():
            continue
        data=json.loads((source/name).read_bytes())
        entries=data if isinstance(data,list) else data.get('entries',[])
        selected=[e for e in entries if e.get('session')==sid and belongs(e)]
        if name=='review.json':
            notes[name]=selected
        else:
            # Preserve the old introduction only if the entire reviewed scope is local.
            refs=data.get('refs',[])
            safe=bool(refs) and all(r.get('session')==sid for r in refs) and len(selected)==len(entries)
            notes[name]=dict(entries=selected,overview=data.get('overview','') if safe else '',
                             refs=refs if safe else [])
    dest.mkdir(mode=0o700,parents=True,exist_ok=True)
    for name,value in notes.items():
        save(dest/name,value)
    atomic_bytes(dest/'ledger.jsonl',b''.join(json.dumps(r,ensure_ascii=False).encode()+b'\n' for r in rows))
    print('已导入本会话事件',len(rows))


def view_url():
    import panel
    cfg=json.loads(SETTINGS.read_bytes())
    hp=ROOT/'health.json'
    h=json.loads(hp.read_bytes()) if hp.exists() else {}
    port=h.get('preview_port')
    if (cfg.get('session_id')!=THREAD or cfg.get('project')!=str(PROJECT)
        or not cfg.get('enabled') or not active() or existing()!=BIN
        or h.get('version')!=VERSION or type(port)!=int or not 1024<=port<=65535
        or time.time()-hp.stat().st_mtime>15):
        raise SystemExit('会话预览未就绪')
    return panel.launch_url(ROOT,port)


def stop(old,cfg):
    # A broken launch specification must not keep consent effective.
    check_scope()
    if cfg.get('project')!=str(PROJECT) or cfg.get('session_id')!=THREAD:
        raise SystemExit('会话范围不匹配')
    save(SETTINGS,dict(cfg,enabled=False))
    try:
        if old or existing():
            if LINUX or active():
                launch('bootout',TARGET)
            PLIST.unlink()
        elif active():
            raise SystemExit('缺少启动配置')
    except (OSError,SystemExit,subprocess.CalledProcessError) as exc:
        raise SystemExit('会话已停用，启动项未清理完成，请核对原安装环境和进程登记。'+str(exc)) from None
    finally:
        import panel
        panel.revoke(ROOT)
        for ticket in (ROOT/'outbox').glob('*.json'):
            ticket.unlink(missing_ok=True)


def remove():
    import ledger
    check_scope()
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    with ledger._lock(ROOT/'service.lock'):
        if not SETTINGS.exists():
            save(ROOT/'manual-off.json',dict(disabled=True))
            print('本会话已单独关闭')
            return
        cfg=json.loads(SETTINGS.read_bytes())
        cfg.pop('project_paused',None)
        stop(None,cfg)
        print('本会话后台已停用，保留历史。原侧栏断开后会隐藏内容，可用 @Alog show 查看历史。')


def rebuild_session():
    """Refresh local projections only. Never grant permission or touch another thread."""
    import ledger
    check_scope()
    journal = ROOT/'ledger.jsonl'
    if not journal.is_file():
        return
    if any((ROOT/name).is_symlink() for name in (
            'ledger.jsonl','state','review.json','project-review.json','Alog.md','.alog-base',
            '.projection.lock','.ledger.lock','service.lock')):
        raise SystemExit('本会话记录路径异常，未刷新')
    with ledger._lock(ROOT/'service.lock'):
        check_scope()
        try:
            cfg = json.loads(SETTINGS.read_bytes())
            if cfg.get('project') != str(PROJECT) or cfg.get('session_id') != THREAD:
                raise ValueError
            ledger.rebuild(ROOT)
        except (KeyError,TypeError,AttributeError,OSError,ValueError) as exc:
            raise SystemExit('会话摘要刷新失败，请核对本会话配置与记录。') from exc
    print('已从本会话记录刷新摘要，未调用模型')


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['migrate','show','sum','show-view','on','off','view','project','project-view','install','upgrade','resume','plugin','sync-models','status','restart','remove','unplugin','preview','export','clear-held','clear-records'])
    parser.add_argument('operation',nargs='?',choices=['on','off','show','sum'])
    parser.add_argument('--import-history',action='store_true',help='首次恢复时仅导入本会话旧账本')
    parser.add_argument('--review',action='store_true',help='新安装时逐条核对模型输入')
    parser.add_argument('--destination')
    parser.add_argument('--confirm')
    parser.add_argument('--mode',choices=['auto','hook','watcher'],default='auto')
    parser.add_argument('--consent',action='store_true',help='授权当前会话使用 Codex 处理片段。仅 project on 授权整个项目')
    parser.add_argument('--model')
    parser.add_argument('--effort')
    a=parser.parse_args()
    a.selection=None
    if a.model is not None or a.effort is not None:
        if a.action not in ('install','on','resume') and (a.action,a.operation)!=('project','on'):
            parser.error('只能在开启 Alog 时选择模型')
        import model_picker
        try:
            a.selection=model_picker.validate(a.model,a.effort)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    a.action={'on':'resume','off':'remove'}.get(a.action,a.action)
    if a.action not in ('plugin','sync-models','unplugin','preview') and not valid(THREAD):
        raise SystemExit('缺少 Codex 会话标识，请在目标会话中使用 @Alog。')
    if a.import_history and (a.action!='resume' or SETTINGS.exists()):
        raise SystemExit('仅限尚无本会话配置时用 resume --import-history')
    if (a.action=='project') != bool(a.operation):
        parser.error('项目指令需要 on、off、show 或 sum')
    if a.action=='remove':
        return remove()
    if a.action!='unplugin' and not (a.action=='project' and a.operation=='off') and restricted_client(CLI):
        raise SystemExit('不支持此客户端')
    if a.action=='project' and a.operation in ('on','off'):
        import automatic
        return automatic.switch(a.operation=='on',consent=a.consent,selection=a.selection)
    if a.action in ('show','sum','show-view','project','project-view'):
        import project
        whole=a.action.startswith('project')
        root=PROJECT_ROOT/'project' if whole else ROOT
        if a.action in ('show-view','project-view'):
            if sys.stdout.isatty():
                raise SystemExit('请使用 @Alog show 或 @alogproj show')
            if not whole and SETTINGS.is_file() and existing()==BIN and active():
                print(view_url())
            else:
                print(project.preview(root))
        elif a.action=='sum':
            rebuild_session()
            project.report(PROJECT_ROOT,PROJECT,ROOT,False)
        elif a.operation=='sum':
            try:
                project.build(PROJECT_ROOT,PROJECT)
            except (KeyError,TypeError,AttributeError,OSError,json.JSONDecodeError) as exc:
                raise SystemExit('项目摘要生成失败，请检查本机摘要文件与权限。'+type(exc).__name__) from None
            except (ValueError,project.ai.InferenceError) as exc:
                raise SystemExit(str(exc)) from None
        else:
            project.report(PROJECT_ROOT,PROJECT,root,whole)
        return
    if a.action=='status':
        return status()
    if a.action=='preview':
        import inference
        print('项目',PROJECT,'· 仅以下合成样例，启用后还会附带本会话相关摘要和未决事项')
        print(json.dumps(inference.prepare(dict(open_items=[],assistant='建议采用文件锁。',user='采用文件锁。联系 demo@example.com'),redact=True),ensure_ascii=False))
        return
    if a.action=='plugin':
        plugin_host.install(CLI,build_market)
        return
    if a.action=='sync-models':
        count=plugin_host.sync_models(HERE)
        if count is None:
            raise SystemExit('模型目录或本机安装不可用，未同步')
        print('已同步模型入口，变更',count)
        return
    if a.action=='unplugin':
        return plugin_host.uninstall(sys.modules[__name__])
    if a.action=='migrate':
        return plugin_host.migrate(sys.modules[__name__])
    existing()
    if not SETTINGS.exists() and a.action not in ('resume','install'):
        raise SystemExit('本会话尚未开启')
    if not SETTINGS.exists() and a.action=='install' and not a.consent:
        raise SystemExit('未安装或未授权。先运行 preview 核对范围，再用 install --consent')
    legacy=PROJECT_ROOT/'settings.json'
    template=json.loads(legacy.read_bytes()) if legacy.exists() else {}
    if template.get('enabled'):
        raise SystemExit('旧项目级采集仍在运行，请先停用旧版')
    policy={}
    if not SETTINGS.exists() and a.action=='resume':
        path=PROJECT_ROOT/'automatic.json'
        if path.is_file() and not path.is_symlink():
            policy=project_policy(json.loads(path.read_bytes()),PROJECT)
        if not policy:
            raise SystemExit('本会话尚未授权，请在目标会话查看安装说明')
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (ROOT/'service.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        old=existing()
        cfg=json.loads(SETTINGS.read_bytes()) if SETTINGS.exists() else None
        if cfg and (cfg['project']!=str(PROJECT) or cfg.get('session_id')!=THREAD):
            raise SystemExit('项目不匹配')
        if a.action=='view':
            if sys.stdout.isatty():
                raise SystemExit('请在 Codex 会话内使用 @Alog show 查看')
            print(view_url())
            return
        if a.action in ('install','upgrade','resume'):
            if cfg is None and a.action=='resume':
                cfg=new_settings(policy)
            if a.import_history:
                import_history(PROJECT_ROOT,ROOT,THREAD)
            if cfg and a.action in ('install','resume'):
                cfg.pop('project_paused',None)
            deploy(a,old,cfg)
            (ROOT/'manual-off.json').unlink(missing_ok=True)
            ensure_document()
        elif a.action in ('export','clear-held','clear-records'):
            return manage_records(a.action,cfg,a.destination,a.confirm)
        elif a.action=='restart':
            if not old or not cfg['enabled']:
                raise SystemExit('服务未启动')
            launch('kickstart','-k',TARGET)
    status()

if __name__=='__main__':
    main()
