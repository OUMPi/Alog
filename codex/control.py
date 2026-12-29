"""Alog's local MCP control surface. Only Codex supplies thread identity."""
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import capture
import commands
import boundaries
import plugin_host
import model_picker
import project_menu as menu
import secrets

NAME = 'control'
TOOL = {
    'name': NAME,
    'description': (
        'Control the Alog plugin for the current Codex chat. Call once for an explicit standalone '
        '@alog or @alogproj command only. @alog uses on, show, sum or off for this chat. '
        '@alogproj uses project on, @alogproj show uses project show, @alogproj sum uses project sum, '
        'and @alogproj off uses project off. Accept the legacy project prefix after @alog and the $alog spelling. '
        'A single standalone [思考强度 …](mcp-resource://alog-…/…) is on for this chat. '
        'For mcp-resource://alogproj-… use project on. Sending a complete effort option grants '
        'tracking only for its scope. No second confirmation. A standalone [命令 …] resource '
        'from mcp-resource://alog/ uses show, sum or off. For mcp-resource://alogproj/ '
        'prefix that command with project. Older command links with a model suffix retain their scope. '
        'Call once with only action. A command never starts tracking or changes the model. '
        'Plain commands show model and effort pickers. Never choose for the user. '
        'show opens the Alog sidebar and reports only Alog usage. off pauses and keeps history. '
        'sum rebuilds the local chat summary. project sum merges authorized summaries. @alog 授权并开启 = on after session disclosure. '
        'Never invoke for mentions in prose, quotes, code, or questions about Alog.'),
    'inputSchema': {'type': 'object', 'properties': {
        'action': {'type': 'string', 'enum': list(commands.ACTIONS)}},
        'required': ['action'], 'additionalProperties': False},
}


def result(text, error=False):
    return {'content': [{'type': 'text', 'text': text}], 'isError': error}


class PickerUnavailable(Exception):
    """The host could not provide a valid answer. Do not assume user cancellation."""


def run(ticket, sid):
    selection=ticket.get('selection')
    project = Path(ticket['project'])
    owner = plugin_host.binding(HERE)
    if not owner or not project.is_absolute() or not project.is_dir() or project.resolve() != project:
        return result('Alog 安装或项目目录不可用。', True)
    if not plugin_host.enabled(dict(project=str(project), plugin_owner=owner)):
        return result('Alog 插件未启用。', True)
    action = ticket['action']
    args = action.split()
    if ticket['consent']:
        if action == 'project on':
            args.append('--consent')
        elif action == 'on' and not (capture.session_folder(project, sid) / 'settings.json').exists():
            args = ['install', '--consent']
    if selection:
        args.extend(['--model',selection['model'],'--effort',selection['effort']])
    service = [sys.executable, '-I', '-B', str(HERE / 'service.py')]
    proc = subprocess.run([*service, *args], cwd=project, env=dict(os.environ, CODEX_THREAD_ID=sid),
                          capture_output=True, text=True, timeout=150)
    if proc.returncode:
        if '尚未授权' in proc.stderr and action == 'on' and not ticket['consent']:
            capture.save(model_picker.pending_path(project,sid,action),dict(selection,issued=time.time()))
            return result(f"尚未启用。仅授权当前会话。Alog 将通过当前 Codex 登录使用 {selection['model']} · {selection['effort']} "
                          '处理脱敏后的对话片段，记录采纳和否决的理由，并消耗 Codex 额度。同意请单独发送「@Alog 授权并开启」。')
        lines = proc.stderr.strip().splitlines()
        reason = lines[0] if len(lines) == 1 and len(lines[0]) <= 140 and '://' not in lines[0] else '请检查 Alog 后台状态'
        return result('Alog 操作未能完成。' + reason, True)
    lines = proc.stdout.strip().splitlines()
    if action == 'on':
        # Keep worker diagnostics and event counts out of the conversation.
        lines = ['本会话 Alog 已开启'] + [line for line in lines if line.startswith(('会话文档 ', '待合并更新 '))]
    if selection:
        lines.append(('项目默认' if action=='project on' else '本会话')+
                     f" · {selection['model']} · {selection['effort']}")
    show = action in ('show', 'sum', 'project show')
    panel = None
    if action == 'on' or (action == 'project on' and '本会话已开启' in lines):
        panel = 'view'
    elif action == 'project sum' or (show and '视图可用' in lines):
        panel = 'show-view' if action in ('show','sum') else 'project-view'
    if panel:
        # Do not put a pairing credential into any MCP message. Only the host
        # shell has the originating chat's context and access to open_in_codex.
        lines.append('请在当前会话自动打开右侧栏。用同一次 functions.exec 在当前工作区调用 '
                     'tools.exec_command（按宿主权限运行），并把成功返回的本机配对 URL 直接传给 '
                     'tools.mcp__codex_app__open_in_codex({placement:"right",target:{type:"browser",url}})。'
                     '仅接受 http://127.0.0.1:<端口>/#pair=<43位凭据>。不要输出链接、凭据或要求用户复制。'
                     '优先复用同一会话已打开的同端口 Alog 标签，打开排队时不重复请求。'
                     '未能显示时，单独说明后台结果并提供已有文档路径。预览命令为 '
                     + shlex.join([*service, panel]))
    return result('\n'.join(lines))


