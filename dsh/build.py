"""Reproducible dsh package, built exclusively from this source directory."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile
import tempfile
import os

base = Path(__file__).resolve().parent
core = ('capture', 'dsh', 'evidence', 'inference', 'ingest', 'ledger', 'memory', 'runtime', 'transport')
names = ('index.js','client.js','sidebar.js','host.js','bridge.py','package.json','cordis.patch.yml','LICENSE.md','README.md')
files = {n:(base/n).read_bytes() for n in (*names, *('runtime/'+m+'.py' for m in core))}
version = json.loads(files['package.json'])['version']
if not re.fullmatch(r'\d+\.\d+\.\d+',version):
    raise ValueError('版本无效')
files['runtime/VERSION'] = (version+'\n').encode()
files['runtime/LICENSE.md'] = files['LICENSE.md']
files['SHA256SUMS'] = ''.join(hashlib.sha256(b).hexdigest()+'  '+n+'\n'
                             for n,b in sorted(files.items())).encode()
target = base/('dsh-alog-'+version+'.tgz')
with tempfile.TemporaryDirectory(dir=base) as work:
    temp = Path(work)/target.name
    with temp.open('xb') as out, gzip.GzipFile(filename='',fileobj=out,mode='wb',mtime=0) as gz, tarfile.open(mode='w',fileobj=gz) as tar:
        for name, content in sorted(files.items()):
            rec=tarfile.TarInfo('package/'+name)
            rec.size=len(content)
            tar.addfile(rec,io.BytesIO(content))
    with tarfile.open(temp) as tar:
        if {m.name:tar.extractfile(m).read() for m in tar} != {'package/'+k:v for k,v in files.items()}:
            raise ValueError('分发包与输入不符')
    if target.exists():
        if target.read_bytes()!=temp.read_bytes():
            raise FileExistsError('同版包内容不同，已保留旧包')
    else:
        os.link(temp,target)
print(hashlib.sha256(target.read_bytes()).hexdigest(),target.name)
