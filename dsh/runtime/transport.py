"""Local stdio only. The owning dsh command controls the model connection."""
import json
import os
from capture import restricted_client
from inference import _prepare, _validate, PROMPT, SCHEMA, InferenceError


def infer(data, *, metrics=None, redact=None):
    """Exchange one bounded, redacted request with the owning dsh command."""
    import sys
    route = os.environ.get('ALOG_DSH_ROUTE', '')
    if not route or restricted_client(route) or redact is not True:
        raise InferenceError('restricted', '未确认 dsh 分类接口或脱敏设置')
    metadata = {} if metrics is None else metrics
    payload, values = _prepare(data, True)
    prompt = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    system = PROMPT + '\n只返回符合以下 JSON Schema 的 JSON 对象，无 Markdown 或其他内容。\n' + json.dumps(SCHEMA, separators=(',', ':'))
    metadata.update(model=route, effort=os.environ['ALOG_DSH_EFFORT'], status='started', redacted_values=len(values),
                    prompt_bytes=len((system+prompt).encode()), usage={}, open_items=len(payload['open_items']))
    print(json.dumps(dict(kind='classify', system=system, text=prompt), ensure_ascii=False), flush=True)
    try:
        reply = json.loads(sys.stdin.buffer.readline(262145))
        if reply.get('ok') is not True:
            raise InferenceError('dsh_api', 'dsh 接口未完成分类')
        metadata['usage'] = {key: value for key, value in reply.get('usage', {}).items()
                             if key in ('input_tokens','output_tokens','cached_input_tokens','total_tokens')
                             and type(value) is int and value >= 0}
        result = _validate(json.loads(reply['text']), payload, data, values, metadata)
    except (KeyError, TypeError, AttributeError, ValueError, RecursionError):
        metadata.update(status='invalid_output')
        raise InferenceError('invalid_output', '模型未返回有效分类') from None
    except InferenceError as exc:
        metadata.update(status=exc.code)
        raise
    metadata.update(status='ok', operations=len(result['ops']))
    return result
