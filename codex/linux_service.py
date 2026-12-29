"""Linux user-session jobs. The caller owns service.lock or automatic.lock during mutation."""
import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import sys
from contextlib import contextmanager

from capture import save


def directory():
    return Path.home()/'.local/state/alog/services'


def _private(path):
    if path.is_symlink() or path.resolve()!=path:
        raise SystemExit('服务登记路径异常，未修改')
    if path.exists():
        st=path.stat()
        if st.st_uid!=os.getuid() or st.st_mode&0o077:
            raise SystemExit('服务登记必须仅当前用户可访问')


def _boot():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def _identity(pid):
    # Field 2 may itself contain whitespace or closing parentheses.
    proc=Path('/proc')/str(pid)
    fields=(proc/'stat').read_bytes().rsplit(b')',1)[1].split()
    if fields[0] in (b'Z',b'X'):
        return None
    if proc.stat().st_uid!=os.getuid() or not (proc/'exe').samefile(sys.executable):
        raise SystemExit('后台进程身份不匹配，未发送信号')
    argv=[os.fsdecode(arg) for arg in (proc/'cmdline').read_bytes().split(b'\0')[:-1]]
    return dict(pid=pid,start=int(fields[19]),boot=_boot(),argv=argv)


def wait_registration():
    # Never start collecting if the installer died before publishing the PID.
    if os.environ.pop('ALOG_WAIT_FOR_INSTALL',None)=='1' and sys.stdin.buffer.read(1)!=b'1':
        raise SystemExit('后台未登记')


class Job:
    def __init__(self,root,*,controller=False):
        self.root=root
        self.script='automatic.py' if controller else 'runtime.py'
        self.parent=root/('controller' if controller else 'app')
        self.label=('local.alog.project.' if controller else 'local.olt.')+root.name
        self.record=directory()/(self.label+'.json')

    def _argv(self,version):
        if not re.fullmatch(r'\d+\.\d+\.\d+',version):
            raise SystemExit('后台版本无效')
        return [sys.executable,'-I','-B',str(self.parent/version/self.script),str(self.root)]

    @contextmanager
    def _handle(self):
        # A numeric PID alone is never used to signal an existing process.
        _private(directory())
        _private(self.record)
        if not self.record.exists():
            yield None
            return
        fd=None
        try:
            try:
                row=json.loads(self.record.read_bytes())
                pid=row['pid']
                if (type(pid)!=int or not 1<pid<2**31 or type(row['start'])!=int
                        or not isinstance(row['boot'],str) or not row['boot']
                        or row['argv']!=self._argv(Path(row['argv'][3]).parent.name)):
                    raise ValueError
            except (TypeError,ValueError,KeyError,IndexError,OSError):
                raise SystemExit('后台登记损坏或范围不符，未发送信号') from None
            try:
                fd=os.pidfd_open(pid)
                identity=_identity(pid)
            except (FileNotFoundError,ProcessLookupError):
                identity=None
            except (OSError,AttributeError):
                raise SystemExit('无法核对 Linux 进程，请检查 /proc 与 pidfd 支持') from None
            if identity and row!=identity:
                raise SystemExit('后台登记与进程不符，未发送信号')
            yield (fd,pid) if identity else None
        finally:
            if fd is not None:
                os.close(fd)

    def pid(self):
        with self._handle() as handle:
            return handle[1] if handle else None

    def active(self):
        return self.pid() is not None

    def stop(self):
        with self._handle() as handle:
            if handle:
                fd,_=handle
                try:
                    signal.pidfd_send_signal(fd,signal.SIGTERM)
                except ProcessLookupError:
                    pass
                if not select.select([fd],[],[],5)[0]:
                    raise SystemExit('后台未按时退出，保留登记')
        self.record.unlink(missing_ok=True)

    def start(self,spec):
        if self.active():
            raise SystemExit('后台已在运行')
        if not hasattr(os,'pidfd_open') or not hasattr(signal,'pidfd_send_signal'):
            raise SystemExit('此环境缺少 Linux pidfd 支持')
        os.close(os.pidfd_open(os.getpid()))
        directory().mkdir(mode=0o700,parents=True,exist_ok=True)
        _private(directory())
        argv=spec['ProgramArguments']
        if (spec['Label']!=self.label or argv!=self._argv(Path(argv[3]).parent.name)
                or Path(argv[3]).resolve()!=Path(argv[3]) or not Path(argv[3]).is_file()):
            raise SystemExit('启动范围或文件不符')
        env=dict(HOME=str(Path.home()),PATH=spec['EnvironmentVariables']['PATH'],ALOG_WAIT_FOR_INSTALL='1')
        for key in ('CODEX_HOME','TMPDIR','LANG','LC_ALL'):
            if key in os.environ:
                env[key]=os.environ[key]
        log=os.open(spec['StandardErrorPath'],os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            child=subprocess.Popen(argv,cwd=self.root,env=env,stdin=subprocess.PIPE,
                                   stdout=subprocess.DEVNULL,stderr=log,start_new_session=True,
                                   close_fds=True,umask=0o077)
        finally:
            os.close(log)
        try:
            identity=_identity(child.pid)
            if not identity or identity['argv']!=argv:
                raise SystemExit('启动进程不匹配')
            save(self.record,identity)
            with child.stdin:
                child.stdin.write(b'1')
        except BaseException:
            child.stdin.close()
            child.terminate()
            child.wait(timeout=5)
            raise
