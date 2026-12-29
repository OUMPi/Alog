"""Verify user quotations and decision scope. No IO or state changes."""
import re
import unicodedata


def _normal(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def _quote(text, claimed):
    if not claimed or not _normal(claimed):
        return None
    if claimed in text:
        return claimed
    # Track source positions so normalized matches still return the original spelling.
    chars, positions = [], []
    for index, char in enumerate(text):
        normalized = _normal(char)
        chars.append(normalized)
        positions.extend([index] * len(normalized))
    needle = _normal(claimed)
    start = "".join(chars).find(needle)
    if start >= 0:
        actual = text[positions[start]:positions[start + len(needle) - 1] + 1]
        if _normal(actual) == needle:
            return actual
    return None


_RETRACT = r'我(?:们)?(?:现在|正式)?(?:撤回|收回|撤销)'
_PREVIOUS = r'(?:(?:上|前)一(?:条|个|项|次|轮)(?:的)?|(?:刚才|刚刚|上次|上轮)的)'
_DEFER = (r'(?:[,.。;]?(?:(?:暂时|暂且|暂|先)?'
          r'(?:不(?:定案|定|决定|做决定|作决定|下结论|确认|拍板)|搁置|保留意见|缓一缓|缓议|重新讨论)'
          r'|(?:回到|改为|恢复为|保持)?(?:待定|未决)))?'
          r'(?:,?(?:也)?(?:没有否决|不代表否决|并非否决))?[.。]?')
_RELATIVE_DECISION = r'(?:决定|决议|表态|结论)'
_RELATIVE_PAUSE = r'[,，]?(?:过(?:一|两|几)天再(?:商量|讨论)|容我想一想)[.。]?'
_RELATIVE = re.compile(
    _RETRACT + _PREVIOUS + _RELATIVE_DECISION + _DEFER
    + r'|我(?:们)?把' + _PREVIOUS + _RELATIVE_DECISION + r'(?:撤回|收回|撤销)'
    + rf'(?:{_DEFER}|{_RELATIVE_PAUSE})'
    + r'|我(?:们)?(?:刚才|刚刚|上轮)(?:的|那条|那项)(?P<revoke>否决|采纳|决定)作废'
    + rf'(?:{_DEFER}|{_RELATIVE_PAUSE})')


def previous_withdrawal(user,assistant,items,last_pair,ops):
    """A relative reference must agree with a unique verified preceding turn."""
    relative = _RELATIVE.fullmatch(_normal(user))
    if (len(user)>256 or not relative
            or not last_pair or last_pair.get('kind')!='pair' or len(ops)!=1
            or ops[0]['op']!='open'):
        return None
    recent=[row for row in last_pair['changes'] if row.get('status') in ('accepted','rejected')
            and row.get('basis')=='explicit' and (row.get('source') or {}).get('turn')==last_pair['turn']]
    if len(recent)!=1:
        return None
    item=recent[0]
    name=_normal(item['topic'])
    if (item.get('useful') is False or item.get('superseded_by') or
            name!=_normal(ops[0]['topic']) or not _focused_question(assistant, name) or
            relative['revoke'] == {'accepted':'否决', 'rejected':'采纳'}[item['status']] or
            sum(_normal(i['topic'])==name for i in items)!=1):
        return None
    return item['id']


# Full statements only. A relative reference needs one independently anchored
# subject in the adjacent turn, even when the old decision was many turns ago.
_FOCUSED_WITHDRAWAL = re.compile(
    _RETRACT + r'(?:这个|这项|该|这条|此)(?:决定|决议|表态|结论)' + _DEFER)
_FOCUSED_REVERSAL = re.compile(
    r'我(?:们)?(?:现在|正式)?改(?:为|成)(?P<verb>否决|拒绝|采纳|采用|接受)'
    r'(?:它|这个方案|该方案|这项方案)[.。]?')
_FOCUSED_DISCONTINUE = re.compile(
    r'(?:(?:那(?:就)?|这样的话)?(?:换个方向|改换方向|换种做法|另选方案)(?:吧|好了)?[,。;])?'
    r'(?:我(?:们)?)?(?:现在|今后|以后)?(?:不再|不打算继续|不准备继续|决定不再)'
    r'(?:使用|采用|沿用|用)(?:它|这个方案|该方案|这项方案)(?:了)?[。.]?')


# A standalone time or project phase can qualify the old decision. Do
# not accept a free-text subject after the comma, even if it is new to the ledger.
_FOCUS_TIME = (r'(?:今|明|后)年|(?:本|下|下个)[周月季]|(?:今|明|后)天|'
               r'(?:春|夏|秋|冬)季|(?:早|中|晚)期|(?:下一|下|本)(?:轮|阶段)|'
               r'[0-9]{1,4}(?:年|月|日)|[一二三四五六七八九十]+月')
_FOCUS_PHASE = r'(?:(?:继续)?(?:实施|施工|执行|修缮|维护|验收|发放|部署|试运行|复核))?'
_FOCUS_MODIFIER = rf'(?:(?:{_FOCUS_TIME})(?:的)?{_FOCUS_PHASE})?'


def _focused_question(assistant, name):
    topic = re.escape(name)
    return re.fullmatch(
        rf'(?:关于|对于)?{topic}(?:呢|还需核实吗|要重新审议吗|还需确认吗|是否要保留|还有变更吗|'
        r'(?:的)?(?:意见|决定|结论)(?:是否仍然有效|是否仍有效|还有效吗|要改吗|保留吗))?[?]'
        rf'|请(?:再|重新)?确认{topic}的(?:选择|决定|结论)[.。]?'
        rf'|(?:回到|再谈|继续讨论){topic},{_FOCUS_MODIFIER}'
        r'(?:还|仍)(?:要|需要)按(?:原|之前的)(?:决定|方案)(?:执行)?吗[?]',
        _normal(assistant))


def _focused_verdict(user):
    statement = user.strip()
    reason = re.fullmatch(
        r'(?P<verdict>.+?)[，,。；;]\s*(?:因为|由于|(?:理由|原因)\s*[:：=＝])'
        r'\s*(?P<reason>[\s\S]*)', statement)
    verdict = reason['verdict'] if reason else statement
    text = _normal(verdict)
    reversal = _FOCUSED_REVERSAL.fullmatch(text)
    discontinue = _FOCUSED_DISCONTINUE.fullmatch(text)
    if reversal or discontinue:
        action = 'reject' if discontinue or reversal['verb'] in ('否决', '拒绝') else 'accept'
        if not reason:
            return action, verdict, []
        exact = reason['reason'].strip().rstrip('。.').rstrip()
        if not re.fullmatch(r'[^。.!！？?；;，,\r\n]{1,100}', exact):
            # Compound replies need the ordinary evidence path or clarification.
            return None, verdict, []
        return action, verdict, ['用户理由：' + exact]
    return None


def needs_focus(user):
    return bool(_focused_verdict(user) or _FOCUSED_WITHDRAWAL.fullmatch(_normal(user)))


def focused_change(items, assistant, user, ops):
    verdict = _focused_verdict(user)
    if verdict is None and not _FOCUSED_WITHDRAWAL.fullmatch(_normal(user)):
        return None
    candidates = [i for i in items if not i.get('superseded_by')
                  and _focused_question(assistant, _normal(i['topic']))]
    if len(candidates) != 1:
        return None
    item = candidates[0]
    subjects = Subjects(assistant, [i['topic'] for i in items])
    if subjects.mentioned(assistant) != {_normal(item['topic'])}:
        return None
    if (item['status'] not in ('accepted', 'rejected') or item['basis'] != 'explicit'
            or not item.get('source') or item.get('useful') is False):
        return None
    if len(ops) > 1 or any(_normal(op['topic']) != _normal(item['topic'])
                           or op.get('target_id') not in (None, item['id']) for op in ops):
        return None
    if verdict:
        action, quote, reasons = verdict
        if action and item['status'] == {'reject':'accepted', 'accept':'rejected'}[action]:
            return item, action, quote, reasons
        return None
    return item, 'withdraw', user.strip(), []


def relative_confirmation(quote):
    choice = r'(?:这个|这项|此|该|那个|那项)(?:方案|办法|做法|选项)?'
    return bool(re.fullmatch(
        rf'(?:我(?:们)?)?(?:那(?:就)?|就|还是|仍然)?'
        rf'(?:(?:按|照)(?:{choice}|它)(?:办|执行|来)'
        rf'|(?:选|用|采用|采纳|接受)(?:{choice}|它)|这样办|它了)(?:吧)?[。.]?',
        _normal(quote)))


def adjacent_choice_evidence(assistant, user, topic, proof, names, reasons):
    """A relative confirmation binds only to a unique, nearby proposal."""
    tail = _normal(user[proof['end']:])
    head = _normal(user[:proof['start']])
    if not re.fullmatch(r'(?:(?:好|行|可以)[,。])?', head):
        return False
    if not re.fullmatch(r'[.。]*(?:[,。]?(?:因为|由于|(?:原因|理由)[:=])[^,。!?;]{1,100}[.。]?)?',
                        tail):
        reason = adjacent_reason(user, proof['end'], reasons)
        if (not reason or not re.fullmatch(r'[^,。.!?;]{1,100}', _normal(reason['quote']))
                or not re.fullmatch(r'[.。]?', _normal(user[reason['end']:]))):
            return False
    subjects = Subjects(assistant, names)
    if subjects.mentioned(subjects.visible) != {_normal(topic)}:
        return False
    name = re.escape(_normal(topic))
    proposal = re.fullmatch(
        rf'(?P<prefix>[^,。.!?;“”「」"、]{{0,48}}?)(?:可以|建议|要不要|是否|不妨)'
        rf'(?:恢复(?:到|为)?|回到|改回|换回|重新(?:采用|采纳|选用)|采用|选用|用|选){name}[。.?]?',
        _normal(assistant))
    if not proposal:
        return False
    prefix = proposal['prefix']
    return not (_reported(prefix) or re.search(
        r'不$|不应|不能|不宜|不可|不得|没有|并非|未必|不是|或|另|二选一|假如|如果'
        r'|可以|建议|不妨|要不要|是否|并且|同时|还是|也$',
        prefix))


def named_return_evidence(topic, proof, names):
    """An explicit return identifies the destination in the original verdict."""
    if _normal(topic) not in Subjects(proof['quote'], names).mentioned(proof['quote']):
        return False
    name = re.escape(_normal(topic))
    return bool(re.search(
        rf'(?:(?:改回|换回|回到|恢复(?:到|为)?|重新采用|重新采纳|重新选用)'
        rf'|(?:调|改|换)(?:回|回来)[,。]?(?:那)?(?:就|先用)?){name}',
        _normal(proof['quote'])))


def names_reversal(sentence, topic, kind, subjects):
    """Opposite decisions need an actual verdict naming the subject."""
    if _normal(topic) not in subjects.mentioned(sentence):
        return False
    direction = (r'采纳|采用|同意|接受|选用|\b(?:adopt|accept|approve|use)\b' if kind == 'accept'
                 else r'否决|拒绝|不(?:再)?采用|放弃|\b(?:reject|decline)\b')
    return bool(re.search(direction, sentence, re.I))


def replacement_reference(user, topic, items):
    """Resolve an omitted old ID only from a literal old/new clause pair."""
    visible = _speaker_text(user)
    text = _normal(visible)
    if _HIDDEN in visible:
        return None
    new = re.escape(_normal(topic))
    matches = []
    for item in items:
        old = re.escape(_normal(item['topic']))
        if old == new or item.get('superseded_by') or item.get('useful') is False:
            continue
        if item['status'] != 'accepted' or item['basis'] == 'manual':
            continue
        if re.fullmatch(rf'(?:我(?:们)?)?(?:不再使用|不再采用|不再用|弃用|停用|不用|放弃)'
                        rf'{old}[,;。](?:我(?:们)?)?(?:改用|改为|改成|换成|转用){new}[.。]?', text):
            matches.append(item)
    return matches[0] if len(matches) == 1 else None


def withdrawal(items, user):
    """Require an entire first-person statement and one current, literal subject."""
    if len(user) > 256 or not re.search(r'撤回|收回|撤销|withdraw|retract', user, re.I):
        return None
    text = _normal(user)
    # A neighbouring sentence may only preserve a different named decision.
    known = {_normal(i['topic']) for i in items if i['status'] in ('accepted','rejected')}
    kept, remaining = set(), []
    for clause in re.split(r'[。;]',text):
        same = re.fullmatch(r'(.+?)(?:保持原样|不变|维持原样|保持不变|照旧)',clause)
        if same and same[1] in known:
            kept.add(same[1])
        elif clause:
            remaining.append(clause)
    text='。'.join(remaining)
    matches = []
    for item in items:
        if item.get('superseded_by') or item.get('useful') is False:
            continue
        name = re.escape(_normal(item['topic']))
        if not name or _normal(item['topic']) in kept:
            continue
        direction = {'accepted':'采纳|采用|同意|选择|确认|批准',
                     'rejected':'否决|拒绝|不采用'}.get(item['status'])
        if direction is None:
            continue
        subject = rf'(?:对|关于)?(?:{direction})?{name}(?:的)?'
        verdict = rf'(?:(?:{direction})(?:决定|意见)?|决定|决议|结论|表态|选择)'
        statement = (_RETRACT + r'(?:之前|此前|刚才|原来|先前)?(?:的)?'
                     + rf'(?:{subject}{verdict}|(?:{direction}){name}(?:这(?:一|个)决定)?)'
                     + _DEFER)
        english = rf'i(?:withdraw|retract)mydecision(?:on|about){name}[.]?'
        if re.fullmatch(statement, text) or re.fullmatch(english, text):
            matches.append(item)
    return matches[0] if len(matches)==1 else None


def local_withdrawal(items, user, ops):
    """A two-clause change can undo one decision and explicitly adopt another."""
    parts = re.split(r'[。；;]', user.strip().rstrip('。；;'))
    if len(parts) != 2:
        return None, []
    old = withdrawal(items, parts[0])
    if not old:
        return None, []
    choices = [op for op in ops if op['op'] == 'accept' and op.get('basis') == 'explicit'
               and _normal(op['topic']) != _normal(old['topic'])
               and op.get('target_id') != old['id']
               and re.fullmatch(r'(?:我(?:们)?)?(?:现在)?(?:改用|改为|改成|换成|转用)'
                                + re.escape(_normal(op['topic'])), _normal(parts[1]))
               and _decision_evidence(user, op.get('evidence'), 'accept', op['topic'])
               and _quote(parts[1], op.get('evidence'))]
    if len(choices) != 1:
        return None, []
    return old, [dict(choices[0], supersedes=None)]


# Speaker and intent guards only veto a proposed verdict. They never infer one.
# Evaluate reporting verbs in the lead-in to the decision, not its object.
# For example, forwarding may be the feature being rejected.
_REPORTED = re.compile(
    r'^(?:甲|乙|丙|丁|[甲乙丙丁]方|(?:子?代理|agent|助手|审稿人|评审|发言人)\s*[a-z0-9_-]{0,12})[:：]'
    r'|(?:例(?:子|如)|举例|示例|演示|样例|假设|示意|例句|样稿|引例|发来|转来|附上|留言|来信|回信|记录|原文)(?:如下)?[:：]'
    r'|(?:顾问|同事|他|她|他们|对方|别人|组长|助手|经理|评审)(?:想|要|打算|想要|打算要|要求|试图)$'
    r'|据说|转述|转达|转告|传话|复述|照录|摘录|原话|引述|(?:转发|引用)(?=了|如下|[:：]|$)'
    r'|(?:留言|发言|批注|反馈|写道|写着|回复|回信|建议|提议|主张|提到|表示|认为|要求|希望|坚持|发话|发来(?:一.{0,3})?(?:文字|字|消息)|'
    r'提案|意见|观点|看法|说法|原文|指示|说|称)(?:里|中|上|是|为|要|应该|应|请|说|道|写的是|如下|[:：]|我们?|你们?){0,5}[“「‘"]?$'
    r'|(?:他|她|别人|同事|助手|你|对方|评审员?|测试员|开发者|负责人|模型|子代理|机器人|agent|codex)'
    r'(?:们)?[a-z0-9_-]{0,12}(?:的)?(?:说|称|建议|提议|提出|认为|表示|倾向|希望|要求|主张|决定|'
    r'选择|支持|反对|回复|意见|结论|[:：])'
    r'|\b(?:said|says|suggested|suggests|proposed|recommends?|recommended|wrote|writes|reports?|relayed)\b', re.I)
_PERSONAL = re.compile(
    r'(?:^|[,，]|但(?:是)?|而|不过)(?:至于)?我(?:们)?(?:自己|本人|这边)?(?:最终|明确|现在|已|仍然?|还是|另行)?'
    r'(?:决定|确认|同意|采纳|采用|选择|选用|选|要|用|拍板|否决|拒绝|放弃|不采用|不同意|保留)'
    r'|(?:^|\b(?:but|however)[, ]+)(?:i|we) (?:decide|choose|accept|reject|confirm)\b', re.I)
_VERDICT = re.compile(r'决定|确认|同意|采纳|采用|选用|选定|拍板|否决|拒绝|放弃|保留|改用|启用|使用|'
                      r'\b(?:adopt|accept|approve|reject|use|keep)\b', re.I)


def _reported(text):
    # A first-person decision resets a previous speaker after a clause break.
    text = unicodedata.normalize("NFKC", text).strip()
    personal = list(_PERSONAL.finditer(text))
    if personal:
        text = text[personal[-1].start():]
    verb = _VERDICT.search(text)
    marker = verb or _RETRACTION.search(text)
    prefix = text[:marker.start()] if marker else text
    if re.search(r'(?:^|[,，])我(?:们)?(?:自己|本人|这边)?(?:仍然?|最终|明确|现在|已|还是)?$', _normal(prefix)):
        return False
    if re.search(r'(?:员|者|师|长|代表|经理|助理|主管|甲方|乙方|评审|团队|小组|同伴)(?:已|也|先|确认|明确|最终)?$', prefix):
        return True
    return bool(_REPORTED.search(prefix.strip()) or _REPORTED.search(_normal(prefix))
                or _REPORTED.search(prefix.split(',')[0])
                or (verb and _REPORTED.search(text[:verb.end()])))


_UNDECIDED = re.compile(
    r'暂缓|暂且|待定|未定|待确认|再考虑|先别|先不|暂不|暂时不|还没(?:有)?(?:定|决定|确认|拍板)'
    r'|(?:未|不)(?:做)?(?:决定|确认|拍板|表态|定案)|(?:先|只|再|想|请)?(?:讨论|评估|比较|探讨|考虑|分析)一下'
    r'|^(?:先|只|再|想|请)?(?:讨论|评估|比较|探讨|考虑|分析|看看|研究)|^(?:假如|假设|如果|若)'
    r'|(?:吗|么|呢)[。！!]?$|\b(?:undecided|maybe|defer|consider|pending|might|could|would|perhaps)\b', re.I)


# An option name or parameter may be formatted as inline code. Keep the
# speaker and the decision verb outside the literal, never inside quoted code.
_LITERAL = re.compile(r'(?<!`)`[a-zA-Z0-9_./@+:-]+(?:[=:] *[a-zA-Z0-9_./@+:-]+)?`(?!`)')


# Delimit sentences on the original index. Decimal points, file names,
# abbreviations and list markers are not speaker changes.
_STOP = re.compile(r'[。！？!?；;\n]|(?<!\b[A-Za-z0-9])(?<!\bDr)(?<!\bMr)(?<!\bMs)\.(?=\s|$)', re.I)
_EMBEDDED = re.compile(
    r'^[ \t]*>[^\n]*|(?P<fence>`{3,}|~{3,}).*?(?:(?P=fence)|\Z)'
    r'|(?:“[^”]*[”]|「[^」]*[」]|『[^』]*[』]|‘[^’]*[’]|"[^"]*")'
    r'|(?<!\w)\x27[^\n\x27]*\x27(?!\w)|`[^`\n]*`'
    r'|[“「『‘"`].*\Z', re.M | re.S)
_HIDDEN = '\ufffc'


def _speaker_text(user):
    """Hide foreign speech, including its punctuation, without moving offsets.

    Both the proposed choice and later corrections must come from the user.
    In particular a full stop inside an example cannot end the example.
    Inline parameter names remain subject to the ordinary literal guard.
    """
    def mask(match):
        text = match[0]
        # A quoted object following an explicit verb is a value, provided
        # that it does not itself contain a decision or qualification.
        if (re.fullmatch(r'[“「『"][\w ./+-]{1,48}[”」』"]',text)
                and re.search(r'(?:采用|使用|选用|启用|否决|选择|拒绝|改用|保留|\buse)\s*$',
                              user[max(0,match.start()-16):match.start()],re.I)
                and not (_VERDICT.search(text) or _UNDECIDED.search(text) or _RETRACTION.search(text))):
            return ' ' + text[1:-1] + ' '
        if _LITERAL.fullmatch(text) and not _VERDICT.search(text):
            return text
        return _HIDDEN * len(text)
    return _EMBEDDED.sub(mask, user)


def _conditional(text):
    return bool(re.search(r'如果|假如|假设|假定|倘若|只要|^若',_normal(text))
                or re.search(r'\b(?:if|suppose|hypothetically)\b',text,re.I))


def _speaker_start(left, exact):
    # A topic may precede a first-person choice. A reporting prefix
    # attached to that choice still wins, even before "I" or "我".
    boundary = max(left.rfind(c) for c in ',，' + _HIDDEN)
    if boundary >= 0 and _reported(left) and not _conditional(left):
        fragment = left[boundary+1:] + exact
        personal = re.match(r'[^,，:：。?!？！”“]{0,24}?(?=我(?:们)?(?:自己|本人|这边)?'
                            r'(?:最终|明确|现在|已|仍然?|还是|另行)?(?:决定|确认|采纳|同意|采用|否决|拒绝|保留))',fragment)
        if personal and not _reported(personal[0]) and not re.search(r'说|建议|意见|声称|转述|如果|假设',personal[0]):
            return left[boundary+1:]
    return left


def _context(user, visible, start, end):
    """Keep the original sentence for display and limit the guards to it."""
    previous = 0
    for stop in _STOP.finditer(visible):
        if stop.end() > start:
            break
        previous = stop.end()
    after = end
    if end and not _STOP.match(visible,end-1):
        stop = _STOP.search(visible,end)
        after = stop.end() if stop else len(visible)
    return previous,after,user[previous:after]


def _uncommitted(before, left, exact, right, clause, scope):
    # A reported speaker normally carries over commas, until the user explicitly
    # takes ownership. Do not let a quote or question about a sibling veto it.
    if '`' in clause and re.search(r'确认|决定|启用|采用|接受|同意|使用|选用|选择|改用|否决|拒绝|放弃|保留|'
                                   r'\b(?:adopt|accept|approve|reject|use)\b', _LITERAL.sub('', clause)):
        clause = _LITERAL.sub('', clause)
    if (re.search(r'[?？“”「」‘’"`]', clause)
            or re.search(r'是否|能否|可否|要不要|能不能|可不可以', scope)):
        return True
    # Someone else's view inside the user's reason cannot change who made
    # the preceding explicit decision. Keep the reason in the stored quote.
    lead = re.split(r'[,，](?=因为|由于|为了|所以|考虑到|原因是)', exact, maxsplit=1)[0]
    if _PERSONAL.search(_normal(lead)):
        exact = lead
        clause = re.split(r',(?=因为|由于|为了|所以|考虑到|原因是)', clause, maxsplit=1)[0]
    # In a forwarded block, the attribution can be on its own line.
    if not left.strip() and before.endswith('\n'):
        previous = before.rstrip().split('\n')[-1]
        if re.search(r'[:：]$', previous) and _reported(previous):
            return True
    if re.search(r'(?:仅|只)(?:作|供|为)(?:展示|演示|示例|参考|举例|讨论)[。.！!：:]\s*$',before):
        return True
    prefix = left + exact
    if re.search(r'(?:的)?(?:意见|原话|评语|回复|建议|提议|发言|结论)(?:是|如下)?[:：]\s*$',left):
        return True
    if _reported(prefix) or _conditional(prefix):
        return True
    # “采用 A，我还没决定” qualifies this proposal. “采用 A，B 暂缓” does not.
    tail = re.split(r'[,，]', right, maxsplit=1)
    if len(tail) == 2:
        following = _normal(tail[1])
        if re.match(r'^(?:但|不过)?(?:我|我们)?(?:只(?:是)?(?:个)?(?:转述|举例|例子|示例|假设)|'
                    r'还没|尚未|未曾|没说|未表态|没拍板)', following):
            return True
        # A request to ratify this proposal is different from a question
        # about another named topic after the comma.
        if re.match(r'^(?:你(?:觉得|看)|这样(?:做)?|这(?:个方案|样安排))?'
                    r'(?:可以吗|行吗|好吗|行不行|好不好|可不可以|可行吗|合适吗|对吗|'
                    r'可以不|怎么样|如何[?]?$|没问题吧|有问题吗|你怎么看)', following):
            return True
        decided = re.search(r'决定|确认|确定|明确|拍板|最终',_normal(clause))
        if not decided and re.search(r'是否|能否|可否|会不会|是不是|有没有|够不够|值不值|能不能|'
                                     r'合不合适|^(?:成本|风险|代价|开销|性能|延迟).*?[?]|'
                                     r'^(?:这样|这(?:个方案)?|真的|确实)?(?:能|可以|会|足以|够|有|需要|值得|支持)'
                                     r'[^,。!?]*(?:吗|么|呢)[?]?$', following):
            return True
    return bool(_UNDECIDED.search(_normal(scope)) or _UNDECIDED.search(scope))


_CHOICE = re.compile(
    r'确认|确定|决定|采纳|采用|选择|选用|同意|改用|保留|启用|增加|新增|批准|接受|使用|提供|通过|完成|上线')
_REASON = re.compile(
    r'^(?:这样|是)?(?:因为|由于|为了|方便|便于|帮助|让|给|供|照顾|考虑到|面向|避免|以免|以便|满足|原因是|针对|服务|适合)'
    r'|^这样|^[^,。;!?]{0,12}(?:人员|用户|客户|顾客|访客|读者|学员|居民|老人|设备|系统|环境|网络|机房)不')
_OPPOSED = re.compile(r'我(?:们)?(?:决定|还是|最终)?(?:不|拒绝|放弃|否决)|撤回|撤销')
_PENDING_BRANCH = re.compile(
    r'^(?:不过|而|但(?:是)?|然而)?([^,。;!?]{1,32}?)(?:尚未|暂未|还没|还未|未定|待定|未选|未完成|未通过|待确认|仍未|暂缓)')
_REVERSAL = re.compile(
    r',(?:但(?:是)?|不过|然而|可是|后来|随后)?'
    r'(?:我(?:们)?|现在|最终|最后|已经|决定|还是|又|改为|明确|刚刚|刚才|要){0,5}'
    r'(改变?主意|反悔|撤回|撤销|收回|取消|暂缓|放弃|不(?:再|会|想)?(?:采用|用|选用|同意)|拒绝|否决)'
    r'([^,。;!?]*)')


def _decision_scope(clause, topic):
    """Limit polarity checks to the decision. Never change source text or offsets."""
    parts = clause.split(',')
    if len(parts) < 2:
        return clause
    target = _normal(topic)
    subjects = [p for p in parts if _CHOICE.search(p) and not _REASON.match(p)]
    if not subjects:
        return clause
    main = _normal(subjects[0])
    scoped = []
    for part in parts:
        text = _normal(part)
        # Keep the target's own refusal, even in an explanation. A visitor
        # declining an app is not the user declining a printed alternative.
        if (_OPPOSED.search(text) or (target and target in text and target not in main)):
            scoped.append(part)
            continue
        if _REASON.match(text):
            continue
        # A saved effort in a workflow is a benefit, not an instruction
        # to stop using the selected option.
        if (part != subjects[0] and re.search(r'确认|决定|选定|采用',main)
                and re.match(r'^[^,。;!?]{1,20}(?:时|后|就)(?:再也|就|也)?不用(?:再|逐|每|挨|手动|重复)',text)):
            continue
        # A confirmed update may say that a different branch is still pending.
        # Never strip a qualification of the choice itself or the user's doubt.
        pending = _PENDING_BRANCH.match(text)
        if (pending and part != subjects[0] and pending[1] not in main
                and not re.search(r'我|这|该|其实|只是|决定|采用|选择', pending[1])
                and re.search(r'确认|确定|已完成|已通过|已上线', main)):
            continue
        scoped.append(part)
    return ','.join(scoped) or clause


def _withdrawn(text):
    """Check later clauses even when the supplied quote ends at the first comma."""
    choice, *later = text.split(',')
    for part in later:
        pending = _PENDING_BRANCH.match(part)
        if pending and pending[1] in choice:
            return True
    for reversal in _REVERSAL.finditer(text):
        subject = reversal[2].rstrip('了')
        if (not subject or subject in text[:reversal.start()]
                or re.fullmatch(r'(?:该|这|刚才|上述|原来|之前|前面|先前|前述)(?:个|项|一|一项|的)?'
                                r'(?:决定|决策|方案|建议|选择|说法|做法|表态|意见|话|样做)|它', subject)):
            return True
    return False


# Check the rest of the same submission. A strong stop ends the quoted
# sentence, but it does not finalize the user's decision.
_RETRACTION = re.compile(r'撤[回销消掉]|收回|作废|无效|不算(?:数)?|(?:就)?当(?:作)?我没说(?:过)?|算我没说(?:过)?|不作数|取消|改变?主意|反悔|推翻|暂缓|先不定|(?:暂时|先)?搁置|改为待定|'
                         r'\b(?:retract|withdraw|rescind|take (?:it |that )?back|scratch that|disregard that|never mind|hold off|changed? (?:my|our) mind(?:s)?)\b', re.I)
_BACKREF = re.compile(
    r'(?>我(?:们)?|刚才|刚刚|前面|之前|上面|上述|上文|上|前|方才|后面?|最后|这|那|该|此|原来|先前|'
    r'第?一|个|项|句|次|条|的|话|全部|一律|决定|决策|方案|提议|建议|说法|表态|意见|选择|安排|结论|定论|判断|'
    r'同意|否决|拒绝|采纳|批准|确认|它|了|吧|先|现在|要|把|将|对此|对|关于|做法|承诺|指令|有效|无效|回答|回复|一下)*$')
_COPY = re.compile(r'^(?:以上|上面|上述|刚才|前面|那|这|前一句|上一句)(?:的|段|一|句|话|内容|文字|都|只|仅|是)*'
                   r'(?:[^,。!?]{0,15}的)?(?:原话|原文|发言|提议|意见|建议|转述|引文|引用|示例|举例|例子)'
                   r'|^(?:那|这|以上|刚才|前面)(?:只是|是|仅是|只不过是)?(?:别人|他|她|同事|对方|他们|她们)的(?:选择|决定|意见|要求|结论|说法)'
    r'|^(?:我(?:们)?)?(?:只是?|仅是?|仅仅是?)(?:在)?(?:转述|引用|转发|转达|传话|转告|复述|举例)'
                   r'|^(?:i(?: am|\'m)? )?(?:just |only )?(?:quoting|relaying)\b', re.I)


_DISAVOW = re.compile(
    r'^(?:而|但(?:是)?|不过)?(?:我(?:们)?(?:自己|本人|这边)?(?:还|尚|暂|并|先|仍)?(?:没(?:有)?|未|不)'
    r'(?:作出?|做出?|下|给出?|表过)?(?:决定|结论|意见|定案|确认|拍板|同意|表态|定|批准|选择)'
    r'|(?:这|那|以上|上述|上面|前面|刚才|前一句)(?:一句|句|段|条|个|话|内容|意见|只是|仅是|都是|都|是)*'
    r'(?:不是我|并非我|不代表我|.{1,12}(?:说|提出?|建议|决定)的$|.{0,14}的(?:提议|意见|建议|主张|发言|表态|原话|说法|要求))'
    r'|(?:不是|并非|不代表)我(?:的|本人|决定|同意|确认)|(?:仅供|只供)(?:讨论|参考))'
    r'|\b(?:not (?:my|our) (?:choice|decision|approval)|(?:i|we) (?:have not|haven.t) decided)\b', re.I)

_LABEL = re.compile(r'^\s*[(【\[]?([a-z]|\d{1,3})\s*[/、.：:)】\]]',re.I)


class Subjects:
    """Index the submission once, independently of the order of proposed edits.

    A different named subject can take over a trailing qualification. Names
    alone cannot authorize any edit. Offsets always refer to the raw text.
    """
    def __init__(self, user, names):
        self.visible = _speaker_text(user)
        self.names = {_normal(name) for name in names if name}
        self.parts = []
        if len(self.names) > 1:
            for m in re.finditer(r'[^，,。！？!?；;\n]+', self.visible):
                mentioned = self.mentioned(m[0])
                if mentioned:
                    self.parts.append((m.start(), m.end(), mentioned))

    def mentioned(self, raw):
        text = _normal(raw)
        # A sub-string inside a longer name does not refer to both objects.
        present = {n for n in self.names if n in text}
        if len(present) < 2:
            return present
        found = set()
        for name in sorted(present, key=len, reverse=True):
            if name in text:
                found.add(name)
                text = text.replace(name, '\0')
        return found

    def window(self, user, topic, start, end):
        left, right = 0, len(user)
        if not self.parts:
            return left, right
        target = _normal(topic)
        for a,b,names in self.parts:
            if target in names:
                continue
            if b <= start:
                left = b + 1
            elif a >= end and not _REASON.match(_normal(user[a:b])):
                right = a
                break
        return left, right


def _later_veto(rest, topic, choice, kind, line, subjects):
    """Resolve a named undo to its subject and an implicit undo to the last choice."""
    subject = _normal(topic)
    label = _LABEL.match(line)
    nearest = True
    for raw in re.split(r'[，,]', _STOP.sub(',',rest)):
        part = unicodedata.normalize('NFKC',raw).strip().lower()
        if not part:
            continue
        short = _normal(part)
        names = subjects.mentioned(part)
        if names and not _REASON.match(short):
            nearest = subject in names
        if nearest and (_COPY.match(part) or _DISAVOW.search(short) or _DISAVOW.search(part)):
            return True
        if nearest and re.fullmatch(r'(?:这样|这(?:个方案|样做))?(?:可以吗|行吗|好吗|是否可行|可行吗|合适吗|你怎么看)',short):
            return True
        if _reported(part):
            # A disclaimer after another speaker's proposal qualifies that
            # proposal, even though it cannot be a decision of our own.
            if _VERDICT.search(part):
                nearest = False
            continue
        if (_REASON.match(short)
                or re.search(r'[“”「」"`]|^(?:如果|假设|假如|若|是否|能否)',part)):
            continue
        marker = _RETRACTION.search(part)
        named = subject in names
        if marker and not re.search(r'(?:不|没|未|别|无需|不必|不要|没有|没说|\bnot |\bnever |n.t )$',part[:marker.start()]):
            obj = _normal(part[:marker.start()]+part[marker.end():])
            obj = re.sub(r'^(?:但(?:是)?|不过|然而|所以|还是|改为|其实|决定|更正(?:一下)?|请|:)+','',obj)
            tagged = re.fullmatch(r'(?:[^:]{1,10}:)?(?:第)?([a-z]|\d{1,3})(?:[这那]?[项条句]|的决定)?',obj)
            if tagged and label and tagged[1] == label[1].lower():
                return True
            # A new, named object does not rescind a neighbouring choice.
            english = re.fullmatch(r'(?:(?:actually|instead|sorry|wait) )?(?:(?:i|we) ?)?(?:that|it|(?:my|our) (?:decision|approval))?\.?',
                                   ' '.join((part[:marker.start()]+part[marker.end():]).split()))
            collective = re.search(r'(?:一并|全部|都|全数|这两项|两条|两项|所有)(?:一起)?(?:撤|收回|作废|取消)|(?:撤回|取消|收回)(?:全部|所有|这两项|两项)',short)
            if named or collective or (nearest and (_BACKREF.fullmatch(obj) or (obj and obj in choice) or english)):
                return True
        if named and kind == 'accept' and re.search(r'不(?:再)?(?:采用|同意|选用|使用)|放弃|否决|拒绝',short):
            return True
        if _CHOICE.search(short) or re.search(r'否决|拒绝|放弃|弃用|不同意|不采用|\b(?:adopt|accept|reject|approve)\b',part):
            nearest = False
    return False


def _decision_evidence(user, claimed, kind, topic='', prior=None, subjects=None):
    """A substring is insufficient when its local context contradicts the verdict.

    This is a conservative veto, not an intent classifier. Never invert a decision.
    An ambiguous excerpt can be resolved by a later explicit user response.
    """
    exact = _quote(user, claimed)
    if not exact or user.count(exact) != 1:
        return None
    start = user.index(exact)
    end = start + len(exact)
    subjects = subjects or Subjects(user, [topic])
    visible = subjects.visible
    if _HIDDEN in visible[start:end]:
        return None
    lo, hi = subjects.window(visible,topic,start,end)
    a, b, sentence = _context(user,visible,start,end)
    excerpt = visible[start:end]
    left = _speaker_start(visible[max(a,lo):start],excerpt)
    right = visible[end:min(b,hi)]
    # Keep independent clauses separate ("不用 A，改用 B").
    clause = re.split(r'[,，]', left)[-1] + excerpt + re.split(r'[,，]', right)[0]
    clause = unicodedata.normalize("NFKC", clause).casefold()
    if len(sentence) > 600:
        return None
    scope = _decision_scope(clause, topic) if kind == 'accept' else clause
    compact = _normal(scope)
    stop = _STOP.search(visible,start)
    cut = min(end,stop.start()) if stop else end
    if _later_veto(visible[cut:], topic, compact, kind, visible[:cut].split('\n')[-1], subjects):
        return None
    # The quoted text may omit the operator and include only its object.
    if left and _reported(left) and not (
            _PERSONAL.match(exact) and re.search(r'(?:[,，]|但(?:是)?|不过|然而|\bbut)\s*$',left,re.I)):
        return None
    if _uncommitted(visible[:start], left, excerpt, right, clause, scope):
        return None
    if re.search(r'(?:没有|没|并未|尚未|未曾|不是|并非|还未|暂未)(?:决定|说|要求|同意|明确|打算)?(?:要)?'
                 r'(?:采纳|采用|选|用|接受|同意|拒绝|否决|放弃|回滚|不|要|确定|决定)', compact):
        return None
    # A single explicit replacement can name the retired choice first.
    if kind == 'accept':
        retirement = r'(?:放弃|弃用|停用|不用|不再用|不再采用|取消)'
        if (re.match('^'+retirement, compact)
                or (prior and re.search(r'(?<!不)'+retirement+re.escape(_normal(prior))+r'[,。;]',compact))):
            compact = re.split(r'(?=改用|改为|改成|恢复|换成|转用)', compact, maxsplit=1)[-1]
    if kind == 'accept' and _withdrawn(_normal(exact + right)):
        return None
    if kind == 'accept' and (
            re.search(r'不(?:再|要|会|想|准备|打算|考虑|建议)?(?:采纳|采用|选|用|接受|同意|支持|保留|做|启用)'
                      r'|不要|拒绝|否决|放弃|弃用|回滚|暂缓|未定|待定|再考虑|未采纳', compact)
            or re.search(r"\b(?:no|not|never|reject|decline|don['’]t|didn['’]t)\b", clause)):
        return None
    if kind == 'reject' and (
            (re.search(r'采纳|采用|接受|同意|保留', compact) and not re.search(
                r'不|拒绝|否决|放弃|弃用|回滚', compact))
            or re.search(r'不(?:要|会|想|准备|打算)?(?:拒绝|否决|放弃|弃用|回滚)', compact)
            or re.search(r"\b(?:not|never|don['’]t|didn['’]t)\s+(?:reject|decline|revert)", clause)):
        return None
    return dict(quote=exact, start=start, end=end, sentence=sentence.strip())


def _shared_evidence(ops, subjects, user):
    """Do not transfer a named decision to another, unmentioned sibling."""
    uses = {}
    for n, op in enumerate(ops, 1):
        if op.get('basis') == 'explicit' and op.get('evidence'):
            uses.setdefault(_normal(op['evidence']), {})[n] = _normal(op['topic'])
    excluded = set()
    for quote, topics in uses.items():
        if len(topics) > 1 and not re.search(r'(?:全部|所有|两项|两者|都|均|一起|一并|both|all)', quote):
            excluded.update(n for n, topic in topics.items() if topic not in quote)
    # Different excerpts can still refer to the same sibling, even when
    # the model submits only one operation. Compare actual open subjects.
    request = _normal(user)
    for quote, topics in uses.items():
        mentioned = subjects.mentioned(quote)
        ids = set(re.findall(r'(?<![a-z0-9])p[1-9][0-9]*(?![a-z0-9])',quote))
        for index, name in topics.items():
            target = ops[index-1].get('target_id')
            if name in mentioned or (target and target.lower() in ids):
                continue
            # Never treat a neighbour's name in the old side of a
            # replacement as evidence against the chosen alternative.
            old = _normal(ops[index-1].get('supersedes') or '')
            other = any(label not in name and label != old for label in mentioned)
            deferred = name in request and re.search(
                re.escape(name)+r'(?:先|仍|暂|尚|还)*(?:未定|待定|缓|不定|再议|没定|不决定|待确认)', request)
            if (target and ids) or (other and (target or name in request)) or deferred:
                excluded.add(index)
    return excluded


def _parallel_choice(user, assistant, old, decision):
    """A named alternative can also be an independent, retained option."""
    name = re.escape(_normal(old))
    if re.search(r'(?<!不)(?:放弃|弃用|停用|不再用|不再保留|替换|取代|代替)' + name, _normal(user)):
        return False
    if re.search(r'另行|同时保留|并存|并行采用|不替代|不替换|不取消', decision):
        return True
    for text in (user, assistant):
        if re.search(r'(?<!不)(?:保留|沿用|继续使用|不取消|不替换)' + name
                     + '|' + name + r'(?:继续使用|照旧|仍保留)', _normal(text)):
            return True
    return False


def adjacent_reason(user, end, reasons):
    """Cite only a unique verbatim reason immediately after the user's decision."""
    for reason in reasons:
        if not reason.startswith('用户理由：'):
            continue
        raw = reason.removeprefix('用户理由：').strip()
        if not raw or len(raw)>100 or user.count(raw)!=1:
            continue
        pos = user.index(raw)
        if pos >= end and re.fullmatch(r'[\s。！？!?；;，,]*(?:(?:原因|理由)\s*[:：=＝]|因为|由于)?\s*',
                                       user[end:pos]):
            return dict(quote=raw, start=pos, end=pos+len(raw))
    return None
