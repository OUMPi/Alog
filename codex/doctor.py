"""Read-only diagnostics. Never display prompts, raw answers or credentials."""
import json
import os
from pathlib import Path
import subprocess
import time
import tomllib
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import plugin_host

from service import PROJECT,ROOT,CLI,MARKETNAME,FILES,BIN,HERE,VERSION,active,existing,THREAD
from ingest import read

def missing_logs(root,cfg):
    """Check metadata independently of the filename filter used by the watcher."""
    from capture import digest
    directory=Path(cfg['sessions']).expanduser()
    if not directory.is_dir():
        return 1
    missing=0
    for path in directory.glob(cfg['pattern']):
        try:
            if path.stat().st_mtime<cfg['since'] or path.is_symlink():
                continue
            with path.open('rb') as stream:
                header=stream.readline()
            if not header.endswith(b'\n'):
                continue
            meta=json.loads(header)['payload']
            if (meta.get('id')==cfg['session_id'] and meta.get('cwd')==cfg['project']
                    and meta.get('originator')=='Codex Desktop' and meta.get('source') in cfg.get('sources',['vscode'])
                    and not (root/'cursors'/(digest(str(path))+'.json')).is_file()):
                missing+=1
        except (ValueError,KeyError,AttributeError,OSError):
            continue
    return missing


def inspect():
    problems=[]
    def report(title,good,extra=''):
        print(('通过' if good else '待检查')+' · '+title,extra)
        if not good:
            problems.append(title)
    cfg=read(ROOT/'settings.json',{})
    report('本会话已启用',THREAD and cfg.get('session_id')==THREAD and cfg.get('enabled') and cfg.get('project')==str(PROJECT))
    if not cfg:
        return False
    report('数据目录仅当前用户可读',not ROOT.stat().st_mode&0o077)
    report('启动服务已注册',active() and existing()==BIN)
    report('启用时的授权与当前外发设置一致',cfg.get('approved_egress')==cfg.get('egress'))

    report('运行文件与本地版本一致',all((BIN/n).exists() and (BIN/n).read_bytes()==(HERE/n).read_bytes() for n in FILES))
    try:
        auth=subprocess.run([CLI,'login','status'],capture_output=True,timeout=10)
        signed_in=auth.returncode==0 and b'ChatGPT' in auth.stderr+auth.stdout
    except (OSError,subprocess.TimeoutExpired):
        signed_in=False
    report('Codex 已使用 ChatGPT 登录',signed_in)
    home=Path(os.getenv('CODEX_HOME',Path.home()/'.codex'))
    try:
        settings=tomllib.loads((home/'config.toml').read_text())
    except (OSError,ValueError):
        settings={}
        report('可读取 Codex 配置',False)
    if cfg['mode']!='watcher':
        owner=cfg.get('plugin_owner') or {}
        report('已由 Alog 插件管理',bool(owner) and plugin_host.enabled(cfg))
        trust=settings.get('hooks',{}).get('state',{})
        count=sum(owner.get('id',plugin_host.PLUGIN_ID) in key and bool(row.get('trusted_hash')) for key,row in trust.items())
        print('本地信任条目',count,'· 以桌面端审查页和实际事件为准')
    hp=ROOT/'health.json'
    h=read(hp,{})
    if cfg['mode']=='auto':
        print('采集情况','Hook 已有收件，日志交叉核对' if h.get('hook') else '尚无 Hook 收件，当前由日志兜底')
    report('后台心跳',hp.exists() and time.time()-hp.stat().st_mtime<15)
    report('运行版本一致',h.get('version')==VERSION)
    if cfg['mode']!='hook':
        missing=missing_logs(ROOT,cfg)
        report('本会话续聊日志均有采集游标',missing==0,'未接入 '+str(missing))
    report('当前处理无异常',bool(h) and not h.get('failed'))
    print('历史配对异常、未知格式、隔离、单路记录',*(h.get(k,0) for k in ('gap','unknown','held','source_gap')))
    print('同轮补充、等待后补齐',h.get('supplements',0),h.get('recovered',0))
    if h.get('notice'):
        print('最近消息未能配对，若涉及重要决定，可在对话中重述。')
    elif h.get('gap') or h.get('unknown') or h.get('held') or h.get('source_gap'):
        print('历史计数保留供复盘，不代表当前故障，也不代表漏记的决定数。')
    if h.get('last_success'):
        print('最近成功配对',time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(h['last_success'])))
    else:
        print('暂无新版配对时间，等待新一轮消息')
    print('事件统计', {k:h.get(k,0) for k in ('hook','watcher','users','processed','queued','skipped')})
    for name in ('hook','watcher'):
        if name=='hook' and cfg['mode']=='watcher':
            continue
        stat={}
        for file in (ROOT/'pairs').glob('*.json'):
            for k,v in read(file,{}).get('by_role',{}).get(name,{}).items():
                stat[k]=stat.get(k,0)+v
        print(name,'分项计数（自启用分项统计起）',stat)
    report('三份归档已生成',all((ROOT/(name+'.md')).exists() for name in ('decisions','mistakes','parked')))
    path=ROOT/'ledger.jsonl'
    if path.exists():
        try:
            events=[json.loads(line) for line in path.read_bytes().splitlines()]
            report('仅含本会话记录',all(e['session']==THREAD for e in events))
            ids={(e['session'],e['kind'],e['event_id']) for e in events}
            report('账本完整且无重复事件',len(events)==len(ids) and path.read_bytes().endswith(b'\n'))
            import ledger
            state={}
            for e in events:
                state.update({(e['session'],i['id']):i for i in e['changes']})
            items=sorted(state.values(),key=lambda i:(i['session'],int(i['id'][1:])))
            view=ledger.tracks(ROOT,items,events)
            report('双轨投影与账本一致',view==read(ROOT/'tracks.json',{}) and all(
                (ROOT/(key+'.md')).read_text()==ledger.track_markdown(view,key) for key in ('pros','cons')))
            refs=[r for side in ('pros','cons') for block in view[side] for part in block['parts']
                  for r in part.get('refs',[])]+view.get('overviewRefs',[])
            report('引用字段完整',all(r.get('quote') and r.get('role') and r.get('time') and
                ('sentence' not in r or r['quote'] in r['sentence']) for r in refs))
            print('无版本信息的旧事件',sum('schema_version' not in e for e in events))
        except (ValueError,KeyError,OSError,TypeError):
            report('账本可解析',False)
    doc=ROOT/'Alog.md'
    report('会话文档已保存',doc.is_file() and not (doc.stat().st_mode & 0o077))
    report('文档无合并冲突',not (ROOT/'Alog.pending.md').exists())
    print('会话文档',doc)
    return not problems

if __name__=='__main__':
    raise SystemExit(0 if inspect() else 1)
