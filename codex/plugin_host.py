"""Local Codex marketplace and lifecycle for Alog. No consent or trust changes."""
from contextlib import contextmanager
import fcntl
import json
import threading
import time
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib

from capture import EVENTS,save,restricted_client
import model_picker
import project_menu as menu

MARKETNAME='alog-local'
PLUGIN_ID='alog@'+MARKETNAME
MARKET=Path.home()/'.open-loop-tracker'/'marketplaces'/MARKETNAME


INDEX = '.agents/plugins/marketplace.json'
MANAGED = MARKET.parent/'alog-local.menus.json'


def build(market,name,here,version,files,*,models=None):
    plugin=market/'plugins'/'alog'
    manifest={'$schema':'https://agent-plugins.org/schemas/1.0.0/plugin.schema.json',
              'name':'alog','version':version,'description':'会话用 @alog，项目用 @alogproj。根入口按 Tab 选命令，模型行按 Tab 选强度。',
              'extensions':{'com.openai':{'hooks':'./hooks/hooks.json','interface':dict(displayName='Alog', logo='./alog.svg', composerIcon='./alog.svg',
                  shortDescription='Tab 选会话命令 show、sum、off。模型行单独发送强度即授权开启。',
                  defaultPrompt=['@alog','@alogproj'])}}}
    save(plugin/'plugin.json',manifest)
    save(plugin/'mcp.json',{'$schema':'https://agent-plugins.org/schemas/1.0.0/mcp.schema.json',
        'mcpServers':{'alog':dict(type='stdio',command='python3',
            args=['-I','-B','${PLUGIN_ROOT}/control.py'])}})
    command='python3 -I -B "${PLUGIN_ROOT}/capture.py"'
    save(plugin/'hooks/hooks.json',dict(hooks={event:[dict(hooks=[dict(
        type='command',command=command,timeout=1 if event in ('SessionEnd','Interrupt') else 5,
        **({'async':True} if event=='SessionStart' else {}))])] for event in EVENTS}))
    for path in (*files,'alog.svg','service.py','automatic.py','project.py','doctor.py','control.py','dsh.py','README.md'):
        target=plugin/path
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(here/path,target)
    shutil.copyfile(here/'LICENSE.md',market/'LICENSE.md')
    # The session root uses the control server above. The project root is
    # permanently read-only and is never added or removed by model sync.
    build_menu(market,here,version,'alogproj',menu.display_name('alogproj'),menu.notice('alogproj'))
    build_menus(market,name,here,version,menu.entries(models))
    return plugin


def build_menu(market,here,version,entry,display,detail):
    directory = market/'plugins'/entry
    save(directory/'plugin.json', {
        '$schema':'https://agent-plugins.org/schemas/1.0.0/plugin.schema.json',
        'name':entry, 'version':version, 'description':display+' · '+detail,
        'extensions':{'com.openai':{'interface':dict(displayName=display,shortDescription=detail,
                logo='./alog.svg',composerIcon='./alog.svg')}}})
    save(directory/'mcp.json', {'$schema':'https://agent-plugins.org/schemas/1.0.0/mcp.schema.json',
         'mcpServers':{entry:dict(type='stdio',command='python3',
                    args=['-I','-B','${PLUGIN_ROOT}/project_menu.py',entry])}})
    for part in ('alog.svg','project_menu.py','VERSION','LICENSE.md','model_picker.py','capture.py','boundaries.py',
                 'inference.py','memory.py','evidence.py'):
        shutil.copyfile(here/part,directory/part)


def build_menus(market,name,here,version,entries):
    for entry, (model, title) in entries.items():
        default = model == model_picker.DEFAULT
        display = menu.display_name(entry) + ' · ' + title
        detail = ('默认 · ' if default else '') + 'Tab 选思考强度。' + menu.notice(entry)
        build_menu(market,here,version,entry,display,detail)
    save(market/INDEX,dict(name=name,interface=dict(displayName='Alog · 本地'),
        plugins=[dict(name=key,source=dict(source='local',path='./plugins/'+key),category='Productivity',
                      policy=dict(installation='AVAILABLE',authentication='ON_INSTALL'))
                 for key in (*menu.ROOTS,*entries)]))


