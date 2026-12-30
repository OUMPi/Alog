// Drive the actual bundled popup callbacks with a synthetic dsh editor.
import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

let plugin, source, shortcut, listener, trigger
const session = {sessionId:'test'}
const state = {draft:'', attachmentIds:[], occurrences:[]}
const opened = [], writes = []
const popup = {
  open(name,menu,s,segment) { opened.push({name,menu,segment}) },
  state:{getSnapshot:()=>({open:false})}
}
const editor = {registerRootListener(cb) {
  cb({closest:()=>null, addEventListener(type,handler){if(type==='keydown')listener=handler}},null)
}}
globalThis.window = {__ModuleLoader__:{load({factory}) {
  plugin=factory(()=>({useEffect:fn=>fn()}))
}}}
await import(pathToFileURL(resolve(process.argv[2],'client.js')))
assert.ok(plugin.inject.includes('remote:commands'))
assert.ok(!plugin.inject.includes('remote.commands'))
const model = {id:'one',name:'One',reasoning:{efforts:[{id:'high'},{id:'medium'}]}}
const directory = {groups:[{id:'local',name:'local',models:[model]}],current:{provider:'local',model:'one'}}
const panels=[]
let currentTrack=null
globalThis.fetch=async url=>{
  assert.match(url,/mode=status/)
  return Response.json({ok:true,value:{track:currentTrack}})
}
plugin.apply({
  get:key=>key==='sidebarRight'?{openTabIn:(...args)=>panels.push(args)}:null,
  inject(){},
  sessions:{scope:id=>id,subagentAddress:id=>id==='child'?'child':undefined},
  commandUi:{popupFor:()=>popup, decorate:def=>{trigger=def}},
  slots:{inject:(_,cb)=>cb(),register:(_,component)=>{shortcut=component}},
  inputTriggers:{registerSource:def=>{source=def},sessionOf:()=>({dismiss(){}})},
  modelDirectories:{directoryFor:()=>({load:async()=>directory})},effect:cb=>cb(),
  remote:{commands:{execute:async(id,line)=>{
    writes.push(line)
    return {ok:true,value:{result:{kind:'success'}}}
  }}}
})
shortcut({sessionId:session.sessionId, shell:{state:{getSnapshot:()=>state},editor}})
const choices = (query,position='leading',s=session)=>source.candidates(s,{position,query})
assert.equal(trigger.name,'alog')
assert.deepEqual((await choices('alog')).map(o=>o.name),['alog','alogproj'])
for (const q of ['alogp','alogpr','alogpro','ALOGPROJ'])
  assert.deepEqual((await choices(q)).map(o=>o.name),['alogproj'])
assert.deepEqual(await choices('alogproject'),[])
assert.deepEqual(await choices('alogproj','inline'),[])
assert.deepEqual(await choices('alogproj','leading',{sessionId:'child'}),[])
for (const entry of await choices('alog')) {
  const scope=entry.name==='alogproj'?'project':'session'
  assert.equal(source.onPick({session,candidate:entry,span:[0,9]}),'handled')
  const menu=opened.at(-1).menu
  assert.equal(opened.at(-1).name,entry.name)
  assert.match(menu.searchLabels().placeholder,scope==='project'?/项目默认/:/当前会话/)
  const [follow,fixed]=await menu.options(session)
  assert.equal(follow.follow,true)
  await menu.onSelect(scope==='project'?fixed:follow,session)
  assert.equal(opened.at(-1).name,entry.name)
  const levels=opened.at(-1).menu
  const options=await levels.options()
  assert.deepEqual(options.map(o=>o.id),['medium','high','back'])
  assert.equal(Boolean(options[0].confirmation),scope==='session')
  if(scope==='session')assert.match(options[0].confirmation.description,/API 费用/)
  assert.equal(options[2].confirmation,undefined)
  const before=writes.length
  await levels.onSelect(options[2])
  assert.equal(writes.length,before)
  assert.equal(opened.at(-1).name,entry.name)
  await menu.onSelect(scope==='project'?fixed:follow,session)
  await opened.at(-1).menu.onSelect(options[scope==='project'?1:0])
  const [cmd,op,saved,payload]=writes.at(-1).split(' ')
  assert.deepEqual([cmd,op,saved],['/alog','set',scope])
  assert.equal(writes.at(-1).endsWith(' --consent'),scope==='session')
  assert.deepEqual(panels,[['test','alog']])
  const selection=JSON.parse(decodeURIComponent(payload))
  assert.equal(selection.effort,scope==='project'?'high':'medium')
  assert.equal(selection.follow,scope==='session')
}
function enter(text,extra={}) {
  state.draft=text
  let handled=false
  listener({key:'Enter',preventDefault(){handled=true},stopImmediatePropagation(){}, ...extra})
  return handled ? opened.at(-1).name : null
}
assert.equal(enter('@alog'),'alog')
for (const q of ['@alogproj','@AlogProj','@alog project']) assert.equal(enter(q),'alogproj')
for (const q of ['讨论 @alogproj','@alogproject','@alogproj off','@alogproj high']) assert.equal(enter(q),null)
assert.equal(enter('@alogproj',{isComposing:true}),null)
state.attachmentIds.push('fixture')
assert.equal(enter('@alogproj'),null)
assert.equal(writes.length,2)
console.log('PASS @alog, @alogproj, legacy, filtering, scope, back, medium, high, editor guards')

