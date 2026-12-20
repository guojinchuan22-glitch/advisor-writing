"""Prepare a local paper collection. Nothing is sent to a model."""
import argparse
import hashlib
import json
import stat
from pathlib import Path
from itertools import combinations
import re
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

EXT = {'.txt', '.md', '.docx', '.pdf'}

def suspect(text):
    s=re.sub(r'\s+', '', text)
    if re.search(r'(?:/G[0-9A-Fa-f]{2,}){3,}|(?:\(cid:\d+\)){3,}|!"#\x24%',s):
        return True
    bad=len(re.findall(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd]',s))
    private=len(re.findall(r'[\ue000-\uf8ff]',s))
    cjk=len(re.findall(r'[\u3400-\u9fff]',s))
    return bool(re.search(r'(?:锟斤拷|烫烫烫|屯屯屯|Ã.|â€|æ[\x80-\xbf]){2,}',s)) or (bad>=2 and bad*100>len(s)) or (private>8 and private*5>len(s)) or (
        cjk<3 and len(s)>24 and len(re.findall(r'[\u00a0-\u00ff]',s))*5>len(s))

def read_pdf(path):
    pages=None
    try:
        from pypdf import PdfReader
        doc=PdfReader(path)
        if doc.is_encrypted:
            raise PermissionError('protected')
        pages=[p.extract_text() or '' for p in doc.pages]
    except PermissionError:
        raise ValueError('文件加密或不可读，请核对原件')
    except Exception:
        pages=None
    repair=[] if not pages else [i for i,t in enumerate(pages) if suspect(t) or len(t.strip())<20]
    if not pages or repair:
        try:
            import pymupdf
            with pymupdf.open(path) as other:
                if other.needs_pass:
                    raise PermissionError('protected')
                if not pages:
                    pages=[p.get_text('text') for p in other]
                elif len(pages)==len(other):
                    for i in repair:
                        alt=other[i].get_text('text')
                        if (not suspect(alt) and len(alt.strip())>=20
                            and (pages[i].count('/G')<15 or len(re.findall(r'[一-龥]',alt))*4>len(alt))):
                            pages[i]=alt
        except PermissionError:
            raise ValueError('文件加密或不可读，请核对原件')
        except Exception:
            if not pages:
                raise ValueError('PDF读取失败，请确认已安装 pypdf 或 PyMuPDF，或提供可读文字')
    broken=[str(i) for i,t in enumerate(pages,1) if suspect(t)]
    if broken:
        raise ValueError('疑似乱码，请回看PDF物理页 '+','.join(broken))
    return [(f'p{i}',text) for i,text in enumerate(pages,1)]

def read(path):
    ext = path.suffix.lower()
    if ext == '.pdf':
        return read_pdf(path)
    if ext == '.docx':
        with zipfile.ZipFile(path) as doc:
            part = doc.getinfo('word/document.xml')
            if part.file_size > 32000000:
                raise ValueError('文档过大，改用分章文字')
            root = ET.fromstring(doc.read(part))
        if any(root.findall('.//{*}'+tag) for tag in ('ins','del','moveTo','moveFrom')):
            raise ValueError('含未决修订，请核准阅读版本后再整理')
        return [(f'para{i}', ''.join(t.text or '' for t in p.findall('.//{*}t')))
                for i,p in enumerate(root.findall('.//{*}p'),1)]
    return [(f'L{i}', t) for i,t in enumerate(path.read_text(encoding='utf-8-sig').splitlines(),1)]

def quality(fragments, is_pdf):
    s = ''.join(t for _, t in fragments)
    if not s.strip():
        return '无文字层或空文件，可能为扫描件'
    bad = [loc for loc, t in fragments if suspect(t)]
    if suspect(s) or bad:
        return '疑似乱码，回看原件 ' + ','.join(bad[:12])
    if is_pdf:
        short = [loc for loc, t in fragments if len(re.sub(r'\s+', '', t)) < 20]
        if short:
            return '页面文字不足，检查扫描页或漏页 ' + ','.join(short)
    if len(re.findall(r'\w', s)) < 24:
        return '正文过短，检查空页、扫描或节选范围'
    if len(re.findall(r'[\u3400-\u9fff]', s)) < 12:
        return '可辨认中文过少，检查语言或文字层'
    return ''


def shingles(norm):
    s = re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', norm)).casefold()
    return {s[i:i+5] for i in range(len(s)-4)}


def linked(path):
    attrs = getattr(path.lstat(), 'st_file_attributes', 0)
    return path.is_symlink() or bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def collect(src, zotero):
    """Scope nested discovery to an exported files tree. Never follow a metadata URI."""
    if linked(src):
        raise ValueError('请选择本次导出的真实文件夹，不使用链接或联接目录')
    if (src/'zotero.sqlite').exists() or src.name.casefold() == 'storage' and (src.parent/'zotero.sqlite').exists():
        raise ValueError('请勿指定 Zotero 整库或 storage。请选择本次导出的文件夹')
    items = sorted(src.iterdir(), key=lambda f:f.name.casefold())
    catalog = [f.name for f in items if f.suffix.lower() in {'.rdf','.ris','.bib','.bibtex','.nbib','.enw'}
               and not linked(f) and f.is_file()]
    ignored, files = [], []
    def scan(folder, nested):
        for f in sorted(folder.iterdir(), key=lambda x:x.name.casefold()):
            if f.name.startswith(('~$', '.')):
                continue
            if linked(f):
                ignored.append(f.relative_to(src).as_posix())
            elif nested and f.is_dir():
                scan(f, True)
            elif f.is_file() and f.suffix.lower() in ({'.pdf'} if nested else EXT):
                files.append(f)
    if zotero:
        # Accept both the export root and an explicitly selected files directory.
        folder = src if src.name.casefold()=='files' else src/'files'
        if linked_if_present(folder):
            raise ValueError('导出附件目录不可为链接或联接目录')
        if folder.is_dir():
            scan(folder, True)
        elif not catalog:
            raise ValueError('未找到导出的 files 目录。仅有单独 PDF 时请指定 PDF 文件夹并去掉 --zotero')
    else:
        scan(src, False)
    return files, catalog, ignored


def linked_if_present(path):
    try:
        return linked(path)
    except FileNotFoundError:
        return False


def prepare(src, dest, test_count=None, studies=None, zotero=False, draft=None):
    if linked_if_present(src) or linked_if_present(dest):
        raise ValueError('请使用真实目录，跳过链接及联接目录')
    src, dest = src.resolve(), dest.resolve()
    if not src.is_dir() or src == dest or src in dest.parents or dest in src.parents:
        raise ValueError('工作目录须位于原件目录之外，且尚不存在')
    if dest.exists() or (test_count is not None and test_count < 0):
        raise ValueError('请使用新目录和非负留出数')
    files, catalog, ignored = collect(src, zotero)
    draft_hash = None
    if draft:
        if linked(draft) or not draft.is_file() or draft.suffix.lower() not in EXT:
            raise ValueError('请指定可读的初稿文件')
        try:
            parts = read(draft)
        except Exception as exc:
            raise ValueError('无法核对初稿。请将初稿及副本分开放置，另行核读') from exc
        if quality(parts, draft.suffix.lower()=='.pdf'):
            raise ValueError('无法可靠比对初稿，请将初稿及副本分开放置，另行核读')
        draft_hash = hashlib.sha256(re.sub(r'\s+','',unicodedata.normalize('NFC',''.join(t for _,t in parts))).encode()).hexdigest()
    names = {f.relative_to(src).as_posix() for f in files}
    if studies is None:
        studies = {}
    if (not isinstance(studies, dict) or set(studies) - names
            or not all(isinstance(v, str) and v.strip() for v in studies.values())):
        raise ValueError('同源表须为文件名到非空研究编号的对象，请检查文件名')
    rows, blocks, signatures = [], {}, {}
    exact, reps = {}, {}
    for i, f in enumerate(files, 1):
        key = f'S{i:03}'
        name = f.relative_to(src).as_posix()
        study = studies.get(name)
        row = dict(id=key, file=name, group='check', note='', study=study)
        rows.append(row)
        try:
            parts = read(f)
        except Exception as exc:
            row['note'] = str(exc) if type(exc) is ValueError else '需人工读取 '+type(exc).__name__
            continue
        row['note'] = quality(parts, f.suffix.lower() == '.pdf')
        if row['note']:
            continue
        norm = re.sub(r'\s+', '', unicodedata.normalize('NFC', ''.join(t for _, t in parts)))
        digest = hashlib.sha256(norm.encode('utf8')).hexdigest()
        row['text_sha256'] = digest
        if digest == draft_hash:
            row.update(group='draft',note='与所给初稿正文一致，已排除')
            continue
        if digest in exact:
            row.update(group='duplicate', note=exact[digest], reason='去空白文本相同')
            continue
        if study and study in reps:
            row.update(group='version', note=reps[study], reason='已标记同一研究')
            exact[digest] = reps[study]
            continue
        exact[digest] = key
        if study:
            reps[study] = key
        row['group'] = 'learn'
        signatures[key] = shingles(norm)
        blocks[key] = [(loc, t.strip()) for loc, t in parts if t.strip()]

    # Screen before splitting. Unknown relationships are never resolved by score alone.
    for x, y in combinations([r for r in rows if r['group'] == 'learn'], 2):
        if x['study'] and y['study']:
            continue
        a, b = signatures[x['id']], signatures[y['id']]
        shared = len(a & b)
        similarity = 2*shared / max(1, len(a)+len(b))
        containment = shared / max(1, min(len(a), len(b)))
        if similarity >= .78 or (shared >= 65 and containment >= .89):
            for r, other in ((x,y), (y,x)):
                r.update(group='check', note='疑似近稿，核对题录及研究后填同源表')
                r.setdefault('similar', []).append(dict(id=other['id'], dice=round(similarity,3),
                                                        containment=round(containment,3)))
    ready = [r for r in rows if r['group'] == 'learn']
    if test_count is None:
        test_count = (min(3, max(2, len(ready)//5)) if len(ready)>=8 else len(ready)//5)
    if test_count and test_count >= len(ready):
        raise ValueError('留出后没有发现样本，请减小 --holdout')
    for r in sorted(ready, key=lambda x: x['text_sha256'])[:test_count]:
        r['group'] = 'holdout'
    dest.mkdir(parents=True, exist_ok=False)
    for group in ('learn', 'holdout'):
        (dest/group).mkdir()
    for r in ready:
        path = dest/r['group']/r['id']
        parts = blocks[r['id']]
        path.with_suffix('.txt').write_text('\n'.join(f'[{loc}] {t}' for loc,t in parts), 'utf8')
        path.with_suffix('.json').write_text(json.dumps(parts,ensure_ascii=False), 'utf8')
    (dest/'index.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),'utf8')
    counts = {g:sum(r['group']==g for r in rows) for g in ('learn','holdout','duplicate','version','check','draft')}
    if ready:
        status = '候选可读，仍须核正文范围、研究归属和初稿其他版本。少于8篇也可继续。'
    elif not zotero and not files and not linked_if_present(src/'files') and (src/'files').is_dir():
        status = '检测到 files 目录。请确认是所选条目的导出目录后使用 --zotero。'
    elif catalog and not files:
        status = '只发现题录，未找到可读附件。请导出所选 PDF，或使用 Zotero RDF 勾选导出文件。'
    else:
        status = '没有可纳入的中文候选。请查看 index.json，核对扫描页、乱码、初稿或重复版本。'
    summary = dict(mode='zotero' if zotero else 'folder', candidates=len(ready),
                   files=len(files), metadata_files=catalog, skipped_links=ignored,
                   counts=counts, note=status)
    (dest/'intake.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),'utf8')
    print(json.dumps(counts))
    return 0 if ready else 2


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('input_dir', type=Path)
    cli.add_argument('new_work_dir', type=Path)
    cli.add_argument('--holdout', type=int)
    cli.add_argument('--studies', type=Path)
    cli.add_argument('--zotero', action='store_true', help='只递归读取指定导出目录中 files 下的 PDF')
    cli.add_argument('--draft', type=Path, help='排除与此初稿正文相同的文件')
    args = cli.parse_args()
    try:
        mapping = json.loads(args.studies.read_text('utf-8-sig')) if args.studies else None
        raise SystemExit(prepare(args.input_dir, args.new_work_dir, args.holdout, mapping, args.zotero, args.draft))
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