def binding(here):
    # Only actual plugin cache entries have a lifecycle managed by Codex.
    if not (here/'plugin.json').is_file():
        return None
    if here.parent.name!='alog' or here.parents[2].name!='cache' or here.parents[3].name!='plugins':
        return None
    return dict(home=str(here.parents[4]),id='alog@'+here.parents[1].name,root=str(here))


def enabled(cfg):
    owner=cfg.get('plugin_owner')
    if not owner:
        return True
    try:
        root=Path(owner['root'])
        if binding(root)!=owner:
            return False
        user=Path(owner['home'])/'config.toml'
        local=Path(cfg['project'])/'.codex'/'config.toml'
        with user.open('rb') as f:
            default=tomllib.load(f).get('plugins',{}).get(owner['id'],{}).get('enabled')
        if default is not True:
            return False
        if local.is_file():
            with local.open('rb') as f:
                return tomllib.load(f).get('plugins',{}).get(owner['id'],{}).get('enabled',True) is True
        return True
    except (OSError,KeyError,TypeError,ValueError,AttributeError):
        return False


@contextmanager
def market_lock():
    MARKET.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    with (MARKET.parent/'alog-local.lock').open('a') as stream:
        fcntl.flock(stream,fcntl.LOCK_EX)
        yield


def menu_names(directory):
    rows=json.loads((directory/INDEX).read_bytes())['plugins']
    return [row['name'] for row in rows if menu.is_entry(row['name'])]


def install(cli,builder):
    with market_lock():
        return _install(cli,builder)


def _install(cli,builder):
    """Keep the marketplace outside the development repo. Roll back its source on failure."""
    MARKET.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    if MARKET.is_symlink() or (MARKET.exists() and not (MARKET/'plugins/alog/plugin.json').is_file()):
        raise SystemExit('同名目录不属于 Alog，未覆盖')
    with tempfile.TemporaryDirectory(dir=MARKET.parent) as tmp:
        staged=Path(tmp)/'new'
        builder(staged,MARKETNAME)
        entries = menu_names(staged)
        previous_menus = menu_names(MARKET) if MARKET.exists() else []
        previous=Path(tmp)/'old'
        if MARKET.exists():
            MARKET.rename(previous)
        staged.rename(MARKET)
        added=[]
        try:
            subprocess.run([cli,'plugin','marketplace','add',str(MARKET)],check=True)
            listing=json.loads(subprocess.check_output([cli,'plugin','list','--marketplace',MARKETNAME,'--json']))
            installed={row['pluginId'] for row in listing['installed']}
            # Install the main plugin last so a failed menu cannot replace active hooks.
            for key in ('alogproj',*entries,'alog'):
                identifier = key + '@' + MARKETNAME
                receipt=json.loads(subprocess.check_output([cli,'plugin','add',identifier,'--json']))
                if receipt['pluginId']==identifier and identifier not in installed:
                    added.append(identifier)
                target=Path(receipt['installedPath'])
                source=MARKET/'plugins'/key
                if receipt['pluginId']!=identifier or any(
                    (target/p.relative_to(source)).read_bytes()!=p.read_bytes()
                    for p in source.rglob('*') if p.is_file()):
                    raise SystemExit('插件缓存与安装源不一致，请核对版本')
                if key == 'alog':
                    data, cache = receipt, target
            for key in previous_menus:
                identifier = key + '@' + MARKETNAME
                if key not in entries and identifier in installed:
                    subprocess.run([cli,'plugin','remove',identifier],check=True)
            save(MANAGED,dict(root=str(cache),cli=str(Path(cli).absolute()),menus=entries))
        except BaseException:
            MARKET.rename(staged)
            if previous.exists():
                previous.rename(MARKET)
            for identifier in reversed(added):
                subprocess.run([cli,'plugin','remove',identifier],check=False)
            raise
    print('已安装',PLUGIN_ID,data['version'])
    print('插件目录',cache,'模型入口',len(entries))
    return cache


