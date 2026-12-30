// Local DOM harness. Exercises the shipped module, not a second rendering.
const React=require('react'),{JSDOM}=require('jsdom'),assert=require('node:assert/strict')
const fs=require('node:fs'),{resolve}=require('node:path')
const [a,b,firstTurn]=JSON.parse(fs.readFileSync(process.argv[3]))
const dom=new JSDOM('<main></main>')
const doc=dom.window.document
Object.assign(global,{window:dom.window,document:doc,IS_REACT_ACT_ENVIRONMENT:true})
const {createRoot}=require('react-dom/client')
const root=createRoot(doc.querySelector('main'))
let plugin,def,Body,slot,action,opened,first=true,deferred,callCount=0
const data={a,b}
window.__ModuleLoader__={load({factory}){plugin=factory(()=>React)}}
const live=new Map(['a','b'].map(id=>[id,{id}]))
const dispatcher=process.env.DSH_DISPATCHER ? new (require(process.env.DSH_DISPATCHER))() : null
let route, simulateFailure=true
const register=r=>{
  route=r
  if(dispatcher)dispatcher.registerFetchRoute({effect:fn=>fn()},r)
}
global.fetch=async (url,init)=>{
  callCount++
  const request=new Request(new URL(url,'https://desktop.invalid/'),init)
  assert.equal(request.method,'GET')
  assert.equal(new URL(request.url).pathname,route.path)
  if(simulateFailure){simulateFailure=false;return new Response(null,{status:405})}
  if(dispatcher)return dispatcher.createSharedFetchHandler('/api').fetch(request,{principal:{kind:'owner'}})
  return route.fetch(request)
}
const ctx={
 sessions:{subagentAddress:()=>undefined},
 effect:fn=>fn(),inject:(_,fn)=>fn(ctx),
 sidebarRightTabs:{register:x=>{def=x}},sidebarRight:{openTabIn:(...x)=>{opened=x}},
 slots:{inject:(n,fn)=>fn(),register:(x,Component)=>{if(x.name==='sidebar.right.pane.tab'){slot=x;Body=Component}}},
 commandUi:{register:x=>{action=x},decorate(){}},inputTriggers:{registerSource(){}}
}
const click=async el=>React.act(async()=>{el.click()})
async function run(){
 await import(require('node:url').pathToFileURL(resolve(process.argv[2],'client.js')))
 const {mountSidebar}=await import(require('node:url').pathToFileURL(resolve(process.argv[2],'sidebar.js')))
 const changed=mountSidebar({
   sessions:live,inject:(deps,cb)=>cb({connection:{fetch:{register}}})
 },async session=>{
    if(deferred)return deferred
    if(first){first=false;return {ok:true,panel:null}}
    return {ok:true,panel:data[session.id].panel}
 },()=>false)
 plugin.apply(ctx)
 assert.equal(slot.key,def.id);assert.equal(def.guide[0].title(),'Alog')
 assert.equal(action.name,'alogview');action.ui.run({sessionId:'a'});assert.deepEqual(opened,['a','alog'])
 const tab={visible:true,signal:new AbortController().signal}
 const show=(id)=>React.act(async()=>root.render(React.createElement(Body,{...slot.inject(id),useTabInfo:()=>({tab,sidebar:{expanded:true},panel:{isFloating:false}})})))
 await show('a')
 assert.match(doc.querySelector('[role=status]').textContent,/405/)
 await click(doc.querySelector('footer button'))
 assert.match(doc.body.textContent,/没有导入/)
 data.a=firstTurn
 await click(doc.querySelector('footer button'))
 assert.match(doc.body.textContent,/已导入，等待下一轮用户反馈/)
 assert.equal(doc.querySelectorAll('h2').length,0)
 data.a=a
 changed(live.get('a'))
 await React.act(async()=>{await new Promise(done=>setTimeout(done,2600))})
 assert.equal(doc.querySelectorAll('h2').length,2)
 assert.match(doc.querySelector('.intro').textContent,/电池/)
 assert.equal(doc.querySelector('header'),null)
 assert.equal(doc.querySelector('.intro').closest('article'),null)
 await click(doc.querySelector('.pros article button'))
 assert.match(doc.querySelector('blockquote').textContent,/第 2 轮.*我采用增量供电/)
 await click(doc.querySelector('.pros article button'))
 assert.equal(doc.querySelector('blockquote'),null)
 let finish
 deferred=new Promise(done=>{finish=done})
 await click(doc.querySelector('footer button'))
 deferred=null
 await show('b')
 await React.act(async()=>finish({ok:true,panel:a.panel}))
 assert.equal(doc.querySelector('.pros article'),null)
 assert.match(doc.querySelector('.cons article').textContent,/直连回路/)
 await click(doc.querySelector('.cons article button'))
 assert.match(doc.querySelector('blockquote').textContent,/我否决直连回路/)
 const calls=callCount
 tab.visible=false;await show('a')
 assert.equal(callCount,calls)
 console.log('PASS React + GET dispatch + 405 retry: tab, slash action, auto-refresh, overview, citations, late reply, hidden tab')
}
run().finally(()=>{React.act(()=>root.unmount());dom.window.close()})
