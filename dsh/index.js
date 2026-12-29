import {localCommand} from './host.js'
import {homedir} from 'node:os'
import {join, isAbsolute} from 'node:path'
import {createHash, randomUUID} from 'node:crypto'
import {mkdir, realpath, readFile, writeFile, rename, lstat, unlink} from 'node:fs/promises'

export const name = 'command-alog'
export const inject = ['commands', 'sessions', 'llm']
const reply = (text, kind='success') => ({kind, text})
const fail = text => reply(text, 'error')
const sessionId = /^session-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/
const label = r => r.provider + ' / ' + r.model + ' · ' + r.effort
const validName = s => typeof s === 'string' && /^[\w.][\w.:/@+-]{0,159}$/.test(s) && !/anthropic|claude/i.test(s)
const tracking = ['track start --consent','track stop','track status','track resume --consent']
const handoffs = ['handoff include --consent','handoff exclude','handoff show']
const usage = [
  '@alog  选择当前会话的模型和思考强度。',
  '@alogproj  选择当前项目的默认模型和思考强度。',
  '/alog inherit  取消会话覆盖，恢复项目默认设置。',
  '/alog check  在本机核对会话和模型。',
  '/alog import --consent  授权本次导入。原话保存在本机，脱敏片段交给所选 dsh API，可能计费。',
  '/alog show  查看已导入轮次和文档位置。',
  '/alog track start --consent  按已核对的模型持续导入本会话。下一次正常结束时导入已完成的轮次，脱敏内容交给该 API，可能计费。',
  '/alog track stop | status | resume --consent  停止、查看或重新授权。宿主重启后须重新检查并授权。',
  '/alog handoff include --consent | exclude | show  授权本会话已导入历史进入同项目交接、移除或查看。',
  '/alog handoff cite <会话编号> <轮次> <user|assistant>  查看有效引文原话。'
].join('\n')

export function projectKey(cwd) {
  const key = cwd.replace(/[/\\:]+/g, '-').replace(/[^A-Za-z0-9._-]/g,
    ch => '~' + ch.charCodeAt(0).toString(16).toUpperCase().padStart(4, '0'))
  return '--' + (key.replace(/^-+/, '') || 'root').slice(0, 251) + '--'
}

async function preferences(h, scope, value, verify) {
  const dir = join(homedir(), '.open-loop-tracker', 'dsh-settings')
  const key = createHash('sha256').update(JSON.stringify([h.cwd, scope === 'project' ? null : h.id])).digest('hex')
  const path = join(dir, key + '.json')
  if (value !== undefined) await mkdir(dir, {recursive:true, mode:0o700})
  try {
    if (await realpath(dir) !== dir || (await lstat(dir)).mode & 0o077) throw new Error('invalid preferences')
    if (value === null) { verify(); await unlink(path); return }
    if (value !== undefined) {
      const tmp = join(dir, randomUUID()+'.tmp')
      try {
        await writeFile(tmp, JSON.stringify(value), {flag:'wx', mode:0o600})
        verify()
        await rename(tmp, path)
      } finally { await unlink(tmp).catch(()=>{}) }
      return
    }
    const info = await lstat(path)
    if (!info.isFile() || info.size>2048 || info.mode & 0o077) throw new Error('invalid preferences')
    const saved = JSON.parse(await readFile(path, 'utf8'))
    if (!saved || typeof saved.follow !== 'boolean' || !validName(saved.effort)) throw new Error('invalid preferences')
    return saved
  } catch (err) {
    if (err.code !== 'ENOENT' || value) throw err
    return undefined
  }
}

async function effective(agent) {
  const h = agent.session.header
  const own = await preferences(h, 'session')
  const project = own ? undefined : await preferences(h,'project')
  const item = own || project || {follow:true, effort:'medium'}
  const {provider,model} = (item.follow ? agent.model?.current?.() : item) || {}
  return {provider,model,effort:item.effort,source:(own?'本会话':project?'项目默认':'默认')+(item.follow?' · 跟随会话':'')}
}

