"""Verify the captured Drive import through the application's real retrieval code.

This performs local retrieval probes, not golden tests or answer-generation calls.
"""
import json
import sqlite3
import zlib
from collections import Counter
from pathlib import Path

import numpy as np

from app.core.config import get_settings
from app.services import knowledge_base as kb


def verify():
    from app.services.structured_package import package_dir
    work=package_dir()/'drive_imports/2026-10-17'
    prepared=json.loads((work/'prepared_import_report.json').read_text())
    settings=get_settings()
    db=sqlite3.connect('file:'+settings.kb_index_db.as_posix()+'?mode=ro',uri=True)
    db.row_factory=sqlite3.Row
    manifest={r['path'].casefold():dict(r) for r in db.execute("SELECT * FROM kb_files WHERE store='local'")}
    with np.load(settings.vector_index_path,allow_pickle=False) as archive:
        rows=json.loads(zlib.decompress(bytes(archive['docs'])))
        ids={row[0] for row in rows}
        model=json.loads(bytes(archive['info']))
    coverage=[]
    for entry in prepared['published']:
        stored=manifest.get(entry['path'].casefold())
        result={'path':entry['path'],'records':entry['records'],'status':stored['status'] if stored else 'missing'}
        if stored:
            result['chunks']=stored['chunks']
            result['hash_matches']=stored['sha']==entry['sha256']
            expected=set(kb.chunk_ids(stored['path'],stored['sha'],stored['chunks'])) if stored['status']=='indexed' else set()
            result['missing_vectors']=len(expected-ids)
        coverage.append(result)
    problems=[x for x in coverage if x['status'] not in ['indexed','keyword'] or not x.get('hash_matches') or x.get('missing_vectors')]
    result={'coverage':coverage,'model':model,'counts':dict(Counter(x['status'] for x in coverage)),
            'problems':problems,'queries':[]}
    (work/'index_verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    if problems:
        raise RuntimeError(f'{len(problems)} prepared files are not completely indexed')
    print('COVERAGE',result['counts'],'all hashes/vectors match',flush=True)
    from app.rag.retrieval import retrieve
    questions=[
        'Jio Credit home loan banking program 7.5 crore ABB multiplier',
        'Tata Capital PL payout PA on the Fly below 25 lakh',
        'Fibe pincode 400001 serviceability list',
        'Indusind pincode 110001 location Delhi',
        'HL gross payout code CON2296PUN Axis Bank',
        'Bank of Maharashtra CPC-R Pune home loan contacts',
        'Bajaj Finance SM contact details Personal Loan Pune',
        'What is the employer ID for FINOLEX INDUSTRIES LIMITED?',
    ]
    expected_terms = ['ABB', 'on the Fly', '400001', '110001', 'CON2296PUN', 'Pune', 'Pune',
                      'FINOLEX INDUSTRIES LIMITED']
    for question, expected in zip(questions, expected_terms):
        response=retrieve(question,use_llm=False)
        hits=[{'source':doc.metadata.get('source'),'part':doc.metadata.get('part'),
               'excerpt':doc.page_content[:600]} for doc in response.docs]
        entry={'question':question,'validation':response.validation,'hits':hits,
               'expected_term': expected,
               'target_evidence_present': any(expected.casefold() in doc.page_content.casefold() for doc in response.docs),
               'imported_source_retrieved':any((h['source'] or '').casefold().startswith('drive imports/') for h in hits)}
        result['queries'].append(entry)
        print('QUERY',question,'hits',len(hits),'new evidence',entry['imported_source_retrieved'],
              'sufficient',(response.validation or {}).get('sufficient'),flush=True)
    from app.rag import lookup, bankers, entities
    exact=lookup.find('Axis Bank home loan code CON2296PUN',['Axis Bank'],['Home Loan'])
    result['exact_lookup']={'matched_rows':exact.total if exact else 0,
                            'sources':list(exact.paths) if exact else []}
    banker=bankers.find('Personal Loan','Pune',entities.find_banks('Bajaj Finance'))
    result['banker_probe']={'matched':len(banker.top),'sources':[r.path for r in banker.top]}
    imported_contacts = db.execute("SELECT COUNT(*) FROM dir_coverage WHERE source_path LIKE 'Drive Imports/%1LjGZ%'").fetchone()[0]
    result['banker_probe']['imported_bajaj_coverage'] = imported_contacts
    result['retrieval_failures'] = [
        entry['question'] for entry in result['queries']
        if not entry['imported_source_retrieved'] or not entry['target_evidence_present']
        or not (entry['validation'] or {}).get('sufficient')
    ]
    if not result['exact_lookup']['matched_rows']:
        result['retrieval_failures'].append('Exact code lookup returned no rows')
    if not result['banker_probe']['matched']:
        result['retrieval_failures'].append('Banker directory returned no contacts')
    if not imported_contacts:
        result['retrieval_failures'].append('Imported Bajaj contacts missing from banker directory')
    (work/'index_verification.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
    print('EXACT',result['exact_lookup'],'BANKERS',result['banker_probe'],flush=True)
    if result['retrieval_failures']:
        raise RuntimeError('Retrieval verification failed: ' + '; '.join(result['retrieval_failures']))
    return result


if __name__=='__main__':
    verify()
