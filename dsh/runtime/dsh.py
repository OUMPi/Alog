"""One explicit, completed dsh v4 main session. Never scans the user's session directory."""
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
from contextlib import nullcontext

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
    require(all(isinstance(s,str) and s.strip() for s in (provider,model)),
            '会话的服务商或模型记录不完整。')
    require(provider.strip().lower()!='liantong',
            '历史含当前版本不支持的 liantong 路由。请从新会话第一轮起使用受支持的模型。')
    require(not capture.restricted_client(provider,model,names.get('api')),
            '该会话的模型或接口不在 Alog 许可范围内。')


def replay(message):
    source=message['source']
    state=source.get('replayState') or {}
    response=state.get('response')
    require(isinstance(response,dict),'缺少回复回放记录。')
    if response.get('kind')=='deepseek-messages':
        # Native v1 stores provider in the enclosing source. Completion is
        # established by step/end and turn/end before the pair is committed.
        require(source['provider']=='deepseek-account' and type(response.get('version')) is int
                and response['version']==1,'未识别的 DeepSeek 回放来源或版本。')
        require(response.get('model')==source['model']
                and response.get('provider',source['provider'])==source['provider']
                and response.get('stopReason','stop')=='stop','DeepSeek 回放模型不匹配或回复未完成。')
        routing(dict(response,provider=source['provider']))
        blocks=state.get('blocks')
        content=message.get('content')
        require(isinstance(blocks,list) and isinstance(content,list) and len(blocks)==len(content)
                and all(isinstance(b,dict) and isinstance(c,dict) and b.get('type')==c.get('type')
                        for b,c in zip(blocks,content)), 'DeepSeek 回复与回放内容类型不匹配。')
        return dict(message,content=[b for b in content if b['type']!='reasoning'])
    routing(response)
    require(response['provider']==source['provider'] and response['model']==source['model']
            and response.get('stopReason')=='stop','该回合未正常结束或来源有变化')
    return message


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


def conversation(rows,project,*,allow_empty=False):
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
            # dsh desktop appends the skill catalog and clock under the user role.
            if d['source']['kind'] in ('runtime-context','skill-catalog','time-context'):
                require(d.get('role')=='user')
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
            msg=replay(msg)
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
            event_name = kind if isinstance(kind,str) and re.fullmatch(r'[a-zA-Z0-9_./-]{1,96}',kind) else 'unknown'
            raise ValueError(f'暂不支持 dsh 事件 {event_name}，本次未导入。')
    require(state=='idle' and (pairs or (allow_empty and turn==0)) and tick<=time.time()*1000+3000,'会话未结束或时钟异常')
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
    # Invalidate any older preview of this imported snapshot.
    with ledger._lock(root/'.panel-access.lock'):
        for name in ('panel-pair.json','panel-grants.json'):
            (root/name).unlink(missing_ok=True)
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


def apply_session(project,sid,pairs,commit_guard=None):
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
        with commit_guard() if commit_guard else nullcontext():
            count,batch=_prepare_batch(root,sid,pairs)
        while batch:
            os.environ[inference.MODEL_ENV]=os.environ['ALOG_DSH_ROUTE']
            os.environ[inference.EFFORT_ENV]=os.environ['ALOG_DSH_EFFORT']
            os.environ['OLT_REDACTION_VERSION']='redact-v1'
            # This is a closed snapshot. Do not delay the last pair for future live Hooks.
            through=pairs[-1][1][0]/1000+ingest.RECOVERY_SECONDS+1
            capture.save(path,dict(cfg,enabled=True))
            try:
                def classify(data):
                    return runtime.classify_once(root,cfg,data,sid)
                state=ingest.consume(root,sid,classify,clock=lambda:max(time.time(),through),
                                     commit_guard=commit_guard)
                require(state['users']==batch['count'] and not state['gap'] and not state['unknown']
                        and not any((root/'incoming'/sid).glob('*.json')),'收件未完成，请检查后重试')
            finally:
                capture.save(path,cfg)
            with commit_guard() if commit_guard else nullcontext():
                capture.save(root/'import.json',batch)
            if batch['count']==len(pairs):
                break
            with commit_guard() if commit_guard else nullcontext():
                _,batch=_prepare_batch(root,sid,pairs)
        ledger.rebuild(root)
        return root,len(pairs)-count


