import {randomUUID} from 'node:crypto'

// Read through the host instead of issuing a slash command for every refresh.
// Invalidate only after a successful import. A new session object gets a new revision.
export function mountSidebar(ctx, read, busy, tracking=()=>null) {
  const revisions = new WeakMap()
  const invalidate = session => revisions.set(session, randomUUID())
  const error = message => ({ok:false,error:{code:'alog/unavailable',message,details:{}}})
  async function snapshot(payload, signal) {
    const session = ctx.sessions.get(payload.sessionId)
    if (!session || session.id !== payload.sessionId) return error('请打开本地项目主会话。')
    const track=tracking(session)
    if (payload.statusOnly) return {ok:true,value:{track}}
    if (busy(session)) return {ok:true,value:{pending:true,track}}
    if (!revisions.has(session)) invalidate(session)
    const revision = revisions.get(session)
    if (payload.revision === revision) return {ok:true,value:{unchanged:true}}
    try {
      const result = await read(session,signal)
      signal.throwIfAborted()
      if (ctx.sessions.get(session.id) !== session || revisions.get(session)!==revision || busy(session))
        return {ok:true,value:{pending:true}}
      if (!result.ok) return error(track?.active===false ? track.status+' '+result.text : result.text)
      return {ok:true,value:{revision,panel:result.panel,track}}
    } catch {
      if (signal.aborted) throw signal.reason
      return error('无法读取当前会话，请重试。')
    }
  }
  // Desktop mounts the shared API dispatcher even without a separate WebServer.
  ctx.inject(['connection'], scope => {
    scope.connection.fetch.register({
      path:'/api/alog.panel', methods:['GET'], requestBody:'buffered',
      async fetch(request) {
        const query = new URL(request.url).searchParams
        const sessionId = query.get('sessionId')
        const revision = query.get('revision')
        const result = sessionId ? await snapshot({sessionId,revision,statusOnly:query.get('mode')==='status'},request.signal)
          : error('请打开本地项目主会话。')
        return Response.json(result,{headers:{'Cache-Control':'no-store'}})
      }
    })
  })
  return invalidate
}