async function validate(llm, route, signal) {
  const {provider,model,effort} = route
  // On this installation liantong uses a protocol excluded by the Alog importer.
  if (!validName(provider) || !validName(model) || !validName(effort) || provider.toLowerCase() === 'liantong')
    return '当前来源或协议不适用。请在受支持的会话中选择模型。'
  try {
    const info = await llm.resolveModelInfo(provider,model,signal)
    if (!info || /anthropic|claude/i.test([info.name,info.api,info.provider].join(' '))) return '该来源不在许可范围内。'
    const levels = info.reasoning?.efforts?.map(e=>e.id) || []
    if (levels.length ? !levels.includes(effort) : effort !== 'provider')
      return '模型不支持该思考强度，请返回选择其他强度。'
    const resolved = await llm.resolveCallConfig({provider,model,...(effort==='provider'?{}:{reasoningEffort:effort})},signal)
    if (/anthropic|claude/i.test(resolved.api ?? '')) return '该来源不在许可范围内。'
    if (resolved.provider !== provider || resolved.model !== model || (resolved.reasoningEffort ?? 'provider') !== effort)
      return '模型或强度已变化，请重新选择。'
  } catch { return '所选 dsh 模型已不可用，请重新选择。' }
}

function sessionFile(h) {
  const dshHome = process.env.DSH_HOME || join(homedir(), '.dsh')
  if (!isAbsolute(dshHome)) throw new Error('invalid dsh home')
  return join(dshHome, 'sessions', projectKey(h.cwd), h.id, 'session.v4.jsonl.zstd')
}

