// Test a staged, installed local bundle with no credentials, chats or model requests.
import assert from 'node:assert/strict'
import {mkdtempSync,realpathSync,rmSync,mkdirSync,writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {zstdCompressSync} from 'node:zlib'
import {randomUUID} from 'node:crypto'
const root=realpathSync(mkdtempSync(join(tmpdir(),'alog-picker-')))
process.env.HOME=root
process.env.DSH_HOME=join(root,'.dsh')
const {apply,projectKey}=await import(resolve(process.argv[2],'index.js'))
assert.equal(projectKey('/tmp/测试'), '--tmp-~6D4B~8BD5--')
const project=join(root,'项目 demo')
mkdirSync(project)
const chat={provider:'synth',model:'one'}, other={provider:'synth',model:'two'}
const execute=[]
let handler, beforeFinish, verifyModel
const listeners = new Map()
const host = {commands:{register:def=>{handler=def.handler}},sessions:{flush:async s=>{s.save();return true}}}
const llm={
  listModels:async()=>[chat,other,nativeRoute].map(r=>({provider:r.provider,id:r.model})),
  async resolveModelInfo(p,m) {
    await verifyModel?.()
    const reasoning = p===nativeRoute.provider
      ? {defaultEffort:'high',efforts:['off','low','high','max'].map(id=>({id}))}
      : {efforts:[{id:'medium'},{id:'high'}]}
    return {provider:p,name:m,reasoning}
  },
  resolveCallConfig:async r=>r,
  prepareCall:async config=>({config,async *stream(request) {
    execute.push(config)
    assert.equal(request.tools,undefined)
    const text=JSON.stringify(request.messages)
    assert(!text.includes('demo@example.com'))
    assert(!text.includes('HOST_ONLY'), 'host metadata entered model input')
    if (text.includes('fixture-')) assert(text.includes('脱敏'))
    const proposal={op:'open',target_id:null,topic:'离线备份',basis:'none',evidence:null,
        memory:null,reason:[],pros:[],cons:[],supersedes:null}
    const ops = [proposal]
    const decision = [
      ['accept','增量供电','我采用增量供电','电池可更换'],
      ['reject','直连回路','我否决直连回路','断电恢复困难'],
    ].find(([, , proof])=>text.includes(proof))
    if (decision) {
      const [op,topic,evidence,reason]=decision
      ops.push({...proposal,op,topic,basis:'explicit',evidence,reason:['用户理由：'+reason],
        pros:['离线运行'],cons:['须保留回退线路']})
    }
    const active = JSON.parse(request.messages[0].content[0].text).open_items
    const existing = active.find(item=>item.topic===proposal.topic)
    if (!decision && existing) Object.assign(proposal,{op:'update',target_id:existing.id})
    const answer=JSON.stringify({ops:decision ? [ops[1]] : ops,brief:null,synthesis:decision?.[0]==='accept'?
      [{side:'overview',title:'项目总览',facet:'供电',text:'采纳可更换电池的方案。',sources:['N1']}]:[]})
    yield {type:'block-start',index:0,blockType:'text'}
    yield {type:'text-delta',index:0,text:answer}
    yield {type:'block-end',index:0,block:{type:'text',text:answer}}
    yield {type:'usage',usage:{inputTokens:91,outputTokens:18,totalTokens:109}}
    if (beforeFinish) await beforeFinish(request.signal)
    yield {type:'finish',reason:{kind:'stop'}}
  }})
}
const nativeRoute={provider:'deepseek-account',model:'deepseek-flash'}
function session(cwd=project, user2, empty=false, desktop=false, initial=chat){
  const id='session-'+randomUUID()
  const header={id,type:'session',version:4,cwd,createdAt:1,isSeeded:false,delegationDepth:0}
  const file=join(process.env.DSH_HOME,'sessions',projectKey(cwd),id)
  mkdirSync(file,{recursive:true})
  const rows=[header]
  function append(type,data){
    rows.push({time:1000*rows.length,seq:rows.length-1,type,data,surfaceOp:'append'})
    return rows.at(-1)
  }
  function turnCompleted(turn,user,route=initial) {
    if(desktop)append('agent/inbox/spliced',{})
    append('turn/start',{turn})
    if(desktop){
      append('agent/inbox/spliced',{})
      append('environment/change',{id:'HOST_ONLY'})
    }
    append('step/start',{turn,step:1})
    if(desktop)append('system/message',{})
    append('user/message',{role:'user',source:{kind:'user'},content:[{type:'text',text:user ?? 'fixture-'+turn+' demo@example.com'}]})
    if(desktop)for(const kind of ['runtime-context','skill-catalog','time-context'])
      append('user/message',{role:'user',source:{kind},content:[{type:'text',text:'HOST_ONLY '+kind}]})
    if(turn===1 || route!==initial) append('request/header',{header:{config:route}})
    if(desktop){
      append('request/context',{...route,contextWindow:32768})
      if(turn===1){
        append('session/title',{})
        append('session/title-llm-request',{route})
      }
      append('session-log-deepseek/delivery-accepted',{sessionId:id,sessionFormatVersion:4,throughSeq:rows.length-2})
      append('session/title',{})
    }
    if(route===nativeRoute){
      const response={kind:'deepseek-messages',version:1,model:route.model}
      const blocks=[{type:'reasoning'},{type:'text'}]
      const source={...route,kind:'model',replayState:{response,blocks}}
      const content=[{type:'reasoning',text:'HOST_ONLY'},{type:'text',text:'方案'+turn}]
      append('assistant/message',{turn,step:1,message:{role:'assistant',source,content}})
    }else append('assistant/message',{turn,step:1,message:{role:'assistant',source:{...route,kind:'model',replayState:{response:{...route,stopReason:'stop'}}},content:[{type:'text',text:'方案'+turn}]}})
    append('step/end',{turn,step:1});return append('turn/end',{turn,reason:{kind:'completed'}})
  }

  const session={id,header,save(){
    const lines=rows.map(r=>Buffer.from(JSON.stringify(r)+'\n'))
    const blob=desktop ? Buffer.concat(lines.map(line=>zstdCompressSync(line))) : zstdCompressSync(Buffer.concat(lines))
    writeFileSync(join(file,'session.v4.jsonl.zstd'),blob)
  }}
  if(desktop)for(const kind of ['permission/preset','sandbox/mode','approval/policy'])append(kind,{})
  if(!empty){turnCompleted(1);turnCompleted(2,user2)}
  const agent={session,model:{current:()=>initial}}
  const run = async(rawInput,expected='success')=>{
    const commandId=randomUUID()
    append('command/run',{name:'alog',source:{kind:'user'},commandId})
    const result=await handler({agent,rawInput,commandId,signal:new AbortController().signal})
    append('command/done',{commandId,...result})
    assert.equal(result.kind,expected,rawInput+' '+result.text)
    return result.text
  }
  run.add = (turn,user,route) => listeners.get('session/event')?.(session,turnCompleted(turn,user,route))
  run.events=rows
  run.append=append
  run.id = id
  run.session = session
  return run
}
function connect(events=true) {
  listeners.clear()
  apply({...host,llm,...(events?{on:(name,fn)=>listeners.set(name,fn)}:{})})
}
async function until(condition) {
  for(let i=0;i<400;i++) {
    if(condition()) return
    await new Promise(resolve=>setTimeout(resolve,10))
  }
  assert.fail('background work did not reach expected state')
}
let serve
const live=new Map()
host.sessions.get=id=>live.get(id)
host.inject=(deps,install)=>{
  assert.deepEqual(deps,['connection'])
  install({connection:{fetch:{register:route=>{
    assert.equal(route.path,'/api/alog.panel')
    assert.deepEqual(route.methods,['GET'])
    serve=route.fetch
  }}}})
}
const read=async(run,revision,expectedError)=>{
  const url=new URL('https://fixture.invalid/api/alog.panel')
  url.searchParams.set('sessionId',run.id)
  if(revision)url.searchParams.set('revision',revision)
  const res=await serve(new Request(url))
  assert.equal(res.headers.get('cache-control'),'no-store')
  const response=await res.json()
  if(expectedError){
    assert.equal(response.ok,false)
    assert.match(response.error.message,expectedError)
    return
  }
  assert(response.ok,response.error?.message)
  return response.value
}
try {
  connect()
  const a=session(project,'我采用增量供电。理由是电池可更换。')
  const b=session(project,'我否决直连回路。理由是断电恢复困难。')
  live.set(a.id,a.session);live.set(b.id,b.session)
  const initial=await read(a)
  assert.equal(initial.panel,null)
  await a('check')
  await a('track start --consent')
  a.add(3,'我想再讨论一下')
  await until(()=>execute.length===2)
  let result
  for(let i=0;i<80;i++){
    result=await read(a,initial.revision)
    if(!result.pending)break
    await new Promise(resolve=>setTimeout(resolve,30))
  }
  assert.match(JSON.stringify(result.panel.pros),/增量供电/)
  assert.equal(result.panel.cons.length,0)
  assert.match(result.panel.overview,/电池/)
  assert.ok(result.panel.overviewRefs.length)
  assert.ok(result.panel.pros[0].parts[0].refs.some(n=>result.panel.citations[n-1].quote.includes('我采用增量供电')))
  assert.deepEqual(await read(a,result.revision),{unchanged:true})
  assert.equal((await read(b)).panel,null)
  await b('check')
  await b('import --consent')
  const second=await read(b)
  assert.equal(second.panel.pros.length,0)
  assert.match(JSON.stringify(second.panel.cons),/直连回路/)
  assert.ok(second.panel.citations.some(r=>r.turn===2 && r.quote.includes('我否决直连回路')))
  assert.equal(execute.length,3)
  assert.ok(!(await read(b,result.revision)).unchanged)
  console.log('PASS native fetch route, empty, tracking refresh, manual import, decisions, source quotes, session isolation')
  a.add(4,'我否决直连回路。理由是断电恢复困难。')
  await until(()=>execute.length===4)
  let latest
  for(let i=0;i<80;i++){
    latest=await read(a,result.revision)
    if(!latest.pending)break
    await new Promise(resolve=>setTimeout(resolve,30))
  }
  assert.ok(latest.panel.pros.length && latest.panel.cons.length)
  assert.ok(latest.panel.citations.some(r=>r.turn===4))
  console.log('PASS second incremental update, two columns of decisions')
  const select=(scope='session',flag='consent',effort='medium')=>
    'set '+scope+' '+encodeURIComponent(JSON.stringify({...chat,follow:true,effort}))+' --'+flag
  async function idle(run){
    for(let n=0;n<100;n++){
      const r=await read(run)
      if(!r.pending)return r
      await new Promise(done=>setTimeout(done,25))
    }
    assert.fail('did not finish')
  }
  const c=session(project,'我采用增量供电。理由是电池可更换。')
  live.set(c.id,c.session)
  await c(select('project'),'error')
  await c(select('session','continue'),'error')
  const before=execute.length
  assert.match(await c(select()),/已开启/)
  const old=await idle(c)
  assert.equal(old.track.active,true)
  assert.ok(old.panel.pros.length)
  assert.equal(execute.length,before+1)
  await c(select('session','continue','high'))
  await idle(c)
  assert.equal(execute.length,before+1)
  c.add(3,'我否决直连回路。理由是断电恢复困难。')
  const next=await idle(c)
  assert.ok(next.panel.cons.length)
  assert.equal(execute.length,before+2)
  await c('track stop')
  await c(select('session','continue'),'error')
  assert.equal((await idle(c)).track.active,false)
  const selectNative=(effort='high')=> 'set session '+encodeURIComponent(JSON.stringify({...nativeRoute,follow:true,effort}))+' --consent'
  const native=session(project,null,true,true,nativeRoute)
  live.set(native.id,native.session)
  await native(selectNative())
  native.add(1,'讨论供电')
  const firstNative=await idle(native)
  assert.equal(firstNative.track.active,true,firstNative.track.status)
  assert.equal(firstNative.panel.waitingForFeedback,true)
  if(process.env.ALOG_SAMPLE)writeFileSync(process.env.ALOG_SAMPLE,JSON.stringify([latest,second,firstNative]))
  native.add(2,'我采用增量供电。理由是电池可更换。')
  const accepted=await idle(native)
  assert.equal(execute.at(-1).provider,'deepseek-account')
  assert.equal(execute.at(-1).reasoningEffort,'high')
  assert.equal(accepted.panel.waitingForFeedback,false)
  assert.equal(accepted.panel.pros.length,1)
  assert.ok(!JSON.stringify(accepted).includes('HOST_ONLY'))
  const history=session(project,'我否决直连回路。理由是断电恢复困难。',false,true,nativeRoute)
  live.set(history.id,history.session)
  await history(selectNative())
  assert.equal((await idle(history)).panel.cons.length,1)
  for (const patch of [{model:'other'},{version:2},{kind:'unknown'},{stopReason:'length'},{provider:'other'}]){
    const bad=session(project,null,false,true,nativeRoute)
    Object.assign(bad.events.find(e=>e.type==='assistant/message').data.message.source.replayState.response,patch)
    await bad(selectNative(),'error')
  }
  const mixed=session(project,null,false,true,nativeRoute)
  mixed.events.find(e=>e.type==='request/header').data.header.config={provider:'liantong',model:'glm-5.2'}
  assert.match(await mixed(selectNative(),'error'),/liantong/)
  console.log('PASS DeepSeek native first turn, follow-up, replay, metadata mismatch and mixed provider')
  // A legacy chat may contain both a literal shortcut and a failed command.
  const legacy=session(project,null,true,true,nativeRoute)
  live.set(legacy.id,legacy.session)
  legacy.add(1,'@alog')
  legacy.add(2,'讨论供电')
  const commandId=randomUUID()
  legacy.append('command/run',{name:'alog',source:{kind:'user'},commandId})
  legacy.append('command/done',{commandId,kind:'error',text:'上次未完成'})
  const prior=execute.length
  assert.match(await legacy('check'),/deepseek-flash · high/)
  assert.equal(execute.length,prior)
  await legacy(selectNative('medium'),'error')
  await legacy(selectNative())
  assert.equal((await idle(legacy)).panel.waitingForFeedback,true)
  assert.equal(execute.length,prior)
  legacy.add(3,'我采用增量供电。理由是电池可更换。')
  const recoveredLegacy=await idle(legacy)
  assert.equal(recoveredLegacy.panel.citations[0].turn,3)
  assert.match(await legacy('show'),/已导入 3 轮.*已分析 1 组/)
  await legacy('handoff include --consent')
  const cite='handoff cite '+legacy.id+' 3 user'
  assert.ok((await legacy('handoff show')).includes(cite))
  assert.match(await legacy(cite),/我采用增量供电/)
  await legacy('handoff exclude')
  await legacy(cite,'error')
  await legacy('inherit')
  assert.equal((await idle(legacy)).track.active,false)
  assert.match(await legacy('track status'),/已暂停/)
  console.log('PASS native default, previous failure, shortcut gaps, show, handoff, citation and inherit')
  const firstCount=execute.length
  const empty=session(project,null,true,true)
  live.set(empty.id,empty.session)
  assert.match(await empty(select()),/等待首轮/)
  assert.equal((await idle(empty)).panel,null)
  empty.add(1,'开始设计')
  const first=await idle(empty)
  assert.equal(first.track.active,true,first.track.status)
  assert.equal(execute.length,firstCount)
  empty.add(2,'我采用增量供电。理由是电池可更换。')
  assert.ok((await idle(empty)).panel.pros.length)
  assert.equal(execute.length,firstCount+1)
  const recovered=session(project,'我否决直连回路。理由是断电恢复困难。',false,true)
  live.set(recovered.id,recovered.session)
  await recovered(select())
  const recoveredPanel=(await idle(recovered)).panel
  assert.equal(recoveredPanel.cons.length,1)
  assert.ok(!JSON.stringify(recoveredPanel).includes('HOST_ONLY'))
  const bad=session(project,null,false,true)
  bad.append('session-log-deepseek/delivery-accepted',{sessionId:bad.id,sessionFormatVersion:4,throughSeq:99999})
  assert.match(await bad(select(),'error'),/回执/)
  const unknown=session(project)
  unknown.append('future/event',{})
  assert.match(await unknown(select(),'error'),/future\/event/)
  console.log('PASS desktop metadata, command replay, history recovery, malformed receipt and unknown event')
  console.log('PASS existing + empty session, auto-import, dedup, stop, effort change')
  const interrupted=session(project,'我采用增量供电。理由是电池可更换。')
  live.set(interrupted.id,interrupted.session)
  let streaming=false,aborted=false
  beforeFinish=signal=>new Promise(resolve=>{
    streaming=true
    signal.addEventListener('abort',()=>{aborted=true;resolve()},{once:true})
  })
  await interrupted(select())
  await until(()=>streaming)
  assert.match(await interrupted('track stop'),/正在停止/)
  await until(()=>aborted)
  beforeFinish=null
  let status
  for(let i=0;i<100;i++){
    status=await interrupted('track status')
    if(!status.includes('正在停止'))break
    await new Promise(done=>setTimeout(done,20))
  }
  assert.match(status,/已停止/)
  await read(interrupted,null,/已停止.*导入尚未完成.*@alog/)
  await interrupted('check')
  await interrupted('track resume --consent')
  assert.equal((await idle(interrupted)).panel.pros.length,1)
  assert.match(await interrupted('show'),/已分析 1 组/)
  console.log('PASS stop during classification and resume without duplicate decisions')
  const gallery=join(root,'Gallery 展览')
  mkdirSync(gallery)
  const inherited=session(gallery,null,true,true,nativeRoute)
  const own=session(gallery,null,true,true,nativeRoute)
  for (const task of [inherited,own]){
    live.set(task.id,task.session)
    task.add(1,'周末画展如何预约？')
  }
  const setProject=effort=>selectNative(effort).replace('set session','set project').replace(' --consent','')
  await own(setProject('off'))
  assert.equal((await idle(inherited)).track,null)
  assert.match(await inherited('check'),/项目默认.* · off/)
  await inherited('track start --consent')
  await own(selectNative('low'))
  await idle(own)
  await own(setProject('max'))
  assert.equal((await idle(inherited)).track.active,false)
  assert.equal((await idle(own)).track.active,true)
  assert.match(await own('model'),/本会话.* · low/)
  await own('track stop')
  const pending=session(gallery,null,true,true,nativeRoute)
  live.set(pending.id,pending.session)
  let unblock
  verifyModel=()=>new Promise(resolve=>{unblock=resolve})
  const pendingStart=pending(selectNative(),'error')
  await until(()=>unblock)
  await pending('track stop')
  verifyModel=null
  unblock()
  assert.match(await pendingStart,/已取消/)
  assert.equal((await idle(pending)).track,null)
  console.log('PASS independent project, inherited preference, override, stop during picker validation')
} finally {
  rmSync(root,{recursive:true,force:true})
}