// Interleaving two input scopes must never redirect a pending choice.
for(const step of ['model','effort','mutated']){
  const initial={sessionId:'first'},other={sessionId:'second'}
  const item=(await choices('alogproj','leading',initial))[0]
  source.onPick({session:initial,candidate:item,span:[0,9]})
  const menu=opened.at(-1).menu
  const [follow]=await menu.options(initial)
  const before=writes.length
  if (step==='model') await assert.rejects(menu.onSelect(follow,other))
  else {
    await menu.onSelect(follow,initial)
    if(step==='mutated') initial.sessionId=other.sessionId
    const levels=opened.at(-1).menu
    await assert.rejects(levels.onSelect((await levels.options())[0],step==='effort'?other:initial))
  }
  assert.equal(writes.length,before)
}
console.log('PASS switched and mutated session guards')

const first = trigger.ui
assert.match(first.searchLabels().placeholder, /1\/2 选择模型/)
const [,modelRow] = await first.options(session)
await first.onSelect(modelRow,session)
const second = opened.at(-1).menu
assert.match(second.searchLabels().placeholder, /2\/2 思考强度/)
await second.onSelect((await second.options()).find(x=>x.id==='high'),session)
assert.match(writes.at(-1), /^\/alog set session /)
console.log('PASS /alog -> model -> effort -> session')

currentTrack={active:true,provider:'local',model:'one'}
await first.onSelect(modelRow,session)
const again=opened.at(-1).menu
const medium=(await again.options())[0]
assert.equal(medium.confirmation,undefined)
await again.onSelect(medium,session)
assert.match(writes.at(-1),/ --continue$/)
currentTrack.model='other'
await first.onSelect(modelRow,session)
assert.ok((await opened.at(-1).menu.options())[0].confirmation)
console.log('PASS confirmation, auto-open, project preference only, model change')

currentTrack=null
for (const [ids,defaultEffort,expected] of [
  [['off','low','high','max'],'high',['high','off','low','max']],
  [['off'],'off',['off']],
  [['low','medium','high'],'high',['medium','low','high']],
  [['off','low','low'],'high',['off','low']],
  [[],undefined,['provider']]
]) {
  model.reasoning={defaultEffort,efforts:ids.map(id=>({id}))}
  const [follow]=await first.options(session)
  await first.onSelect(follow,session)
  const levels=opened.at(-1).menu
  const rows=await levels.options()
  assert.deepEqual(rows.map(r=>r.id),[...expected,'back'])
  assert.ok(rows.slice(0,-1).every(r=>r.confirmation))
  if (!ids.includes('medium')) await assert.rejects(levels.onSelect({id:'medium'},session))
}
directory.current=null
assert.equal((await first.options(session)).length,1)
directory.groups=[]
assert.deepEqual(await first.options(session),[])
console.log('PASS native effort catalog, off-only, no controls, missing current and empty catalog')
