"""One explicit, completed dsh v4 main session. Never scans the user's session directory."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
import capture
import inference
import ingest
import ledger
import runtime


# Node's built-in decoder supports concatenated frames, including one frame per event.
# Keep both input and decoded output bounded, and exclude project startup scripts.
_DECODE=r"""
const fs=require('node:fs'), z=require('node:zlib'), src=fs.readFileSync(0);
let offset=0, left=32*1024*1024, count=0;
while(offset<src.length){
  if(++count>65536 || left<=0) process.exit(2);
  const {buffer,engine}=z.zstdDecompressSync(src.subarray(offset),{info:true,maxOutputLength:left});
  if(!(engine.bytesWritten>0) || !buffer.length || buffer.at(-1)!==10) process.exit(2);
  fs.writeFileSync(1,buffer);
  left-=buffer.length; offset+=engine.bytesWritten;
}
"""


def require(ok,why='会话格式或事件顺序不完整'):
    if not ok:
        raise ValueError(why)


def decode(file):
    source=file.absolute()
    require(source.name=='session.v4.jsonl.zstd' and source.resolve()==source,'请选择未经过符号链接的 v4 会话文件')
    with os.fdopen(os.open(source,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as handle:
        before=os.fstat(handle.fileno())
        require(stat.S_ISREG(before.st_mode) and 0<before.st_size<=8*1024*1024,'仅支持不超过 8 MiB 的普通会话文件')
        blob=handle.read(before.st_size+1)
        now=os.fstat(handle.fileno())
    require(len(blob)==before.st_size==now.st_size and now.st_mtime_ns==before.st_mtime_ns,'会话仍在写入')
    node=shutil.which('node')
    require(node and Path(node).is_absolute(),'请使用支持 Zstandard 的 Node.js 并核对 PATH')
    data=subprocess.run([node,'-e',_DECODE],env={'PATH':'/usr/bin:/bin'},cwd='/',
                        input=blob,capture_output=True,timeout=15)
    require(not data.returncode,'会话解压失败，请核对 Node.js 的 Zstandard 支持和文件大小')
    return [json.loads(b) for b in data.stdout.split(b'\n')[:-1]]


def routing(names):
    provider,model=names.get('provider'),names.get('model')
    require(all(isinstance(s,str) and s.strip() for s in (provider,model))
            and not capture.restricted_client(provider,model,names.get('api')),'无法确认来源或来源不在许可范围内')


def text(message,role,kind):
    parts=message['content']
    require(message['role']==role and message['source']['kind']==kind and isinstance(parts,list) and parts,
            '无法确认消息来源')
    require(all(p.get('type')=='text' and isinstance(p.get('text'),str) for p in parts),
            '只支持纯文本主会话')
    body='\n'.join(p['text'] for p in parts)
    require(body.strip(),'缺少有效消息')
    return body


_SESSION=r'session-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}'
_METADATA={'permission/preset','sandbox/mode','approval/policy','agent/inbox/spliced',
           'session/title','system/message'}


def conversation(rows,project):
    """Validate all boundaries before creating even the first receipt."""
    head=rows[0]
    require(head['type']=='session' and head['version']==4 and head.get('isSeeded') is False
            and type(head.get('delegationDepth'))==int and head['delegationDepth']==0
            and not any(head.get(key) for key in ('parentSessionId','agentId','agentType'))
            and head['cwd']==str(project) and re.fullmatch(_SESSION,head['id']),
            '仅限当前项目中由用户直接开启的 dsh 主会话')
    tick=head['createdAt']
    require(type(tick)==int and tick>0)
    turn=0
    state='idle'
    pairs=[]
    for seq,event in enumerate(rows[1:]):
        kind,d,stamp=event['type'],event['data'],event['time']
        require(type(event['seq'])==int and event['seq']==seq and type(stamp)==int and stamp>=tick)
        tick=stamp
        if kind in _METADATA:
            continue
        if kind=='request/header':
            routing(d['header']['config'])
            route=d['header']['config']
        elif kind=='request/context':
            routing(d)
        elif kind=='session/end-seed':
            require(state=='idle')
        elif kind=='turn/start':
            turn+=1
            require(state=='idle' and type(d['turn'])==int and d['turn']==turn)
            route=None
            state='step'
        elif kind=='step/start':
            require(state=='step' and d['turn']==turn and d['step']==1,'仅支持单步文本回合')
            state='input'
        elif kind=='user/message':
            require(event.get('surfaceOp')=='append')
            if d['source']['kind']=='runtime-context':
                continue
            require(state=='input')
            question=(stamp,text(d,'user','user'))
            state='answer'
        elif kind=='assistant/message':
            require(state=='answer' and d['turn']==turn and d['step']==1 and event.get('surfaceOp')=='append')
            msg=d['message']
            src=msg['source']
            routing(src)
            require(route and all(src[k]==route[k] for k in ('provider','model')),'回复与本轮服务来源不匹配')
            response=src['replayState']['response']
            routing(response)
            require(response['provider']==src['provider'] and response['model']==src['model']
                    and response.get('stopReason')=='stop','该回合未正常结束或来源有变化')
            answer=(stamp,text(msg,'assistant','model'))
            state='settled'
        elif kind=='step/end':
            require(state=='settled' and d['turn']==turn and d['step']==1)
            state='end'
        elif kind=='turn/end':
            require(state=='end' and d['turn']==turn and d['reason']==dict(kind='completed'),
                    '请只选择全部回合已完成的主会话')
            pairs.append((question,answer))
            state='idle'
        else:
            raise ValueError('含尚未支持的 dsh 事件，未处理')
    require(state=='idle' and pairs and tick<=time.time()*1000+3000,'会话未结束或时钟异常')
    return 'dsh-'+head['id'],pairs


def _prepare_batch(root,sid,pairs):
    """Resume a staged prefix first, even if newer turns have arrived."""
    path=root/'import.json'
    checkpoint=ingest.read(path,None)
    if checkpoint is None:
        require(not any((root/p).exists() for p in ('ledger.jsonl','pairs','incoming','usage.jsonl')),
                '历史缺少导入位置，请先核对原始记录')
        checkpoint=dict(count=0,signature=capture.digest(sid,[]))
    count=checkpoint['count']
    require(type(count)==int and 0<=count<=len(pairs)
            and checkpoint['signature']==capture.digest(sid,pairs[:count]),
            '已导入部分发生变化，请保留原记录并核对来源')
    if count==len(pairs) and 'pending' not in checkpoint:
        return count,None
    end=checkpoint.get('end',len(pairs))
    require(type(end)==int and count<end<=len(pairs),'需要上次中断时的完整会话')
    signature=capture.digest(sid,pairs[:end])
    if 'pending' in checkpoint:
        require(checkpoint['pending']==signature,'中断后的会话内容与原批次不符')
    # service.lock also covers preview issuance. Check the prefix before
    # revoking anything, and revoke before a partial batch becomes visible.
    import panel
    panel.revoke(root)
    if 'pending' not in checkpoint:
        checkpoint=dict(checkpoint,end=end,pending=signature,ready=False)
        capture.save(path,checkpoint)
    if not checkpoint['ready']:
        # Never consume before the complete batch is durable. Rewriting a
        # partially staged batch uses the original deterministic receipt names.
        last=0.0
        for turn,pair in enumerate(pairs[:end],1):
            for role,(stamp,body) in zip(('user','assistant'),pair):
                last=max(stamp/1000,math.nextafter(last,math.inf))
                if turn>count:
                    capture.enqueue(root,sid,str(turn),role,body,last,'watcher')
        capture.save(path,dict(checkpoint,ready=True))
    return count,dict(count=end,signature=signature)


def destination(project,sid):
    # Keep imports outside threads so project discovery and grants never enroll them.
    root=capture.folder(project)/'dsh'/capture.digest(str(project),sid)[:32]
    require(root.resolve()==root and not root.is_symlink(),'本地记录目录异常')
    if root.exists():
        require(not root.stat().st_mode&0o077 and not any(p.is_symlink() for p in root.rglob('*')),
                '请先核对本地记录目录权限和链接')
    return root


def apply_session(project,sid,pairs):
    root=destination(project,sid)
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    with ledger._lock(root/'service.lock'):
        path=root/'settings.json'
        cfg=dict(project=str(project),session_id=sid,egress='redact',approved_egress='redact',
                 enabled=False,project_summary=False,mode='watcher',model=inference.DEFAULT_MODEL,
                 effort=inference.DEFAULT_EFFORT,since=0)
        old=ingest.read(path,cfg)
        require(isinstance(old,dict) and dict(old,enabled=False)==cfg,'已有数据范围不匹配，未覆盖')
        if old.get('enabled'):
            capture.save(path,cfg)
        count,batch=_prepare_batch(root,sid,pairs)
        while batch:
            os.environ[inference.MODEL_ENV]=cfg['model']
            os.environ[inference.EFFORT_ENV]=cfg['effort']
            os.environ['OLT_REDACTION_VERSION']='redact-v1'
            # This is a closed snapshot. Do not delay the last pair for future live Hooks.
            through=pairs[-1][1][0]/1000+ingest.RECOVERY_SECONDS+1
            capture.save(path,dict(cfg,enabled=True))
            try:
                def classify(data):
                    return runtime.classify_once(root,cfg,data,sid)
                state=ingest.consume(root,sid,classify,clock=lambda:max(time.time(),through))
                require(state['users']==batch['count'] and not state['gap'] and not state['unknown']
                        and not any((root/'incoming'/sid).glob('*.json')),'收件未完成，请检查后重试')
            finally:
                capture.save(path,cfg)
            capture.save(root/'import.json',batch)
            if batch['count']==len(pairs):
                break
            _,batch=_prepare_batch(root,sid,pairs)
        ledger.rebuild(root)
        return root,len(pairs)-count


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description='读取当前目录对应的单个 dsh v4 主会话')
    parser.add_argument('action',choices=['check','import','show','close'])
    parser.add_argument('file',type=Path,help='所选 v4 文件路径，close 也可直接使用导入时的主会话标识')
    parser.add_argument('--consent',action='store_true',help='同意本次导入所选文件并通过 Codex 处理脱敏片段')
    args=parser.parse_args()
    require(not capture.restricted_client(),'此客户端不在许可范围内')
    project=Path.cwd().resolve()
    if args.action=='close' and re.fullmatch('dsh-'+_SESSION,str(args.file)):
        # A preview must remain revocable after moving or deleting the source.
        sid=str(args.file)
    else:
        sid,pairs=conversation(decode(args.file),project)
    if args.action=='close':
        import panel
        root=destination(project,sid)
        require(root.is_dir(),'本项目没有该导入记录，请核对主会话标识')
        with ledger._lock(root/'preview.lock'):
            panel.revoke(root)
        print('本会话预览授权已撤销')
        return
    if args.action=='show':
        import project as summary
        root=destination(project,sid)
        require(root.is_dir(),'没有与所选会话匹配的完整导入记录，请先核对来源和导入进度')
        with ledger._lock(root/'service.lock'):
            state=ingest.read(root/'import.json',{})
            count=state.get('count',0)
            require(type(count)==int and 0<count<=len(pairs) and not state.get('pending')
                    and state.get('signature')==capture.digest(sid,pairs[:count]),
                    '没有与所选会话匹配的完整导入记录，请先核对来源和导入进度')
            require(not sys.stdout.isatty(),'请从可将一次性预览地址直接交给内置浏览器的宿主打开')
            print(summary.preview(root))
        return
    print('当前项目',project,'· 主会话',sid,'· 完成轮次',len(pairs))
    if args.action=='check' or not args.consent:
        print('仅本次导入所选主会话，原话保存在本机，不参加项目整合。')
        print('分类使用当前 Codex 登录和 Terra Medium 处理脱敏片段，消耗额度。')
        if args.action!='check':
            raise SystemExit('尚未导入，核对后使用 import 并显式添加 --consent')
        return
    root,added=apply_session(project,sid,pairs)
    print('新增轮次',added,'· 会话文档',root/'Alog.md')
    if (root/'Alog.pending.md').exists():
        print('待合并更新',root/'Alog.pending.md')


if __name__=='__main__':
    try:
        main()
    except inference.InferenceError as exc:
        raise SystemExit('分类未完成，核对登录和服务后用同一文件重试。'+exc.code) from None
    except (ValueError,KeyError,IndexError,AttributeError,TypeError,RecursionError,OSError,subprocess.TimeoutExpired) as exc:
        raise SystemExit(str(exc) if type(exc)==ValueError else '读取或处理失败，请核对会话格式和本机目录') from None
