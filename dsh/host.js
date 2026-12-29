import { spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { once } from 'node:events'
import { homedir } from 'node:os'
import { createInterface } from 'node:readline'
import { fileURLToPath } from 'node:url'
import { accessSync, constants } from 'node:fs'

const python = ['/Library/Frameworks/Python.framework/Versions/3.12/bin/python3',
  '/opt/homebrew/bin/python3','/usr/local/bin/python3'].find(path=>{
  try { accessSync(path,constants.X_OK); return true } catch { return false }
})
const bridge = fileURLToPath(new URL('./bridge.py', import.meta.url))
function requireCondition(ok) {
  if (!ok) throw new Error('dsh API 未完成请求')
}

// Only dsh handles credentials, endpoint resolution, and provider-specific wire formats.
async function classify(llm, route, request, parent, checkRoute) {
  const signal = AbortSignal.any([parent, AbortSignal.timeout(90000)])
  const {provider, model} = route
  await checkRoute()
  signal.throwIfAborted()
  const call = await llm.prepareCall({provider, model, ...(route.effort==='provider'?{}:{reasoningEffort:route.effort}), maxTokens: 8192}, signal)
  signal.throwIfAborted()
  await checkRoute()
  signal.throwIfAborted()
  requireCondition(!/anthropic|claude/i.test([call.config.provider,call.config.model,call.config.api].join(' ')))
  requireCondition(call.config.provider === provider && call.config.model === model && (call.config.reasoningEffort ?? 'provider') === route.effort)
  const messages = [{id: randomUUID(), role: 'user', source: {kind: 'dsh-alog'},
    content: [{type: 'text', text: request.text}]}]
  const options = {...call.config, system: request.system, messages,
    sessionId: 'alog-' + randomUUID(), purpose: 'alog', signal}
  const parts = new Map()
  let usage = {}, completed = false, size = 0
  for await (const item of call.stream(options)) {
    signal.throwIfAborted()
    requireCondition(!completed)
    if (item.type === 'block-start') {
      requireCondition(['text', 'reasoning'].includes(item.blockType))
    } else if (item.type === 'text-delta') {
      requireCondition(typeof item.text === 'string')
      parts.set(item.index, (parts.get(item.index) || '') + item.text)
      size += item.text.length
    } else if (item.type === 'block-end') {
      requireCondition(['text', 'reasoning'].includes(item.block.type))
      if (item.block.type === 'text') {
        requireCondition(typeof item.block.text === 'string')
        parts.set(item.index, item.block.text)
        size += item.block.text.length
      }
    } else if (item.type === 'finish') {
      requireCondition(item.reason?.kind === 'stop')
      completed = true
    } else if (item.type === 'usage') {
      const u = item.usage
      usage = {input_tokens: u.inputTokens, output_tokens: u.outputTokens,
        cached_input_tokens: u.cacheReadTokens, total_tokens: u.totalTokens}
    } else requireCondition(item.type === 'reasoning-delta')
    requireCondition(size <= 131072)
  }
  await checkRoute()
  signal.throwIfAborted()
  const text = [...parts.values()].join('').trim()
  requireCondition(completed && text && Buffer.byteLength(text) <= 65536)
  return {ok: true, usage, text: text.match(/^```(?:json)?\s*([\s\S]*?)\s*```$/i)?.[1] ?? text}
}

export async function localCommand(args, selected, llm, parent, checkRoute) {
  requireCondition(python)
  const importing = ['import --consent', 'track ingest'].includes(args[0])
  const controller = new AbortController()
  const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(importing ? 600000 : 30000), ...(parent ? [parent] : [])])
  const env = { HOME: homedir(), LANG: 'en_US.UTF-8', PATH: '/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin' }
  if (importing) env.ALOG_DSH_EFFORT = selected.effort
  if (importing) env.ALOG_DSH_ROUTE = selected.provider + '/' + selected.model
  const child = spawn(python, ['-IB', bridge, ...args], {
    cwd: '/', env, signal, shell: false, stdio: ['pipe', 'pipe', 'ignore']
  })
  const closed = once(child, 'close').catch(() => [-1])
  child.stdin.on('error', () => controller.abort())
  const lines = createInterface({input: child.stdout, crlfDelay: Infinity})
  let result
  try {
    for await (const line of lines) {
      requireCondition(!result && line.length < 524288)
      const msg = JSON.parse(line)
      if (msg.kind === 'classify') {
        requireCondition(importing && selected && typeof msg.system === 'string' && typeof msg.text === 'string')
        let reply
        try { reply = await classify(llm, selected, msg, signal, checkRoute) }
        catch { reply = {ok: false} }
        signal.throwIfAborted()
        child.stdin.write(JSON.stringify(reply) + '\n')
      } else if (msg.kind === 'commit') {
        requireCondition((importing || ['handoff include','handoff exclude'].includes(args[0])) && typeof checkRoute === 'function')
        await checkRoute()
        signal.throwIfAborted()
        child.stdin.write('commit\n')
      } else {
        requireCondition(typeof msg.ok === 'boolean' && typeof msg.text === 'string')
        result = msg
      }
    }
    requireCondition((await closed)[0] === 0 && result && !signal.aborted)
    return result
  } finally {
    lines.close()
    if (child.exitCode === null) controller.abort()
  }
}
