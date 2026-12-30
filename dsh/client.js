// dsh web and Desktop use the same command popup anchored to the composer.
window.__ModuleLoader__.load({id:'dsh-alog', factory:require=>{
  const React = require('react')
  // The menu receives a React component at the host's requested size.
  function AlogIcon({size=16, className}) {
    return React.createElement('svg', {width:size,height:size,viewBox:'15 15.5 70 70',className,'aria-hidden':true},
      React.createElement('path', {transform:'translate(1.25 0)',fill:'#c5e7cf',d:'M20 23 H43 Q46 23 46 26 V42 H48 C52 42 55 45 55 49 C55 53 52 56 48 56 H46 V69 Q46 72 43 72 H20 Q17 72 17 69 V26 Q17 23 20 23 Z'}),
      React.createElement('path', {transform:'translate(-1.25 0)',fill:'#f3c6cf',d:'M57 29 H80 Q83 29 83 32 V75 Q83 78 80 78 H57 Q54 78 54 75 V61 C59 59 62 55 62 49 C62 43 59 39 54 37 V32 Q54 29 57 29 Z'}),
      React.createElement('path', {d:'M33.75 39 V56 M25.25 47.5 H42.25 M65.25 51 H75.5',fill:'none',stroke:'#353264',strokeWidth:'5',strokeLinecap:'round'}),
    )
  }
  const inject = ['sessions','slots','conversation','commandUi','modelDirectories','inputTriggers','remote','remote:commands']
  const el=React.createElement
  function Passage({text, refs, citations, overview=false}) {
    const [selected, select]=React.useState(null)
    const source=citations[selected-1]
    return el(React.Fragment,null,
      el('p',{className:overview?'intro':undefined},text,' ',...refs.map(n=>
        el('button',{key:n,type:'button','aria-label':'查看引文 '+n,'aria-expanded':selected===n,
          onClick:()=>select(n===selected?null:n)},n))),
      source && el('blockquote',null,
        el('strong',null,'第 '+source.turn+' 轮 · '+(source.role==='user'?'用户':'助手')),
        el('div',null,source.quote)))
  }
  function Decisions({data}) {
    if (data.waitingForFeedback)
      return el('p',{className:'quiet'},'已导入，等待下一轮用户反馈。')
    return ['pros','cons'].map(side=>{
      const accepted=side==='pros'
      return el('section',{key:side,className:side},
        el('h2',null,accepted?'+  ACCEPTED':'−  DECLINED'),
        accepted && data.overview && el(Passage,{text:data.overview,refs:data.overviewRefs,
          citations:data.citations,overview:true}),
        ...data[side].map((block,i)=>el('article',{key:i},el('h3',null,block.title),
          ...block.parts.map((part,j)=>el(Passage,{...part,key:j,citations:data.citations})))),
        !data[side].length && !(accepted && data.overview) &&
          el('p',{className:'quiet'},accepted?'还没有采纳的决定。':'还没有否决的方案。'))
    })
  }
  const styles=`
    .alog-dsh{height:100%;min-height:0;width:100%;overflow:auto;box-sizing:border-box;padding:20px 24px 36px;
      font:15px/1.63 system-ui,-apple-system,sans-serif;overflow-wrap:anywhere;scrollbar-width:thin}
    .alog-dsh .pros{--tone:#235537;--wash:#e8f3e6;--edge:#8bc59a}
    .alog-dsh .cons{--tone:#873b34;--wash:#fbeae5;--edge:#e4a299;margin-top:25px}
    @media(prefers-color-scheme:dark){
      .alog-dsh .pros{--tone:#b8e8bf;--wash:#24392b;--edge:#609971}
      .alog-dsh .cons{--tone:#ffc4bb;--wash:#432c2a;--edge:#be756c}
    }
    .alog-dsh section{color:var(--tone)}
    .alog-dsh h2{font:650 14px/1.5 system-ui;letter-spacing:.055em;margin:0 0 12px;color:inherit;white-space:pre}
    .alog-dsh article{background:var(--wash);border-left:2px solid var(--edge);border-radius:3px 7px 7px 3px;
      padding:10px 10px 10px 9px;margin:9px -10px 0}
    .alog-dsh h3{font-size:15px;font-weight:650;margin:0 0 4px;color:inherit}
    .alog-dsh p{margin:0;white-space:pre-wrap}
    .alog-dsh .intro{font-size:16px;margin-bottom:16px}
    .alog-dsh p+p{margin-top:8px}
    .alog-dsh button{background:color-mix(in srgb,currentColor 9%,transparent);border:0;color:inherit;
      font:550 12px system-ui;min-width:24px;min-height:24px;padding:0 5px;border-radius:6px;margin:0 2px;cursor:pointer}
    .alog-dsh button:is(:hover,[aria-expanded=true]){outline:1px solid currentColor}
    .alog-dsh blockquote{margin:9px 0 0;font-size:13px;border-top:1px solid var(--edge);padding:7px 0 0;white-space:pre-wrap}
    .alog-dsh .quiet{font-size:14px;opacity:.8}
    .alog-dsh footer{margin-top:22px;font-size:13px}
  `
  function Panel({readPanel,visible,signal}) {
    const [result,setResult]=React.useState(null)
    const [error,setError]=React.useState('')
    const [progress,setProgress]=React.useState('')
    const [reload,refresh]=React.useReducer(n=>n+1,0)
    React.useEffect(()=>{
      if(!visible || signal?.aborted) return
      const controller=new AbortController()
      let timer,revision
      function stop(){clearTimeout(timer);controller.abort()}
      signal?.addEventListener('abort',stop,{once:true})
      async function poll(){
        if(controller.signal.aborted)return
        try{
          const reply=await readPanel(revision,controller.signal)
          if(controller.signal.aborted)return
          if(!reply.ok)throw new Error(reply.error?.message || '读取失败')
          const value=reply.value
          if(value.pending){
            setProgress(value.track?.active?'正在整理本会话…':'正在读取本会话…')
            timer=setTimeout(poll,1200)
            return
          }
          setProgress('')
          if(!value.unchanged){
            revision=value.revision
            setResult(value)
          }
          setError('')
        }catch(err){
          if(controller.signal.aborted)return
          setProgress('')
          setError(err.message || '读取失败')
          timer=setTimeout(poll,15000)
          return
        }
        timer=setTimeout(poll,2500)
      }
      poll()
      return ()=>{signal?.removeEventListener('abort',stop);stop()}
    },[visible,signal,reload,readPanel])
    return el('div',{className:'alog-dsh'},el('style',null,styles),
      result?.panel ? el(Decisions,{key:result.revision,data:result.panel}) :
        !error && el('p',{className:'quiet'},progress || (result ?
          result.track?.active?'已开启追踪。完成两轮纯文本对话后，这里会显示已确认的决定。':
          result.track?.active===false?'本会话还没有导入记录。':
          '本会话还没有导入记录。输入 @alog，选择模型和思考强度，确认后自动补录并持续追踪。':'正在读取本会话…')),
      el('footer',null,
        result?.panel && progress && el('p',{role:'status'},progress),
        !error && !progress && result?.track?.active===false && el('p',{role:'status'},result.track.status),
        error && el('p',{role:'status'},(result?.panel?'当前显示上次摘要。':'')+error),
        el('button',{type:'button',onClick:()=>refresh()},error?'重试':'刷新')))
  }
  function Sidebar({sessionId,readPanel,useTabInfo}) {
    const {sidebar,tab,panel}=useTabInfo()
    return el(Panel,{key:sessionId,readPanel,visible:tab.visible && (sidebar.expanded || panel.isFloating),signal:tab.signal})
  }
  function mountPanel(ctx) {
    const id='dsh-alog',kind='alog'
    ctx.effect(()=>ctx.sidebarRightTabs.register({id,kind,priority:'extension',title:()=>'Alog',
      guide:[{id:kind,order:51,title:()=>'Alog',description:()=>'查看当前会话的决定与引文',icon:AlogIcon}]}))
    ctx.slots.inject('sidebar.right.pane.tab',()=>ctx.slots.register({
      name:'sidebar.right.pane.tab',key:id,inject:sessionId=>({sessionId,
        async readPanel(revision,signal) {
          const params=new URLSearchParams({sessionId})
          if(revision) params.set('revision',revision)
          const response=await fetch('api/alog.panel?'+params,{signal,cache:'no-store'})
          if(!response.ok)throw new Error('侧栏读取失败（HTTP '+response.status+'），请重启 dsh 后重试。')
          return response.json()
        }})
    },Sidebar))
    ctx.effect(()=>ctx.commandUi.register({name:'alogview',label:()=>'Alog',description:()=>'在右侧栏查看 Alog',
      icon:AlogIcon,available:s=>ctx.sessions.subagentAddress(s.sessionId)===undefined,
      ui:{kind:'action',run:s=>{ctx.sidebarRight.openTabIn(s.sessionId,kind)}}}))
  }
  function apply(ctx) {
    ctx.inject(['sidebarRightTabs','sidebarRight','connection'],mountPanel)
    const sessions=ctx.sessions, ui=ctx.commandUi
    const available = s => sessions.subagentAddress(s.sessionId)===undefined
    const popup = s => ui.popupFor(sessions.scope(s.sessionId))
    const valid = v => typeof v==='string' && /^[\w.][\w.:/@+-]{0,159}$/.test(v) && !/anthropic|claude/i.test(v)
    const options = async session => {
      const owner=session.sessionId
      const dir=await ctx.modelDirectories.directoryFor(owner).load()
      verify(owner,session)
      const result=[{id:'auto',label:'默认 · 跟随会话模型',detail:dir.current?.model || '随会话变化',follow:true}]
      for (const group of dir.groups) {
        if (!valid(group.id) || group.id==='liantong' || /anthropic|claude/i.test(group.name)) continue
        for (const model of group.models) {
          if (!valid(model.id) || /anthropic|claude/i.test(model.name)) continue
          result.push({id:JSON.stringify([group.id,model.id]),label:model.name,detail:group.name,
            model:model.id,provider:group.id,levels:model.reasoning?.efforts?.map(e=>e.id)||[],
            defaultEffort:model.reasoning?.defaultEffort,follow:false})
        }
      }
      const current=result.find(r=>!r.follow && r.model===dir.current?.model && r.provider===dir.current?.provider)
      if (current) result[0]={...current,...result[0]}
      else result.shift()
      return result.map(row=>({...row,owner}))
    }
    function verify(owner, session) {
      if (!owner || session?.sessionId!==owner || !available(session))
        throw new Error('会话已变化，请在目标会话重新选择。')
    }
    const segmentFor = (s, fallback) => popup(s).binding?.segment ?? fallback
    const entryName = scope => scope === 'project' ? 'alogproj' : 'alog'
    const entries = [
      {name:'alog', icon:AlogIcon, description:'Alog · 选择模型，补录并追踪当前会话'},
      {name:'alogproj', icon:AlogIcon, description:'AlogProj · 项目默认模型与思考强度'}
    ]
    function picker(scope, original, owner) {
      const title = scope==='project'?'Alog 项目默认':'Alog 当前会话'
      const name = entryName(scope)
      return {kind:'popupSelect',searchLabels:()=>({placeholder:title+' · 1/2 选择模型',empty:'没有可选模型',noResults:'未找到模型'}),
        options:async s=>{
          if(owner) verify(owner,s)
          return options(s)
        },
        onSelect:async (row,s)=>{
          const id=owner || row.owner
          verify(id,s)
          if (row.owner!==id) throw new Error('模型列表已失效，请重新选择。')
          if (!row.model) throw new Error('当前会话的模型不可用或来源受限，请单独选择。')
          const segment=segmentFor(s,original)
          const efforts=row.levels.length?[...new Set(row.levels.filter(level=>valid(level) && level!=='back'))]:['provider']
          const preferred=efforts.includes('medium')?'medium':row.defaultEffort
          const preferredIndex=efforts.indexOf(preferred)
          if (preferredIndex>0) {
            efforts.splice(preferredIndex,1)
            efforts.unshift(preferred)
          }
          const choices=efforts.map(id=>({id,label:id==='provider'?'使用模型自身设置':
            id===preferred?'默认 · '+id:id}))
          choices.push({id:'back',label:'← 返回模型选择'})
          if (scope==='session') {
            let track
            try {
              const response=await fetch('api/alog.panel?'+new URLSearchParams({sessionId:id,mode:'status'}),
                {cache:'no-store',signal:AbortSignal.timeout(3000)})
              if(response.ok) track=(await response.json()).value?.track
            } catch { /* No active selection was confirmed. Keep the confirmation step. */ }
            verify(id,s)
            const continuing=track?.active && track.provider===row.provider && track.model===row.model
            for (const option of choices) {
              if (option.id==='back' || !efforts.includes(option.id)) continue
              if (!continuing) option.confirmation={
                title:'开启本会话的 Alog 追踪？',
                description:'补录本会话已完成的纯文本对话，并持续整理新轮次。原话保存在本机，脱敏片段会发送至 '+row.provider+' / '+row.model+'（'+option.id+'），可能产生 API 费用。可用 /alog track stop 停止。',
                acknowledgeLabel:'同意处理本会话已有和后续的对话',
                cancelLabel:'取消',confirmLabel:'开启并查看侧栏'
              }
            }
          }
          popup(s).open(name,{kind:'popupSelect',
            searchLabels:()=>({placeholder:title+' · 2/2 思考强度 · '+row.model,empty:'没有可选强度',noResults:'未找到强度'}),
            options:async()=>choices,
            onSelect:async (choice,current=s)=>{
              verify(id,s)
              verify(id,current)
              if (choice.id==='back') return open(s,scope,segment)
              if (!efforts.includes(choice.id)) throw new Error('请选择模型支持的思考强度。')
              const data=encodeURIComponent(JSON.stringify({provider:row.provider,model:row.model,follow:row.follow,effort:choice.id}))
              const option=choices.find(item=>item.id===choice.id)
              if (!option) throw new Error('请重新选择思考强度。')
              const flag=scope==='project'?'':option.confirmation?' --consent':' --continue'
              const reply=await ctx.remote.commands.execute(id,'/alog set '+scope+' '+data+flag,[])
              if (!reply.ok || !reply.value) throw new Error('会话尚未就绪，请打开项目会话后重试。')
              if (reply.value.result.kind!=='success') throw new Error(reply.value.result.text)
              verify(id,current)
              ui.notifyExecuted?.(id,'alog',reply.value.result)
              if (scope==='session') ctx.get('sidebarRight')?.openTabIn(id,'alog')
            }
          },s,segment)
        }
      }
    }
    function open(session,scope,segment) {
      if (!available(session)) return
      popup(session).open(entryName(scope),picker(scope,segment,session.sessionId),session,segment)
    }
    ctx.effect(()=>ui.decorate({name:'alog',icon:AlogIcon,available,ui:picker('session',{via:'enter',token:'/alog'})}))
    ctx.effect(()=>ctx.inputTriggers.registerSource({
      trigger:'@',name:'alog',
      candidates:async (s,q)=>q.position==='leading' && available(s) && q.query
        ? entries.filter(item=>item.name.startsWith(q.query.toLowerCase())):[],
      onPick:pick=>{
        if (!entries.some(item=>item.name===pick.candidate.name)) return
        open(pick.session,pick.candidate.name==='alogproj'?'project':'session',{via:'menu',span:pick.span})
        return 'handled'
      }
    }))
    // dsh adjudicates slash commands only. Handle exact, standalone @ messages
    // on this editor alone. Leave quotes, IME composition, and ordinary prose alone.
    function Shortcut({shell,sessionId}) {
      React.useEffect(()=>{
        let card
        const listener=e=>{
          if (e.type==='click') {
            const button=e.target.closest?.('button[aria-label]')
            if (!button || !/^(发送消息|Send message)$/i.test(button.getAttribute('aria-label'))) return
          } else if (e.key!=='Enter'||e.shiftKey||e.altKey||e.ctrlKey||e.metaKey||e.isComposing||e.keyCode===229) return
          const state=shell.state.getSnapshot(), token=state.draft.trim()
          const match=/^@alog(proj|[ \t]+project)?$/i.exec(token)
          if (!match || state.attachmentIds.length || state.occurrences.length || state.claim) return
          const s={sessionId}
          if (!available(s) || popup(s).state.getSnapshot().open) return
          e.preventDefault()
          e.stopImmediatePropagation()
          ctx.inputTriggers.sessionOf(sessions.scope(sessionId)).dismiss()
          open(s,match[1]?'project':'session',{via:'enter',token})
        }
        return shell.editor.registerRootListener((root,prev)=>{
          prev?.removeEventListener('keydown',listener,true)
          root?.addEventListener('keydown',listener,true)
          card?.removeEventListener('click',listener,true)
          card=root?.closest('[class$="_card"]')
          card?.addEventListener('click',listener,true)
        })
      },[shell,sessionId])
      return null
    }
    ctx.slots.inject('conversation.input.overlay',()=>ctx.slots.register({
      name:'conversation.input.overlay',id:'alog-model-shortcut',order:2,
      inject:sessionId=>({sessionId,shell:ctx.conversation.input.for(sessions.scope(sessionId))})
    },Shortcut))
  }
  return {apply,inject}
}})
