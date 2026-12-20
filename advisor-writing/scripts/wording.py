"""Find Chinese sentence candidates in one prepared group. Local use only."""
import argparse
import json
import re
from pathlib import Path

CUES = {
    '合说与分说':r'(?<!平)均(?!匀|值|方|衡|数|价|线|等)|皆|两者|二者|各自|分别|其中|其[他余]|仅|而|则',
    '观察和判断':r'观察到|可见|未见|发现|表明|提示|可能|尚难|有待|推测|证实|支持|认为',
    '范围和否定':r'仅|只在|未|不宜|不能|并非|不一定|约|偶见|多为|常见|通常|往往|尚无',
    '谓语与修饰':r'开展|测得|低于|高于|估算|记录|调查|分布|占|检出|得到|进行|实现|提供|给予|呈现?|具有?|可(?!能)|允许|接受|存在|[一-龥]{2,}的[^，。；]{1,15}的',
    '承接与转折':r'由于|因此|因而|鉴于|与.{1,24}?相比|相反|然而|但|尽管|此外|可见|仍需|同时|为此|相比之下|故',
}

def sentences(parts):
    """Block locations are read from JSON so text cannot inject a page number."""
    for loc, raw in parts:
        block = re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])','',raw)
        for i, segment in enumerate(re.findall(r'[^。！？]+[。！？]?[”’」』]*',block),1):
            s = re.sub(r'\s+', ' ', segment).strip()
            if re.search(r'[\u3400-\u9fff]', s):
                yield dict(location=loc, sentence=i, text=s)


def find(root, group, words, focus=None):
    directory = root/group
    index = root/'index.json'
    if not index.is_file() or index.is_symlink() or not directory.is_dir() or directory.is_symlink():
        raise ValueError('请指定本版 prepare.py 整理的目录')
    keys = {r['id'] for r in json.loads(index.read_text('utf8')) if r['group']==group}
    pats = {name:re.compile(regex) for name,regex in CUES.items()}
    if words:
        pats['指定词'] = re.compile('|'.join(map(re.escape, sorted(set(words), key=lambda w:(-len(w),w)))))
    scanned, hits, counts, others = {}, [], {k:set() for k in pats}, {}
    for key in sorted(keys):
        if not re.fullmatch('S[0-9]{3,}',key):
            raise ValueError('编号有误')
        p = directory/(key+'.json')
        if p.is_symlink() or not p.is_file():
            raise ValueError('缺少本版结构化分组文件 '+key)
        parts = json.loads(p.read_text('utf8'))
        lines = list(sentences(parts))
        preferred = {tag for tag, t in parts if focus and focus in t}
        pool = []
        scanned[key] = len(lines)
        for i, line in enumerate(lines):
            found = {k:list(dict.fromkeys(pat.findall(line['text']))) for k,pat in pats.items()
                     if pat.search(line['text'])}
            for name in found:
                counts[name].add(key)
            if (words and '指定词' not in found) or not found:
                score = (line['location'] in preferred, line['text'].endswith(('。','！','？')),
                         bool(found), min(100,len(line['text'])))
                pool.append((score,line))
            if found:
                hits.append(dict(id=key, **line, cues=found,
                                 before=lines[i-1] if i else None,
                                 after=lines[i+1] if i+1<len(lines) else None))
        if pool:
            others[key] = max(pool,key=lambda pair: pair[0])[1]
    return dict(focus=focus, group=group, files=len(keys), scanned_sentences=scanned,
                no_chinese=[k for k in keys if not scanned[k]],
                warning='相邻指抽取顺序相邻的中文句段。命中和未命中只供定位，需核原页、同源、可比机会及上下文。',
                document_hits={k:sorted(v) for k,v in counts.items()},
                unmatched_examples=others, matches=hits)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('root',type=Path)
    cli.add_argument('--group',choices=['learn','holdout'],default='learn')
    cli.add_argument('--word',action='append',default=[])
    cli.add_argument('--focus',help='优先从含指定字样的文本块中选取未命中句')
    args=cli.parse_args()
    try:
        result=find(args.root,args.group,[s for s in args.word if s.strip()],args.focus)
        out=args.root/('wording-'+args.group+'.json')
        with out.open('x',encoding='utf8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
        print('files:',result['files'],'matched segments:',len(result['matches']),'->',out.name)
    except (OSError,ValueError,KeyError,TypeError) as e:cli.error(str(e))
