"""Create a private, two-sided reading list for checking revisions."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata

CITE = r'\[\s*\d+(?:\s*[,、~–—-]\s*\d+)*\s*\]|【\s*\d+(?:\s*[,、~–—-]\s*\d+)*\s*】'
NUM = r'(?:[Pp]\s*)?(?:[<>=≤≥±−+\-]\s*)?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?'
UNIT = (r'(?:%\s*|‰|个百分点|°C|°F|(?:μg|μm|μL|mg|kg|km|cm|mm|min|ms|mL|ml|ha|h|g|m|s|d|L|K|kPa|Pa|dB|Hz|mol|mmol)'
        r'(?:[23])?(?:[/·][A-Za-zμ]+(?:[−-]?\d+)?)?(?![a-zA-Z])|公顷|厘米|毫米|千米|小时|'
        r'分钟|年|月|日|天|次|个|组|份|种|株|例|处|人|项|级|秒|倍|米|时|分|点|对|块|场)')
TOKEN = re.compile(r'(?P<cite>'+CITE+r')|(?P<number>'+NUM+r'\s*'+UNIT+r'?)')
RISK = re.compile(r'无显著|不显著|显著|未能|未见|未|不|无|并非|不能|尚|仅|都|均(?!值|衡|匀)|各|分别|'
                  r'至少|至多|约|长于|短于|低于|高于|大于|小于|减少|增加|下降|上升|导致|相关|提示|可能|证实|证明|[<>≤≥]')


def extract(text):
    tokens, flags = [], []
    for line_no, raw in enumerate(text.splitlines(), 1):
        for s in re.findall(r'[^。！？]+[。！？]?', raw):
            normalized = unicodedata.normalize('NFKC', s)
            loc = dict(line=line_no, context=s.strip())
            for m in TOKEN.finditer(normalized):
                value = re.sub(r'\s+', '', m[0])
                tokens.append(dict(kind=m.lastgroup, value=value, **loc))
            words = list(dict.fromkeys(RISK.findall(normalized)))
            if words:
                flags.append(dict(words=words, **loc))
    return dict(tokens=tokens, scope=flags)


def compare(original, revision):
    a, b = extract(original), extract(revision)
    def counts(x):
        return Counter(t['value'] for t in x['tokens'])
    old, new = counts(a), counts(b)
    return dict(original_only=dict(old-new), revised_only=dict(new-old),
                warning='即使差集为空，也须逐句核对数字归属、分母、单位、否定、引用落点与原始证据。此表不判真伪或等义。',
                original=a, revised=b)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('draft', type=Path)
    cli.add_argument('revision', type=Path)
    cli.add_argument('output', type=Path)
    args = cli.parse_args()
    try:
        result = compare(args.draft.read_text('utf-8-sig'),args.revision.read_text('utf-8-sig'))
        with args.output.open('x',encoding='utf8') as out:
            json.dump(result,out,indent=2,ensure_ascii=False)
        print('请逐句核对。原稿独有或多出',result['original_only'],'修订稿独有或多出',result['revised_only'])
    except (OSError,ValueError) as exc:
        cli.error(str(exc))
