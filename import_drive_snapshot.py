"""Prepare a captured Drive inventory for the existing KB pipeline, without overwrites.

Drive downloads remain under drive_imports; only cleaned, relevant evidence is
published beneath the configured KB root. Run --sync to index the prepared files.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import sqlite3
import unicodedata
import zipfile
from pathlib import Path

from app.core.config import get_settings
from app.services import knowledge_base as kb
from app.services.ingestion import Part, _cell, extract, extractor_version

PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
LOAN = re.compile(r"loan|payout|policy|bank|nbfc|cibil|foir|ltv|DSA|pin.?code|serviceab|working capital|\bRM\b|lender|finance|financ|credit", re.I)
CASE = re.compile(r"(?:my|our|this|one)\s+(?:customer|client|case)\b|(?:customer|applicant|borrower)\s+(?:name|details)|date of birth|\bDOB\b|aadha+r\s*(?:no|number)", re.I)


def clean(text):
    text = unicodedata.normalize('NFKC', text)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = PAN.sub('[REDACTED_PAN]', text)
    text = re.sub(r"(?i)\b(password|pwd|api[_ -]?key|access[_ -]?token|secret)\s*[:=]\s*\S+",
                  r"\1: [REDACTED_CREDENTIAL]", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def stable_id(values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def join_phone(first, last):
    """Join only explicitly labelled First 5 / Last 5 fields, retaining leading zeros."""
    first, last = _cell(first).replace(' ', ''), _cell(last).replace(' ', '')
    if first.isdigit() and last.isdigit() and len(first) <= 5 and len(last) <= 5:
        return first.zfill(5) + last.zfill(5)
    return ''


def write_once(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError('Existing import differs: ' + str(path))
        return False
    with path.open('xb') as output:
        output.write(data)
    return True


def messages(text):
    pattern = re.compile(r"(?m)^\[?(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}[, ]+\d{1,2}:\d{2}[^\n]*?)(?: - |\] )")
    markers = list(pattern.finditer(text))
    parts = [(m.group(1), text[m.end():markers[i+1].start() if i+1<len(markers) else len(text)]) for i,m in enumerate(markers)]
    if not parts:
        parts = [('unknown', p) for p in text.split('\n\n')]
    seen = set()
    for timestamp, body in parts:
        # Sender is provenance, not part of the business statement or its identity.
        body = body.split(': ', 1)[1] if ': ' in body[:90] else body
        if len(body) < 40 or not LOAN.search(body) or CASE.search(body) or PAN.search(body):
            continue
        if re.search(r'(?i)<media omitted>|file attached|messages.*end.to.end encrypted', body):
            continue
        body = clean(body)
        key = stable_id(body)
        if key not in seen:
            seen.add(key)
            yield 'Message time (source chat, not effective date): ' + timestamp + ' | Message: ' + body


def prepare(refresh_message_metadata=False):
    from app.services.structured_package import package_dir
    package = package_dir()
    work = package / 'drive_imports/2026-10-17'
    originals = work / 'originals'
    root = kb.kb_root()
    if root is None:
        raise ValueError('Configure the existing knowledge-base directory')
    inventory_path = work / 'inventory.json'
    if not inventory_path.is_file():
        inventory_path = Path('var/drive_inventory_recursive.json')
    inventory = json.loads(inventory_path.read_text())
    drive_files = {r['id']: r for r in inventory['entries'] if r['file_or_folder'] == 'file'}
    report = {'drive_files': len(drive_files), 'published': [], 'skipped': [], 'failures': [],
              'unsupported': [], 'excluded': [], 'records_prepared': 0}
    existing = {hashlib.sha256(p.read_bytes()).hexdigest(): p for p in root.rglob('*') if p.is_file()}
    sources = []
    for data in [package / 'data', *package.glob('batches/*/data')]:
        src = data / 'sources.jsonl'
        if src.is_file():
            sources.extend(json.loads(line) for line in src.open(encoding='utf-8-sig') if line.strip())
    source_hashes = {r['sha256']: r for r in sources if r.get('sha256')}

    def publish(title, source_id, source_url, parts, relative_folder='', source_sha='', repaired=False):
        # Keep table parts as tables so exact lookup and the banker directory can use them.
        entries = []
        for number, part in enumerate(parts):
            name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', title)
            if len(parts) > 1:
                name += '__' + re.sub(r'[^\w .-]', '_', part.label or str(number))
            file_id = source_id if len(source_id) <= 40 else source_id[:10] + '_' + source_id[-12:]
            base = root / 'Drive Imports' / relative_folder / (file_id + '__' + name)
            extension = '.csv' if part.rows else '.md'
            if len(str(base)) + len(extension) >= 260 and not Path(str(base) + extension).exists():
                limit = 245 - len(str(base.parent)) - len(extension) - 1
                prefix = source_id[:10] + '_' + stable_id([source_id, part.label])[:12] + '__'
                base = base.parent / (prefix + name[:max(1, limit-len(prefix))])
            context = {'source_id': source_id, 'source_url': source_url, 'source_sha256': source_sha,
                       'source_sheet': part.label, 'approval_status': 'pending', 'verification': 'Imported reference; not approved lending rules'}
            if part.rows:
                stream = io.StringIO(newline='')
                # A single business-text field preserves the extractor's labels and source row scope.
                writer = csv.DictWriter(stream, fieldnames=['Business record', *context])
                writer.writeheader()
                seen = set()
                for row in part.rows:
                    if PAN.search(row) or CASE.search(row):
                        continue
                    row = clean(row)
                    if not row or row in seen:
                        continue
                    seen.add(row)
                    writer.writerow({'Business record': row, **context})
                if not seen:
                    continue
                path = base.with_suffix(base.suffix + '.csv')
                content = stream.getvalue().encode('utf-8')
                count = len(seen)
            else:
                text = clean(part.text)
                if not text or PAN.search(part.text) or CASE.search(part.text):
                    report['excluded'].append({'source_id': source_id, 'title': title, 'reason': 'customer-specific or empty evidence'})
                    continue
                path = base.with_suffix(base.suffix + '.md')
                body = '\n'.join(f'{k}: {v}' for k, v in context.items()) + '\n\n' + text + '\n'
                content = body.encode('utf-8')
                count = 1
            digest = hashlib.sha256(content).hexdigest()
            if digest in existing and existing[digest] != path:
                report['skipped'].append({'title': title, 'reason': 'identical prepared content', 'existing': str(existing[digest])})
                path = existing[digest]
            if refresh_message_metadata and title.startswith('WhatsApp Chat with') and path.exists() and path.read_bytes()!=content:
                # Only our unindexed derived chat tables may be refreshed; retain their earlier bytes.
                with sqlite3.connect('file:'+get_settings().kb_index_db.as_posix()+'?mode=ro',uri=True) as db:
                    found=db.execute("SELECT 1 FROM kb_files WHERE store='local' AND lower(path)=lower(?)",
                                     (path.relative_to(root).as_posix(),)).fetchone()
                if found:
                    raise ValueError('Chat table already indexed; use a separate versioned update')
                backup=work/'revisions/before-message-dates'/path.name
                write_once(backup,path.read_bytes())
                pending=path.with_suffix(path.suffix+'.pending')
                pending.write_bytes(content)
                pending.replace(path)
            created = write_once(path, content)
            if part.ocr and not part.rows:
                # Preserve OCR provenance through the existing cached-extraction path.
                cached = get_settings().kb_cache_dir / (digest + '.json')
                if not cached.exists():
                    cached.parent.mkdir(parents=True, exist_ok=True)
                    cached.write_text(json.dumps({'v':extractor_version(path.suffix), 'file':path.name,
                        'parts':[Part(text=content.decode('utf-8'),ocr=True).to_dict()]},ensure_ascii=False),encoding='utf-8')
            existing[digest] = path
            entry = {'path': path.resolve().relative_to(root.resolve()).as_posix(), 'source_id': source_id, 'title': title,
                     'records': count, 'sha256': digest, 'new_file': created, 'repaired_coverage': repaired,
                     'original_extraction': 'ocr' if part.ocr else 'text_or_table'}
            entries.append(entry)
            report['published'].append(entry)
            report['records_prepared'] += count
        return entries

    # Direct unmatched files plus older sources whose normalized extraction was absent.
    direct_ids = ['1UrDDT0v2yPtzQtAUjkIPYPEc8eZfz0Qq', '1o3042BRKiUX7LJ8Dy-4d_XQriUIM-DTu',
                  '1eC1Kw_6hRjmM-zh2EBg9rExObvc7CPGd', '1UIDeIcDhGwXXM2bWJKwBG4_OLS9ASFM2',
                  '1rw6JE_i8LNwgAokIG5287Eb1aFo3vQ9z', '1SrBSrJP83p0zNLGVLvlkiaYtw6oGN-Dt',
                  '1AwPmevjrKSRaupTH7Yif1HRYs7mDl9mT', '1d04nEYP9LjFSXtCpg46qxeLAlAJD8XmG',
                  '1LjGZ8J1HxH1xqbBXjwDlCijNn7QmEAnC', '1VC1ms6B4-i_8RrZl67d5HIRk52N0C4Ke']
    for sid in direct_ids:
        meta = drive_files[sid]
        try:
            path = next(originals.glob(sid + '__*'))
            parts = extract(path)
            if sid in ['1AwPmevjrKSRaupTH7Yif1HRYs7mDl9mT', '1LjGZ8J1HxH1xqbBXjwDlCijNn7QmEAnC', '1VC1ms6B4-i_8RrZl67d5HIRk52N0C4Ke']:
                parts = contact_parts(path, sid)
            elif sid == '1UIDeIcDhGwXXM2bWJKwBG4_OLS9ASFM2':
                parts = bom_parts(path)
            publish(meta['title'], sid, meta['url'], parts,
                    relative_folder=('Urban Money' if meta['inventory_root'] == 'other' else 'URBAN MONEY') + '/' + str(Path(meta.get('relative_path', meta['title'])).parent).replace('\\', '/'),
                    source_sha=hashlib.sha256(path.read_bytes()).hexdigest(), repaired=sid not in direct_ids[:6])
        except Exception as exc:
            report['failures'].append({'source_id': sid, 'error': f'{type(exc).__name__}: {exc}'})
        print('prepared', sid, flush=True)

    chat = json.loads((work / 'chat_comparison.json').read_text())
    message_seen = set()
    for sha, entry in chat['files'].items():
        if sha in source_hashes:
            report['skipped'].append({'title': entry['member'], 'reason': 'identical original already represented by source ID', 'source_id': source_hashes[sha]['source_id']})
            continue
        if entry['extension'] == '.opus':
            report['unsupported'].append({'title': entry['member'], 'reason': 'audio transcription is outside existing ingestion formats'})
            continue
        archive_id = entry['archive'].split('__', 1)[0]
        try:
            cache = get_settings().kb_cache_dir / (sha + '.json')
            if cache.is_file():
                parts = [Part.from_dict(x) for x in json.loads(cache.read_text(encoding='utf-8'))['parts']]
            else:
                target = originals / 'chat_members' / (sha[:16] + '__' + Path(entry['member']).name)
                with zipfile.ZipFile(originals / entry['archive']) as z:
                    write_once(target, z.read(entry['member']))
                parts = kb.machine_extract(target, sha)
            if entry['extension'] in ['.jpg','.jpeg','.png','.webp']:
                for part in parts:
                    part.ocr = True
            if entry['extension'] == '.txt':
                bodies=[]
                for part in parts:
                    for body in messages(part.text):
                        key=stable_id(body.partition(' | Message: ')[2] or body)
                        if key not in message_seen:
                            message_seen.add(key); bodies.append(body)
                if bodies:
                    parts=[Part(label='Loan policy and business messages', rows=bodies)]
                else:
                    report['skipped'].append({'title':entry['member'], 'reason':'no additional eligible business messages'})
                    continue
            if not any(p.text.strip() or p.rows for p in parts):
                if entry['member'].startswith('STK-') and entry['extension']=='.webp':
                    report['excluded'].append({'title':entry['member'],'reason':'non-document sticker; no readable loan evidence'})
                    continue
                raise ValueError('no readable text')
            if entry['extension'] in ['.jpg','.jpeg','.png','.webp'] and not any(LOAN.search(p.text) for p in parts):
                report['excluded'].append({'title':entry['member'],'reason':'no recognizable loan-related business text'})
                continue
            publish(entry['member'], archive_id + '_' + sha[:16], drive_files[archive_id]['url'], parts,
                    'URBAN MONEY/Chat', source_sha=sha, repaired=entry['known_content'])
        except Exception as exc:
            report['failures'].append({'source_id':archive_id,'member':entry['member'],'error':f'{type(exc).__name__}: {exc}'})
        print('prepared archive member', entry['member'], flush=True)
    report['business_messages']=len(message_seen)
    (work / 'prepared_import_report.json').write_text(json.dumps(report,indent=2), encoding='utf-8')
    return report


def bom_parts(path):
    rows=[]
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        cells=[c.strip() for c in line.split('|')]
        if len(cells)!=6 or not cells[0].isdigit():
            continue
        _, city, name, phone, email, officer=cells
        rows.append(f'Lender Name: Bank of Maharashtra | City: {city} | Bank/ NBFC RM Name: {name} | Bank/ NBFC RM Contact No: {phone} | Email: {email} | Officer email: {officer} | Designation: CPC-R head | Product scope: Car and home loan referral supplied by user; not separate product RM confirmation')
    # Retain the original qualifications next to the parsed rows.
    return [Part(label='Bank of Maharashtra Contacts', rows=rows), Part(text=path.read_text(encoding='utf-8-sig'))]


def contact_parts(path, source_id):
    import openpyxl
    book=openpyxl.load_workbook(path,read_only=True,data_only=True)
    parts=[]
    try:
        for ws in book:
            data=list(ws.iter_rows(values_only=True)); rows=[]
            if source_id.startswith('1AwPme'):
                for row in data:
                    if len(row)>2 and row[1] and row[2]:
                        rows.append(f'Name: {_cell(row[1])} | Phone: {_cell(row[2])} | Designation: DSA connector | Lender: Unknown; not specified in source')
            elif source_id.startswith('1LjGZ'):
                product={'Salaried Loan':'Personal Loan','Professional Loan':'Professional Loan','Business Loan':'Business Loan'}.get(ws.title,ws.title)
                for row in data[2:]:
                    if not row or not row[0]:continue
                    for start,role in [(1,'SM'),(4,'ASM'),(7,'RSM'),(10,'ZSM'),(13,'NM')]:
                        if len(row)<=start+2 or not row[start]:continue
                        phone=join_phone(row[start+1],row[start+2])
                        if phone:
                            rows.append(f'Lender Name: Bajaj Finance | City: {_cell(row[0])} | Type of Loan: {product} | Bank/ NBFC RM Name: {_cell(row[start])} | Bank/ NBFC RM Contact No: {phone} | Designation: {role}')
            else:
                for row in data[2:]:
                    if len(row)<8 or not row[5] or not row[6]:continue
                    rows.append(f'Lender Name: Canara Bank | City: {_cell(row[2])} | Branch: {_cell(row[3])} | Bank/ NBFC RM Name: {_cell(row[5])} | Bank/ NBFC RM Contact No: {_cell(row[6])} | Email: {_cell(row[7])} | Designation: RAH head | Product scope: CDSA sourcing; source names no specific loan product')
            if rows:parts.append(Part(label='Sheet: '+ws.title,rows=rows))
    finally:
        book.close()
    return parts


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sync',action='store_true')
    parser.add_argument('--refresh-message-metadata',action='store_true',help='preserve dates on still-unindexed derived chat rows; archives prior derived bytes')
    args=parser.parse_args()
    result=prepare(args.refresh_message_metadata)
    print(json.dumps({k:(len(v) if isinstance(v,list) else v) for k,v in result.items()},default=str),flush=True)
    if args.sync:
        sync=kb.sync(by='Drive inventory import')
        Path('var/drive_kb_sync_report.json').write_text(json.dumps(sync,indent=2,default=str),encoding='utf-8')
        print('indexing',len(sync['indexed']),'keyword',len(sync['keyword_only']),'failures',sync['failed'],flush=True)
