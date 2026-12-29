"""Read-only loopback dashboard. The public shell never contains project data."""
import hashlib
import json
import secrets
import threading
import time
from functools import lru_cache
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from capture import collecting, save, session_folder, valid

PAGE = Path(__file__).with_name('panel.html')
HEALTH_FIELDS = ('review', 'mode', 'updated', 'failed', 'retrying', 'notice')
PAIR_FILE = 'panel-pair.json'
GRANTS_FILE = 'panel-grants.json'
PAIR_SECONDS = 120
GRANT_SECONDS = 7 * 86400


class _Tracks(dict):
    """A content key lets a server reuse outline hashes without retaining text."""


def _read_object(path):
    try:
        raw = path.read_bytes()
        value = json.loads(raw)
        if isinstance(value, dict):
            if path.name=='tracks.json':
                value=_Tracks(value)
                value.revision=hashlib.sha256(raw).digest()
            return value
    except (OSError, ValueError):
        pass
    return {}


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def launch_url(root: Path, port: int) -> str:
    """For local opening or clipboard only. A new link replaces the previous link."""
    code = secrets.token_urlsafe(32)
    save(Path(root) / PAIR_FILE, dict(port=port, expires=time.time()+PAIR_SECONDS, sha256=_digest(code)))
    return f'http://127.0.0.1:{port}/#pair={code}'


def revoke(root: Path):
    """Forget all paired browsers after stopping this project's local server."""
    from ledger import _lock
    root=Path(root)
    if not root.is_dir():
        return
    # Revoke cannot race a pairing that has consumed its ticket but has not
    # yet committed the new browser grant.
    with _lock(root/'.panel-access.lock'):
        for name in (PAIR_FILE, GRANTS_FILE):
            (root/name).unlink(missing_ok=True)


class Access:
    """Remember only a hash of each browser's two credentials. Rotate access on each boot."""
    def __init__(self, root):
        self.root = root
        self.lock = threading.Lock()
        self.boot = secrets.token_bytes(32)

    def grants(self):
        return {key: expiry for key, expiry in _read_object(self.root/GRANTS_FILE).items()
                if isinstance(expiry, (float, int)) and time.time() < expiry <= time.time()+GRANT_SECONDS}

    def token(self, key):
        return hashlib.blake2b(key.encode(), key=self.boot, digest_size=32).hexdigest()

    def allowed(self, header):
        return any(secrets.compare_digest(header.encode(), ('Bearer '+self.token(key)).encode())
                   for key in self.grants())

    def pair(self, code, port):
        from ledger import _lock
        if not (self.root/PAIR_FILE).is_file():
            return None
        with self.lock, _lock(self.root/'.panel-access.lock'):
            # Truncate the opened ticket, never a newer ticket atomically installed at this path.
            with (self.root/PAIR_FILE).open('r+b') as ticket:
                data = json.load(ticket)
                if (not isinstance(data, dict) or data.get('port') != port
                        or not time.time() < data['expires'] <= time.time()+PAIR_SECONDS
                        or not secrets.compare_digest(_digest(code), data['sha256'])):
                    return None
                ticket.seek(0)
                ticket.write(b'{}')
                ticket.truncate()
            cookie, client = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            key = _digest(f'{port}:{cookie}:{client}')
            grants = self.grants()
            grants[key] = time.time()+GRANT_SECONDS
            save(self.root/GRANTS_FILE, dict(list(grants.items())[-8:]))
            return cookie, {'client': client, 'token': self.token(key)}

    def resume(self, cookie, client, port):
        # Cookies alone are not port-scoped. Also require a key from this exact origin.
        key = _digest(f'{port}:{cookie}:{client}')
        if any(secrets.compare_digest(key.encode(), k.encode()) for k in self.grants()):
            return {'token': self.token(key)}
        return None


class PanelServer(ThreadingHTTPServer):
    def __init__(self, *args):
        self.last_access=time.monotonic()
        self.slots = threading.BoundedSemaphore(12)
        self.start, self.count = time.monotonic(), 0
        super().__init__(*args)

    def verify_request(self, request, client_address):
        now = time.monotonic()
        if now-self.start >= 1:
            self.start, self.count = now, 0
        self.count += 1
        request.settimeout(5)
        return self.count <= 40 and self.slots.acquire(False)

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.slots.release()


def outline(tracks):
    def version(data):
        return _digest(json.dumps(data, sort_keys=True))[:24]
    result = {side: [[entry['title'], version(entry)] for entry in tracks[side]]
              for side in ('pros', 'cons')}
    result['overview'] = version(tracks.get('overview'))
    return result