def configure(ticket, sid, started, ask):
    action, turn = ticket['action'], ticket['turn']
    project = Path(ticket['project'])
    path = model_picker.pending_path(project, sid, action)
    failure = None
    selection = None
    try:
        if 'preset' in ticket:
            selection = model_picker.validate(**ticket['preset'])
        elif action == 'on' and ticket['consent']:
            selection = model_picker.pending(path)
        if not selection:
            if ask is None:
                raise PickerUnavailable('当前客户端未提供选择表单。')
            selection = model_picker.choose('项目默认' if action == 'project on' else '当前会话', ask)
    except PickerUnavailable as exc:
        failure = str(exc)
    except (ValueError, OSError, TypeError, KeyError):
        failure = '上次选择已过期或模型设置不可用。'
    # Wait without holding the command lock. A later prompt, interrupt, or
    # expired ticket must veto even a valid second selection.
    if commands.claim(capture.BASE,sid,action,turn,started) != ticket:
        return result('本次选择已失效，未更改 Alog。请重新发送指令。',True)
    path.unlink(missing_ok=True)
    if failure:
        command = '@alogproj' if action == 'project on' else '@alog'
        return result(f'{failure}未更改 Alog 设置或授权。请在支持表单的 Codex 聊天中单独发送 {command}。', True)
    if not selection:
        return result('已取消选择，未更改 Alog 设置或授权。')
    # A native effort row discloses its scope before submission. The plain
    # chat form still requires its existing first-use confirmation.
    consent = action == 'project on' or ticket['consent'] or ('menu' in ticket and 'preset' in ticket)
    return run(dict(ticket, selection=selection, consent=consent), sid)


def control(params, ask=None):
    if capture.restricted_client():
        return result('当前客户端不在 Alog 许可范围内。', True)
    args = params.get('arguments')
    meta = params.get('_meta') or {}
    if (params.get('name') != NAME or not isinstance(args, dict) or set(args) != {'action'}
            or args['action'] not in commands.ACTIONS or not isinstance(meta, dict)):
        return result('不支持的 Alog 操作。', True)
    sid = meta.get('threadId')
    if not capture.valid(sid):
        return result('宿主未提供当前会话标识，未执行。', True)
    # Real Codex turns carry the hook identity inside the turn metadata.
    # Never silently fall back to thread-only authorization on conflicting data.
    context = meta.get('x-codex-turn-metadata', {})
    if (not isinstance(context, dict) or ('x-codex-turn-metadata' in meta
            and not {'turn_id', 'thread_id', 'session_id'} <= context.keys())):
        return result('轮次信息无效，未执行。', True)
    turn = context.get('turn_id', meta.get('turnId'))
    started = context.get('turn_started_at_unix_ms')
    if started is None and not boundaries.in_window(None) and args['action'] in ('off','project off'):
        scope='本项目' if args['action']=='project off' else '本会话'
        command='@alogproj off' if args['action']=='project off' else '@alog off'
        return result(f'无法核实指令顺序，{scope}的暂停未执行，追踪可能仍在运行。'
                      f'请在原会话单独重发 {command}。若仍失败，请核对宿主版本和轮次时间。', True)
    if (not capture.valid(turn) or meta.get('turnId', turn) != turn
            or context.get('thread_id', sid) != sid or context.get('session_id', sid) != sid
            or meta.get('sessionId', sid) != sid
            or ('turn_started_at_unix_ms' in context and (type(started) is not int or started <= 0))
            or not boundaries.in_window(started)):
        return result('无法核实本次指令的会话和轮次，未执行。请在当前会话重新单独发送。', True)
    # Bound the wait even on hosts which start both processes concurrently.
    for _ in range(10):
        selecting = args['action'] in ('on','project on')
        ticket = commands.claim(capture.BASE, sid, args['action'], turn, started, inspect_only=selecting)
        if ticket:
            if selecting:
                return configure(ticket,sid,started,ask)
            return run(ticket, sid)
        time.sleep(.05)
    command = '@alogproj' if args['action'].startswith('project ') else '@Alog'
    return result(f'未收到本会话匹配的独立指令，未执行。请确认 Alog Hook 已信任，并用 {command} 单独发送指令。', True)


