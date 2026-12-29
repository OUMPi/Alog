"""Run one authorized dsh import while its owner holds service.lock."""
from pathlib import Path
import json
import capture
import inference
import memory
from ingest import read

VERSION = json.loads((Path(__file__).resolve().parents[1]/'package.json').read_bytes())['version']


def classify_once(root, cfg, data, sid):
    def verify():
        live = read(root/'settings.json', {})
        if (live != dict(cfg, enabled=True) or cfg.get('session_id') != sid
                or not capture.collecting(root, live)):
            raise PermissionError('导入状态已经变化')
    verify()
    metrics = {}
    try:
        result = inference.infer(data, metrics=metrics, redact=True)
        verify()
        return result
    finally:
        counts = {k:v for k,v in {**metrics, **metrics.get('usage', {})}.items()
                  if type(v) in (int, float)}
        counts.update(version=VERSION, schema_version=2, prompt_version=memory.prompt_version(inference.PROMPT),
                      model=metrics.get('model',cfg['model']), effort=metrics.get('effort',cfg['effort']),
                      status=metrics.get('status','failed'), redaction_version='redact-v1')
        with (root/'usage.jsonl').open('a') as stream:
            stream.write(json.dumps(counts)+'\n')
