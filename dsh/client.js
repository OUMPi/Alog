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
  const inject = ['sessions','slots','conversation','commandUi','modelDirectories','inputTriggers','remote','remote.commands']
  function apply(ctx) {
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
            model:model.id,provider:group.id,levels:model.reasoning?.efforts?.map(e=>e.id)||[],follow:false})
        }
      }
      const current=result.find(r=>!r.follow && r.model===dir.current?.model && r.provider===dir.current?.provider)
      if (current) result[0]={...current,...result[0]}
      return result.map(row=>({...row,owner}))
    }
    function verify(owner, session) {
      if (!owner || session?.sessionId!==owner || !available(session))
        throw new Error('会话已变化，请在目标会话重新选择。')
    }
    const segmentFor = (s, fallback) => popup(s).binding?.segment ?? fallback
    const entryName = scope => scope === 'project' ? 'alogproj' : 'alog'
    const entries = [
      {name:'alog', icon:AlogIcon, description:'Alog · 当前会话模型与思考强度'},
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
          const efforts=row.levels.length?row.levels:['provider']
          const choices=[{id:'medium',label:'默认 · medium',detail:efforts.includes('medium')?'中':'此模型不支持'}]
          for (const level of efforts) if (level!=='medium' && valid(level))
            choices.push({id:level,label:level==='provider'?'使用模型自身设置':level})
          choices.push({id:'back',label:'← 返回模型选择'})
          popup(s).open(name,{kind:'popupSelect',
            searchLabels:()=>({placeholder:title+' · 2/2 思考强度 · '+row.model,empty:'没有可选强度',noResults:'未找到强度'}),
            options:async()=>choices,
            onSelect:async (choice,current=s)=>{
              verify(id,s)
              verify(id,current)
              if (choice.id==='back') return open(s,scope,segment)
              if (!efforts.includes(choice.id)) throw new Error('该模型不支持 medium，请选择下方支持的选项。')
              const data=encodeURIComponent(JSON.stringify({provider:row.provider,model:row.model,follow:row.follow,effort:choice.id}))
              const reply=await ctx.remote.commands.execute(id,'/alog set '+scope+' '+data,[])
              if (!reply.ok || !reply.value) throw new Error('会话尚未就绪，请打开项目会话后重试。')
              if (reply.value.result.kind!=='success') throw new Error(reply.value.result.text)
              ui.notifyExecuted?.(id,'alog',reply.value.result)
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