def make_server(root: Path, port: int, *, snapshot=False) -> ThreadingHTTPServer:
    root = Path(root)
    access = Access(root)
    recent = None

    def current_outline(tracks):
        nonlocal recent
        previous = recent
        key = getattr(tracks,'revision',None)
        if key and previous and previous[0] == key:
            versions = previous[1]
            return dict(overview=versions['overview'], **{
                side:[[row['title'],stamp] for row,stamp in zip(tracks[side],versions[side])]
                for side in ('pros','cons')})
        result=outline(tracks)
        if key:
            versions={s:[value for _,value in result[s]] for s in ('pros','cons')}
            recent=(key,dict(versions,overview=result['overview']))
        return result

    html = PAGE.read_text(encoding='utf-8')
    if root.name=='project':
        html=html.replace('Alog · 会话复盘','Alog · 项目复盘').replace('本会话摘要','项目摘要').replace('>ACCEPTED</h2>', '>PROJECT · ACCEPTED</h2>').replace('@Alog show 重新打开','@alogproj show 重新打开')

    elif root.parent.name == 'dsh':
        # Public HTML must not disclose the selected session, path or grant.
        # A dsh import is a snapshot, independent of any active Codex thread.
        html = (html.replace('Alog · 会话复盘', 'Alog · dsh 导入记录')
                .replace('暂无已确认的取舍。', '本次导入尚无采纳或否决记录。')
                .replace('采集已暂停。', '仅显示已导入的 dsh 记录。')
                .replace('在当前会话发送 @Alog show 重新打开视图。',
                         '请回到原项目目录。若导入中断，请先核对并重试导入。'
                         '再用原文件，在支持预览的宿主运行 python3 -IB "$PLUGIN/dsh.py" show "$SESSION" 打开新预览。'))

    @lru_cache(maxsize=1)
    def discussion(sid, exclusions, revision):
        # The ledger atomically replaces this projection. Cache only the
        # sanitized labels for this server, never its excerpts or evidence.
        import inference
        import ledger
        items = json.loads((root/'state'/f'{sid}.json').read_bytes())
        if not isinstance(items, list) or not all(
                isinstance(item,dict) and item.get('session') == sid for item in items):
            raise ValueError('议题不属于当前会话')
        titles = []
        for item in items:
            if item.get('status') not in ledger._ACTIVE or item.get('useful') is False:
                continue
            if not isinstance(item.get('topic'), str) or not item['topic'].strip():
                raise ValueError('议题名称无效')
            label = inference.exclude(item['topic'], list(exclusions))
            label = inference.PRIVATE_PATTERN.sub('[已脱敏]', label)
            title=' '.join(label.split())[:64]
            gist=item.get('gist')
            if isinstance(gist,str) and gist.strip():
                detail=inference.PRIVATE_PATTERN.sub('[已脱敏]',inference.exclude(gist,list(exclusions)))
                title+=' · '+' '.join(detail.split())[:150]
            titles.append(title)
        return titles, _digest(json.dumps(titles))[:24]

    def current_topics(cfg):
        sid = cfg.get('session_id')
        project = cfg.get('project')
        if not valid(sid) or not isinstance(project, str) or session_folder(project, sid) != root:
            return None, _digest("null")[:24]
        path = root/'state'/f'{sid}.json'
        if path.parent.is_symlink() or path.is_symlink():
            return None, _digest("null")[:24]
        try:
            stamp = path.stat()
            return discussion(sid, tuple(cfg.get('exclude', [])), (stamp.st_ino, stamp.st_mtime_ns, stamp.st_size))
        except FileNotFoundError:
            return [], _digest("[]")[:24]
        except (OSError, ValueError, TypeError):
            return None, _digest("null")[:24]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, body, cookie=None):
            nonce = secrets.token_urlsafe(24)
            if isinstance(body, str):
                body = body.replace('__NONCE__', nonce).encode()
                content_type = 'text/html; charset=utf-8'
            else:
                body = json.dumps(body, ensure_ascii=False).encode()
                content_type = 'application/json; charset=utf-8'
            self.send_response(status)
            if cookie:
                self.send_header('Set-Cookie', f'alog_{self.server.server_port}={cookie}; '
                                 f'Max-Age={GRANT_SECONDS}; Path=/auth/; HttpOnly; SameSite=Strict')
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', (
                "default-src 'none'; connect-src 'self'; img-src 'self'; "
                f"script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
            ))
            self.end_headers()
            self.wfile.write(body)

        def _allowed(self, write=False):
            host = f'127.0.0.1:{self.server.server_port}'
            origins = self.headers.get_all('Origin', [])
            if (self.headers.get_all('Host', []) != [host]
                    or (origins and origins != [f'http://{host}'])
                    or self.headers.get('Sec-Fetch-Site') == 'cross-site'
                    or self.headers.get('Upgrade') is not None
                    or (write and origins != [f'http://{host}'])):
                self._send(403, {'error': '请求来源无效。'})
                return False
            return True

        def _one(self, name):
            values = self.headers.get_all(name, [])
            return values[0] if len(values) == 1 else ''

        def do_GET(self):
            if not self._allowed():
                return
            if self.headers.get('Content-Length', '0') != '0' or 'Transfer-Encoding' in self.headers:
                return self._send(400, {})
            if self.path == '/':
                return self._send(200, html)
            if self.path == '/favicon.ico':
                return self._send(204, '')
            if self.path not in ('/api/digest', '/api/outline'):
                return self._send(404, {})
            authorization = self._one('Authorization')
            if not access.allowed(authorization):
                return self._send(401, {})
            # A deliberately opened history view has a different lifetime
            # from a live tab that just observed a stop.
            def status(cfg):
                if root.name=='project':
                    return 'project'
                if root.parent.name=='threads' and not cfg:
                    return 'stopped'
                try:
                    if not collecting(root,cfg):
                        return 'history' if snapshot else 'stopped'
                except (OSError, TypeError, ValueError):
                    return 'stopped'
                return None

            cfg = _read_object(root/'settings.json')
            mode = status(cfg)
            if mode == 'stopped':
                return self._send(200, {'health': {'mode': mode, 'updated': time.time()}})
            tracks = _read_object(root / 'tracks.json')
            live = mode is None and root.parent.name == 'threads'
            topics, discussion_hash = current_topics(cfg) if live else (None,None)
            health = _read_object(root / 'health.json')
            # The producer may revoke before staging the next batch. Do not
            # serve a snapshot read across that transition with the old grant.
            if not access.allowed(authorization):
                return self._send(401, {})
            self.server.last_access=time.monotonic()
            if not all(isinstance(tracks.get(key), list)
                       and all(isinstance(i, dict) and isinstance(i.get('title'), str) for i in tracks[key])
                       for key in ('pros', 'cons')):
                return self._send(503, {'error': '摘要暂不可用。'})
            current = _read_object(root/'settings.json')
            if mode=='project':
                from project import view_allowed
                tracks_for_display=dict(tracks,**{side:[g for g in tracks[side] if not g.get('conflict')]
                                                 for side in ('pros','cons')})
            else:
                tracks_for_display=tracks
            if status(current) != mode or (live and current != cfg):
                return self._send(200, {'health': {'mode': 'stopped', 'updated': time.time()}})
            if mode:
                health={'mode':mode,'updated':time.time()}
            payload = {'health': {k: health.get(k) for k in HEALTH_FIELDS}, 'outline': current_outline(tracks_for_display)}
            if live:
                for field in ('processed', 'queued'):
                    value = health.get(field)
                    if type(value) is int and value >= 0:
                        payload['health'][field] = value
                # Titles change independently of the two confirmed tracks.
                payload['outline']['discussion'] = discussion_hash
                if topics is None:
                    payload['health']['discussionUnavailable'] = True
                if self.path == '/api/digest':
                    payload['discussion'] = topics
            if mode=='project' and tracks.get('discussion'):
                payload['outline']['discussion'] = _digest(json.dumps(tracks['discussion']))[:24]
                if self.path == '/api/digest':
                    payload['discussion'] = tracks['discussion']
            if payload['health']['notice'] not in ('unpaired','format'):
                payload['health']['notice']=None
            if self.path == '/api/digest':
                payload['tracks'] = {k: tracks_for_display[k] for k in ('overview', 'pros', 'cons')
                                     if k in tracks_for_display}
            if mode=='project' and not view_allowed(root,tracks):
                return self._send(200, {'health': {'mode':'project_stale', 'updated':time.time()}})
            self._send(200, payload)

        def do_POST(self):
            if not self._allowed(write=True):
                return
            if self.path not in ('/auth/pair', '/auth/resume'):
                return self._send(404, {})
            if (self._one('Content-Type').lower() != 'application/json'
                    or 'Transfer-Encoding' in self.headers or self._one('Content-Length') != '2'
                    or self.rfile.read(2) != b'{}'):
                return self._send(400, {})
            port = self.server.server_port
            proof = self._one('X-Alog-Proof')
            if len(proof) != 43:
                return self._send(401, {})
            try:
                if self.path == '/auth/pair':
                    result = access.pair(proof, port)
                    if result:
                        cookie, data = result
                        return self._send(200, data, cookie)
                else:
                    cookie = SimpleCookie(self._one('Cookie'))[f'alog_{port}'].value
                    result = access.resume(cookie, proof, port)
                    if result:
                        return self._send(200, result)
            except (FileNotFoundError, KeyError, ValueError, TypeError, CookieError):
                pass
            except OSError:
                return self._send(503, {})
            self._send(401, {})

    return PanelServer(('127.0.0.1', port), Handler)


def serve(root: Path, port: int) -> None:
    with make_server(root, port) as server:
        server.serve_forever()