export function apply(ctx) {
  const busy = new Set(), checked = new WeakMap(), tracks = new Map()
  const pending = new Map(), disposed = new WeakSet()
  function pause(track, status) {
    track.controller.abort()
    track.status = status
  }
  function schedule(track) {
    if (!track.next || track.running || busy.has(track.h.id) || track.controller.signal.aborted) return
    track.running = true
    const boundary = track.next
    track.next = null
    const signal = track.controller.signal
    const verify = async () => {
      signal.throwIfAborted()
      track.verify()
      if (tracks.get(track.h.id)!==track || JSON.stringify(await effective(track.agent))!==track.key)
        throw new Error('route changed')
      signal.throwIfAborted()
      track.verify()
    }
    // Return from the host observer before save, decode or inference.
    setImmediate(async () => {
      try {
        await verify()
        const unavailable = await validate(ctx.llm,track.route,signal)
        if (unavailable) throw new Error(unavailable)
        await verify()
        if (!await ctx.sessions.flush(track.session)) throw new Error('snapshot unavailable')
        await verify()
        const h = track.h
        const result = await localCommand(['track ingest',sessionFile(h),h.cwd,h.id,'',String(h.createdAt),...boundary.map(String)],
          track.route,ctx.llm,signal,verify)
        if (!result.ok) pause(track, '本次未完成，请核对来源后重新授权。'+result.text)
        else if (!signal.aborted) {
          track.through = boundary[0]
          track.status = '持续追踪开启。'+result.text
        }
      } catch {
        if (!signal.aborted) pause(track, '来源、模型或会话无法核实，已暂停。请检查后重新授权。')
      } finally {
        track.running = false
        schedule(track)
      }
    })
  }
  let supportsEvents = false
  if (typeof ctx.on === 'function') {
    try {
      ctx.on('session/disposed', session => {
        disposed.add(session)
        checked.delete(session)
        if (pending.get(session.id)?.session===session) pending.delete(session.id)
        const track = tracks.get(session?.id)
        if (track?.session === session) {
          pause(track,'会话已关闭。')
          tracks.delete(session.id)
        }
      })
      ctx.on('session/event', (session, event) => {
        const track = tracks.get(session?.id)
        if (!track || track.session !== session || track.controller.signal.aborted || event?.type !== 'turn/end') return
        if (![event.seq,event.time,event.data?.turn].every(Number.isSafeInteger) ||
            event.seq < 0 || !event.data?.reason) {
          pause(track,'结束事件无法验证，已暂停。')
          return
        }
        if (event.data.reason.kind !== 'completed') return
        if (event.seq <= track.through) return
        if (!track.next || event.seq > track.next[0]) track.next = [event.seq,event.time,event.data.turn]
        schedule(track)
      })
      supportsEvents = true
    } catch {}
  }
  ctx.commands.register({
    definitionId:'dsh-alog', name:'alog', description:'Alog · 按次导入、追踪与交接',
    input:{hint:'[check | import --consent | show | track | handoff | inherit | help]'},recordInput:false,
    async handler({agent, rawInput, commandId, signal, attachments}) {
      if (process.env.CLAUDECODE || process.env.CLAUDE_CODE_ENTRYPOINT ||
          /anthropic|claude/i.test(process.env.CODEX_INTERNAL_ORIGINATOR_OVERRIDE || ''))
        return fail('此客户端不在许可范围内。')
      const action = (rawInput ?? '').trim()
      if (attachments?.length) return fail('此命令不接收附件。')
      const pick = /^set (project|session) (\S{1,1536})$/.exec(action)
      const cite = /^handoff cite (session-[0-9a-f-]{36}) ([1-9][0-9]{0,5}) (user|assistant)$/.exec(action)
      if (!pick && !cite && !['','help','model','check','show','import --consent','inherit',...tracking,...handoffs].includes(action))
        return fail('未导入。\n' + usage)
      const session = agent?.session, h = {...session?.header}
      if (h?.version !== 4 || h.id!==session.id || !sessionId.test(h.id) || !h.cwd || !isAbsolute(h.cwd) ||
          h.isSeeded!==false || h.origin || h.parentSession || (h.delegationDepth ?? 0)!==0 ||
          session.inheritedEventCount || !commandId || signal?.aborted)
        return fail('仅支持由用户直接开启的本地主会话。')
      const verifySource = () => {
        const live=session.header
        if (disposed.has(session) || session!==agent.session || session.id!==h.id || session.inheritedEventCount ||
            ['id','createdAt','cwd','version','origin','parentSession','isSeeded','delegationDepth'].some(k=>live?.[k]!==h[k]))
          throw new Error('session changed')
      }
      const verify = () => {
        if (signal?.aborted) throw new Error('cancelled')
        verifySource()
      }
      const active = tracks.get(h.id)
      if (action==='track stop') {
        verify()
        pending.delete(h.id)
        checked.delete(session)
        if (active) pause(active,'已停止，保留已提交历史。')
        return reply('持续追踪已关闭。')
      }
      if (action==='track status') return reply(active?.status ?? '持续追踪关闭。')
      if (busy.has(h.id) || active?.running) return fail('本会话正在处理，请稍后重试。')
      busy.add(h.id)
      const request = tracking.includes(action) ? {session} : null
      if (request) pending.set(h.id,request)
      try {
        if (pick) {
          const {provider,model,effort,follow} = JSON.parse(decodeURIComponent(pick[2]))
          const route = {provider,model,effort}
          const unavailable = await validate(ctx.llm,route,signal)
          if (unavailable) return fail(unavailable)
          const models = await ctx.llm.listModels(provider)
          const chat = agent.model?.current?.()
          if (typeof follow!=='boolean' || !models.some(m=>m.id===model && m.provider===provider) ||
              (follow && (chat?.provider!==provider || chat?.model!==model)) || signal?.aborted)
            return fail('模型列表或聊天选择已变化，请重新打开。')
          await preferences(h,pick[1],follow ? {follow,effort} : {...route,follow},verify)
          checked.delete(session)
          return reply((pick[1]==='project'?'项目默认':'本会话')+' · '+(follow?'跟随会话 · ':'')+label(route)+'。仅保存设置，未导入。')
        }
        if (action==='inherit') {
          await preferences(h,'session',null,verify)
          checked.delete(session)
        }
        if (action.startsWith('handoff ')) {
          const op = cite ? 'handoff cite' : action.replace(' --consent','')
          verify()
          if (op==='handoff include' && !await ctx.sessions.flush(session))
            return fail('当前会话未保存，请稍后重试。')
          verify()
          const {ok,text} = await localCommand([op,sessionFile(h),h.cwd,h.id,commandId,String(h.createdAt),...(cite?cite.slice(1):[])],null,null,signal,verify)
          verify()
          return ok ? reply(text) : fail(text)
        }
        const route = await effective(agent)
        const key = JSON.stringify(route)
        const description = route.source+' · '+label(route)
        if (['','help','model','inherit'].includes(action)) return reply(description+'\n'+usage)
        if (tracking.includes(action)) {
          if (!supportsEvents) return fail('宿主未提供可信的会话结束事件。仍可按次导入。')
          if (active && !active.controller.signal.aborted) return fail('本会话已在持续追踪。')
          const approval = checked.get(session)
          if (approval?.key!==key) return fail('请先用 /alog check 核对会话和模型。')
          const unavailable = await validate(ctx.llm,route,signal)
          if (unavailable) return fail(unavailable)
          verify()
          if (JSON.stringify(await effective(agent))!==key) return fail('模型或强度已变化，请重新检查。')
          verify()
          if (pending.get(h.id)!==request) return fail('本次追踪授权已撤回。')
          tracks.set(h.id,{h,session,agent,route,key,verify:verifySource,controller:new AbortController(),
            status:'持续追踪开启。等待宿主确认本会话结束事件。',
            through:-1,next:action==='track resume --consent' ? approval.boundary : null})
          checked.delete(session)
          return reply('已授权持续追踪本会话。'+description+'。可用 /alog track stop 停止。')
        }
        if (action==='check') checked.delete(session)
        if (action==='import --consent' && checked.get(session)?.key!==key)
          return fail('未导入。请先用 /alog check 核对会话、模型和强度。')
        const file = sessionFile(h)
        if (action!=='show') {
          const unavailable = await validate(ctx.llm,route,signal)
          if (unavailable) return fail(unavailable)
        }
        verify()
        if (!await ctx.sessions.flush(session) || signal?.aborted) return fail('当前会话未保存，请稍后重试。')
        verify()
        if (action==='import --consent') {
          const models = await ctx.llm.listModels(route.provider)
          if (!models.some(m=>m.id===route.model && m.provider===route.provider) ||
              JSON.stringify(await effective(agent))!==key || signal?.aborted) {
            checked.delete(session)
            return fail('所选 dsh 模型或强度已变化，请重新检查。')
          }
        }
        verify()
        const checkRoute = async () => {
          verify()
          if (JSON.stringify(await effective(agent))!==key) throw new Error('route changed')
          verify()
        }
        const {ok,text,boundary} = await localCommand([action,file,h.cwd,h.id,commandId,String(h.createdAt)],route,ctx.llm,signal,checkRoute)
        verify()
        if (!ok) return fail(text)
        if (action==='check') {
          await checkRoute()
          if (!Array.isArray(boundary) || boundary.length!==3 || !boundary.every(Number.isSafeInteger)) return fail('无法核对最后的完成轮次。')
          checked.set(session,{key,boundary})
          return reply(text+'\n'+description+'。输入 /alog import --consent 授权本次导入，脱敏片段会发给此 API，可能计费。')
        }
        return reply(text)
      } catch (err) {
        checked.delete(session)
        return fail(signal?.aborted ? '已取消，请回原会话检查导入进度。' :
          err?.message==='session changed' ? '会话已变化，请回到原会话重新检查。' :
          '处理未完成，请检查 dsh 模型、会话和本机运行环境。')
      }
      finally {
        if (pending.get(h.id)===request) pending.delete(h.id)
        busy.delete(h.id)
        const track = tracks.get(h.id)
        if (track) schedule(track)
      }
    }
  })
}