def migrate(service):
    """Upgrade only registered, enabled and authorized sessions of this project."""
    import automatic
    from types import SimpleNamespace
    if not service.OWNER:
        raise SystemExit('迁移需从已安装插件运行')
    count=skipped=failed=0
    for root,cfg in automatic.members(service.PROJECT_ROOT,service.PROJECT):
        if not cfg.get('enabled') or not service.authorized(cfg):
            skipped+=1
            continue
        with automatic.session(service.PROJECT_ROOT,service.PROJECT,cfg['session_id']):
            current=json.loads(service.SETTINGS.read_bytes())
            old=service.existing()
            if not old or not service.active() or not current['enabled'] or not service.authorized(current):
                skipped+=1
                continue
            try:
                service.deploy(SimpleNamespace(action='upgrade',consent=False),old,current)
                service.ensure_document()
                count+=1
            except (Exception,SystemExit) as exc:
                print('迁移待核查',root.name[:8],type(exc).__name__)
                failed+=1
    print('当前项目已迁移',count,'跳过',skipped,'待核查',failed)
    if failed:
        raise SystemExit(1)


def uninstall(service):
    with market_lock():
        _uninstall(service)
        MANAGED.unlink(missing_ok=True)


def _uninstall(service):
    """Stop only workers belonging to this local plugin. Retain all records."""
    import automatic
    import capture
    from ingest import read
    import ledger
    for base in (capture.BASE/'projects').glob('*'):
        if not base.is_dir() or base.is_symlink():
            continue
        with ledger._lock(base/'automatic.lock'):
            state=read(base/'automatic.json',{})
            if (state.get('plugin_owner') or {}).get('id')==PLUGIN_ID:
                save(base/'automatic.json',dict(state,enabled=False))
                automatic.controller(base,False)
            for path in (base/'threads').glob('*/settings.json'):
                cfg=read(path,{})
                if (cfg.get('plugin_owner') or {}).get('id')!=PLUGIN_ID:
                    continue
                project=Path(cfg['project'])
                if path.parent!=capture.session_folder(project,cfg['session_id']):
                    raise SystemExit('会话目录不一致')
                with automatic.session(base,project,cfg['session_id']):
                    current=read(path,{})
                    if (current.get('plugin_owner') or {}).get('id')==PLUGIN_ID:
                        service.stop(None,current)
    installed = json.loads(subprocess.check_output([service.CLI,'plugin','list','--marketplace',MARKETNAME,'--json']))
    for row in installed['installed']:
        key = row['pluginId']
        entry,_,market = key.partition('@')
        if market==MARKETNAME and (entry=='alogproj' or menu.is_entry(entry)):
            subprocess.run([service.CLI,'plugin','remove',key],check=True)
    subprocess.run([service.CLI,'plugin','remove',PLUGIN_ID],check=True)
    subprocess.run([service.CLI,'plugin','marketplace','remove',MARKETNAME],check=True)


def identical_menu(a,b):
    # Generated menus are flat. Never overwrite or remove extra local files.
    return (not a.is_symlink() and not b.is_symlink() and a.is_dir() and b.is_dir()
            and {p.name for p in a.iterdir()} == {p.name for p in b.iterdir()}
            and all(not p.is_symlink() and p.is_file() and not (b/p.name).is_symlink()
                    and (b/p.name).is_file() and p.read_bytes()==(b/p.name).read_bytes()
                    for p in a.iterdir()))