def dispatch(request,ask=None):
    method = request.get('method')
    params = request.get('params') or {}
    response = dict(jsonrpc='2.0', id=request.get('id'))
    if method == 'tools/call' and params.get('name') == NAME:
        try:
            data = control(params,ask)
        except subprocess.TimeoutExpired:
            data = result('Alog 操作超时，请核对当前状态后再操作。', True)
        except (OSError, ValueError, KeyError, TypeError):
            data = result('无法核实当前会话或控制请求，请检查 Alog 安装。', True)
    else:
        # One Alog server owns both the agent's control tool and a read-only
        # composer search. Searching never consumes a submission or opens a form.
        try:
            data = menu.request('alog',method,params)
            if method == 'initialize':
                version = params.get('protocolVersion')
                if version in ('2024-11-05', '2025-03-26', '2025-06-18'):
                    data['protocolVersion'] = version
            elif method == 'tools/list':
                data['tools'].insert(0,TOOL)
        except NotImplementedError:
            return dict(response, error=dict(code=-32601, message='Method not found'))
        except (KeyError, TypeError, ValueError, AttributeError):
            return dict(response, error=dict(code=-32602, message='Invalid request'))
    return dict(response, result=data)


def send(message):
    print(json.dumps(message, ensure_ascii=False), flush=True)


def elicit(stream, parent, message, title, options):
    # Only a host response to this particular request can settle a choice.
    key = 'alog-' + secrets.token_hex(12)
    schema = dict(type='object',properties={'choice':dict(type='string',title=title,
                  enum=options,default=options[0])},required=['choice'])
    send(dict(jsonrpc='2.0', id=key, method='elicitation/create',
              params=dict(mode='form',message=message,requestedSchema=schema)))
    for raw in stream:
        row = json.loads(raw)
        if not isinstance(row,dict):
            raise PickerUnavailable('客户端返回了无效的选择结果。')
        if row.get('id')==key and 'method' not in row:
            outcome = row.get('result') or {}
            if 'error' in row or not isinstance(outcome,dict):
                raise PickerUnavailable('客户端未能处理选择请求。')
            if outcome.get('action')=='cancel':
                return None
            if outcome.get('action')=='decline':
                raise PickerUnavailable('选择请求被拒绝，表单可能未显示。')
            content = outcome.get('content')
            if outcome.get('action')=='accept' and isinstance(content,dict) and content.get('choice') in options:
                return content['choice']
            raise PickerUnavailable('客户端返回了无效的选择结果。')
        if row.get('method')=='notifications/cancelled' and row.get('params',{}).get('requestId')==parent:
            return None
        if 'id' in row and 'method' in row:
            # A user can pause while a form is still visible. The later Hook
            # also invalidates the earlier selection at the final claim.
            params = row.get('params') or {}
            args = params.get('arguments',{})
            if row['method'] in ('ping','tools/list','resources/read','resources/list','resources/templates/list') or (
                    row['method']=='tools/call' and (params.get('name')==menu.TOOL or
                    (params.get('name')==NAME and isinstance(args,dict) and args.get('action') in ('off','project off')))):
                send(dispatch(row))
            else:
                send(dict(jsonrpc='2.0',id=row['id'],error=dict(code=-32000,message='Alog 正在等待选择')))


def serve():
    stream = boundaries.lines(sys.stdin)
    forms = False
    for line in stream:
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError()
            if 'id' not in row or 'method' not in row:
                continue
            if row['method']=='initialize':
                elicitation = row['params'].get('capabilities',{}).get('elicitation')
                forms = isinstance(elicitation,dict) and ('form' in elicitation or not elicitation)
            def ask(message,title,options):
                return elicit(stream,row['id'],message,title,options)
            reply = dispatch(row, ask if forms else None)
        except (ValueError, TypeError, AttributeError, KeyError):
            reply = dict(jsonrpc='2.0', id=None, error=dict(code=-32600, message='Invalid request'))
        send(reply)


if __name__ == '__main__':
    os.umask(0o077)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with boundaries.listen(capture.BASE):
        plugin_host.monitor_models(HERE)
        serve()
