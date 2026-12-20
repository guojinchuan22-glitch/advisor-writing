"""Run from the extracted practice bundle. No network or model is needed."""
from pathlib import Path
from statistics import median
import json
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
scripts = root/'advisor-writing'/'scripts'
sample = root/'examples'


def run(name, *args, expected=0):
    result = subprocess.run([sys.executable, '-X','utf8', scripts/(name+'.py'), *args],
                            capture_output=True, encoding='utf8')
    if result.returncode != expected:
        raise RuntimeError(result.stderr or result.stdout)
    return result.stdout


def read(p):
    return json.loads(p.read_text('utf8'))


def check(value, msg):
    if not value:
        raise AssertionError(msg)
    print('OK', msg)


with tempfile.TemporaryDirectory() as folder:
    tmp = Path(folder)
    source, out = sample/'输入', tmp/'review'
    run('prepare',source/'论文',out)
    items = read(out/'index.json')
    held = {r['id'] for r in items if r['group']=='holdout'}
    check(len(items)==12 and held=={'S001','S008'} and sum(r['group']=='learn' for r in items)==10,
          '12篇范文与固定分组')
    run('prepare',source/'论文',out,expected=2)
    check(items == read(out/'index.json'),'拒绝覆盖已有目录')
    backup = tmp/'reserved'
    (out/'holdout').rename(backup)
    run('wording',out,'--word','分别','--focus','结果')
    w = read(out/'wording-learn.json')
    check(set(w['scanned_sentences']).isdisjoint(held) and w['files']==10,
          '发现组索引独立于留出正文')
    check(w['unmatched_examples']['S004']['location']=='L3' and
          any(m['id']=='S005' and '指定词' in m['cues'] and m['location']=='L3' and
              m['before']['location']=='L2' and m['after']['location']=='L3' for m in w['matches']),
          '定位、相邻句与未命中例')
    run('wording',out,expected=2)
    backup.rename(out/'holdout')
    run('wording',out,'--group','holdout','--word','中位数')
    check(set(read(out/'wording-holdout.json')['document_hits']['指定词'])==held,'留出组回读')
    bad = tmp/'mixed'
    bad.mkdir()
    t = (source/'论文'/'04.txt').read_text('utf8')
    for name, content in [('a',t),('b',t.replace('。','。  ')),('c',t.replace('石板和','石板以及')),
                          ('d','锟斤拷'*30),('e',''),('f','This is an unrelated article with no Chinese content.')]:
        (bad/(name+'.txt')).write_text(content,'utf8')
    run('prepare',bad,tmp/'first',expected=2)
    first = read(tmp/'first'/'index.json')
    check([r['group'] for r in first]==['check','duplicate','check','check','check','check'] and
          first[0]['similar'][0]['id']=='S003' and '乱码' in first[3]['note'] and '无文字' in first[4]['note'],
          '重复、疑似近稿、乱码、空文件与中文不足分开')
    mapping = tmp/'studies.json'
    mapping.write_text('{"a.txt":"A","c.txt":"A"}','utf8')
    run('prepare',bad,tmp/'second','--studies',mapping)
    check([r['group'] for r in read(tmp/'second'/'index.json')][:3]==['learn','duplicate','version'],
          '同研究不同版本只保留一份')
    meta=tmp/'导出的题录'
    meta.mkdir()
    (meta/'示例.rdf').write_text('<rdf/>','utf8')
    run('prepare',meta,tmp/'metadata','--zotero',expected=2)
    summary=read(tmp/'metadata'/'intake.json')
    check(summary['candidates']==0 and '题录' in summary['note'] and summary['metadata_files']==['示例.rdf'],
          '只有题录时明确提示补正文')
    attachments=meta/'files'
    for number in ('101','102'):
        folder=attachments/number
        folder.mkdir(parents=True)
        (folder/'paper.pdf').write_bytes(b'invalid pdf')
        (folder/'note.txt').write_text(t,'utf8')
    (meta/'初稿.md').write_text(t,'utf8')
    run('prepare',meta,tmp/'nested','--zotero',expected=2)
    check([v['file'] for v in read(tmp/'nested/index.json')]==['files/101/paper.pdf','files/102/paper.pdf'],
          '只定位所选导出目录下的PDF，同名附件不冲突')
    fake=tmp/'虚构整库'
    (fake/'storage').mkdir(parents=True)
    (fake/'zotero.sqlite').touch()
    run('prepare',fake,tmp/'no1',expected=2)
    run('prepare',fake/'storage',tmp/'no2',expected=2)
    check(not (tmp/'no1').exists() and not (tmp/'no2').exists(),'拒绝数据库根目录与整库 storage')
    mixed=tmp/'范文及初稿'
    mixed.mkdir()
    for f in sorted((source/'论文').glob('*.txt'))[:8]:
        (mixed/f.name).write_bytes(f.read_bytes())
    draft=source/'初稿.md'
    (mixed/'稿件副本.md').write_bytes(draft.read_bytes())
    run('prepare',mixed,tmp/'eight','--draft',draft)
    summary=read(tmp/'eight/intake.json')
    check(summary['counts']['draft']==1 and summary['candidates']==8 and summary['counts']['holdout']==2,
          '初稿副本排除，8篇范文留2篇')
    run('prepare',mixed,tmp/'few','--draft',mixed/'01.txt')
    check(read(tmp/'few/intake.json')['counts']['draft']==1,'能排除明确指定的目录内稿件')
    small=tmp/'少量'
    small.mkdir()
    (small/'一篇.txt').write_text(t,'utf8')
    run('prepare',small,tmp/'just-one')
    check(read(tmp/'just-one/intake.json')['counts']['learn']==1,'一篇也能开始，保留可读个例')
    large=tmp/'较多'
    large.mkdir()
    for i in range(21):
        label=chr(0x4e10+i)
        (large/f'{i:02}.txt').write_text('中文观测节选'+''.join(label+c for c in '按时刻列出各样地不同条件的调查记录。'),'utf8')
    run('prepare',large,tmp/'all')
    summary=read(tmp/'all/intake.json')
    check(summary['candidates']==21 and summary['counts']['holdout']==3,'21篇不按15篇截断')
    raw = (source/'记录与引文.md').read_text('utf8')
    rows = [[float(x) for x in s.strip('|').split('|')[1:] if x!='缺']
            for s in raw.splitlines() if s.startswith(('|14时|','|16时|'))]
    check([(len(v),median(v)) for v in rows]==[(12,1.2),(10,.6)], '依据逐段记录独立复算')
    audit = tmp/'review.json'
    run('audit',source/'初稿.md',sample/'修订全文.md',audit)
    result = read(audit)
    for version in ('original','revised'):
        values = [t['value'] for t in result[version]['tokens']]
        check(all(values.count(x)==2 for x in ('[1]','[2]','1.2°C','0.6°C')) and '1.5m' in values,
              version+' 的数值、单位和引文清单')
    run('audit',source/'初稿.md',sample/'修订全文.md',audit,expected=2)
    (tmp/'units').write_text('首场−4 min，第二场−2 min，降雨量分别为8 mm和13 mm。','utf8')
    run('audit',tmp/'units',tmp/'units',tmp/'units.json')
    check([x['value'] for x in read(tmp/'units.json')['original']['tokens']]==['−4min','−2min','8mm','13mm'],
          '负号、分钟与毫米')
    for tag, value in [('draft','东区3处，西区5处[1]。未见积水。'),
                       ('error','东区5处[1]，西区3处。可见积水。'),
                       ('missing','东区3处，西区6处。未见积水。')]:
        (tmp/tag).write_text(value,'utf8')
    run('audit',tmp/'draft',tmp/'missing',tmp/'missing.json')
    changed = read(tmp/'missing.json')
    check(changed['original_only']=={'5处':1,'[1]':1} and changed['revised_only']=={'6处':1},
          '数值变化和引用丢失')
    run('audit',tmp/'draft',tmp/'error',tmp/'error.json')
    swapped = read(tmp/'error.json')
    check(not swapped['original_only'] and not swapped['revised_only'] and
          swapped['original']['scope']!=swapped['revised']['scope'] and
          swapped['original']['tokens']!=swapped['revised']['tokens'],
          '数字互换、引用漂移和否定丢失仍须回读上下文')
print('脚本验收完成。语言、来源与效果另行核对。')