def sync_models(here):
    """Reconcile model-only registrations for this installer-owned local market."""
    with market_lock():
        owner = binding(here)
        if (not owner or owner['id'] != PLUGIN_ID or restricted_client() or MANAGED.is_symlink()
                or not MANAGED.is_file() or MARKET.is_symlink()):
            return None
        state = json.loads(MANAGED.read_bytes())
        home = model_picker.catalog_path().parent.resolve()
        if state.get('root') != str(here) or Path(owner['home']).resolve() != home:
            return None
        cfg = tomllib.loads((home/'config.toml').read_text())
        if ((MARKET/'plugins').is_symlink() or (MARKET/INDEX).is_symlink()
                or cfg.get('marketplaces',{}).get(MARKETNAME,{}).get('source') != str(MARKET)
                or cfg.get('plugins',{}).get(PLUGIN_ID,{}).get('enabled') is not True):
            return None
        cli = Path(state['cli'])
        if not cli.is_absolute() or cli.name != 'codex' or not cli.is_file():
            raise ValueError('Codex CLI 不可用')
        models = model_picker.read_catalog()
        if models is None:
            return None  # A missing or partially written cache must not uninstall the menus.
        desired = menu.entries(models)
        old = menu_names(MARKET)
        # The index must be visible to Codex before registration. Record completion
        # separately so a stopped control server can resume a partial sync.
        last = state['menus']
        if not isinstance(last,list) or not all(menu.is_entry(k) for k in last):
            raise ValueError('入口记录异常，未同步')
        if last == old == list(desired):
            return 0
        added = [name for name in desired if name not in old or name not in last]
        retired = [name for name in dict.fromkeys([*last,*old]) if name not in desired]
        # Only stage generated, read-only menu servers. Never reinstall the main
        # plugin, change trust, or re-enable a manually disabled existing row.
        previous = json.loads((MARKET/INDEX).read_bytes())
        if [p['name'] for p in previous['plugins']] != [*menu.ROOTS,*old]:
            raise ValueError('本地市场包含额外入口，未更改')
        def run(*args):
            return subprocess.check_output([str(cli),'plugin',*args],cwd=MARKET.parent,timeout=20,
                                           stderr=subprocess.PIPE,text=True)
        with tempfile.TemporaryDirectory(dir=MARKET.parent) as tmp:
            stage = Path(tmp)
            build_menus(stage,MARKETNAME,here,here.name,desired)
            for key in added:
                source, dest = stage/'plugins'/key, MARKET/'plugins'/key
                if dest.exists() or dest.is_symlink():
                    # A prior interrupted sync may already have staged the exact same files.
                    if not identical_menu(source,dest):
                        raise ValueError('本地入口与安装源不一致，未覆盖')
                else:
                    source.rename(dest)
            installed = []
            removed = []
            stale = []
            try:
                save(MARKET/INDEX,json.loads((stage/INDEX).read_bytes()))
                for key in added:
                    identifier = key+'@'+MARKETNAME
                    if identifier in cfg.get('plugins',{}):
                        continue
                    receipt = json.loads(run('add',identifier,'--json'))
                    installed.append(identifier)
                    if (receipt['pluginId']!=identifier or receipt['version']!=here.name
                            or not identical_menu(MARKET/'plugins'/key,Path(receipt['installedPath']))):
                        raise ValueError('入口注册回执异常')
                for key in retired:
                    identifier = key+'@'+MARKETNAME
                    if cfg.get('plugins',{}).get(identifier,{}).get('enabled') is True:
                        folder = MARKET/'plugins'/key
                        if identical_menu(folder,here.parents[1]/key/here.name):
                            stale.append(folder)
                        run('remove',identifier)
                        removed.append(identifier)
                save(MANAGED,dict(state,menus=list(desired)))
            except BaseException:
                save(MARKET/INDEX,previous)
                for identifier in reversed(installed):
                    run('remove',identifier)
                for identifier in removed:
                    run('add',identifier,'--json')
                raise
            for folder in stale:
                folder.rename(stage/folder.name)
        return len(added)+len(retired)


def monitor_models(here):
    """One poller per profile, only while an installed control server is running."""
    owner = binding(here)
    if (not owner or owner['id']!=PLUGIN_ID or not MANAGED.is_file()
            or Path(owner['home']).resolve()!=model_picker.catalog_path().parent.resolve()):
        return
    def watch():
        last = None
        while MANAGED.is_file() and (here/'plugin.json').is_file():
            try:
                with (MARKET.parent/'alog-local.watch.lock').open('a') as lock:
                    fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
                    while MANAGED.is_file() and (here/'plugin.json').is_file():
                        if json.loads(MANAGED.read_bytes()).get('root')!=str(here):
                            return
                        st = model_picker.catalog_path().stat()
                        stamp = st.st_ino, st.st_mtime_ns, st.st_size
                        if last != stamp:
                            if sync_models(here) is not None:
                                last = stamp
                        time.sleep(10)
            except (OSError,ValueError,TypeError,AttributeError,KeyError,subprocess.SubprocessError):
                time.sleep(10)
    threading.Thread(target=watch,name='alog-models',daemon=True).start()
