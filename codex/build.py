"""Build a reproducible archive from an explicit allowlist. Publish only after verification."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile
from service import HERE,FILES,BUNDLE_VERSION,MARKETNAME,build_market

def plugin_package():
    out=HERE/'dist'/('Alog-'+BUNDLE_VERSION+'.zip')
    out.parent.mkdir(exist_ok=True)
    if out.exists():
        raise FileExistsError('已有插件归档，未覆盖')
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work=Path(tmp)
        market=work/'Alog'
        # Distribute account-neutral code. Generate menu registrations on the installer's host.
        build_market(market,MARKETNAME,models={})
        (market/'README.md').write_bytes((HERE/'README.md').read_bytes())
        files=sorted(p for p in market.rglob('*') if p.is_file())
        sums=market/'SHA256SUMS'
        sums.write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+str(p.relative_to(market))+'\n' for p in files))
        stage=work/out.name
        with zipfile.ZipFile(stage,'x') as z:
            for p in [*files,sums]:
                z.writestr(zipfile.ZipInfo(str(p.relative_to(work))),p.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(stage) as z:
            z.extractall(work/'verify')
        subprocess.run(['shasum','-a','256','-c','SHA256SUMS'],cwd=work/'verify/Alog',check=True)
        os.link(stage,out)
    print('独立插件包',out,hashlib.sha256(out.read_bytes()).hexdigest())

if __name__ == '__main__':
    plugin_package()
