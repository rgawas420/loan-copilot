from types import SimpleNamespace

from app.services import drive_sync as drive
from app.services.ingestion import Part


def test_recursive_inventory_pages_and_folders():
    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return pages.pop(0)
    pages = [
        {'files': [{'id': 'child', 'mimeType': drive.FOLDER}], 'nextPageToken': 'next'},
        {'files': [{'id': 'one', 'mimeType': 'text/plain'}]},
        {'files': [{'id': 'two', 'mimeType': 'text/plain'}]},
    ]
    session = SimpleNamespace(get=lambda *a, **k: Response())
    assert [v['id'] for v in drive.inventory(session, ['root'])] == ['one', 'two']
    assert not pages


def test_reference_filters_customer_data_and_preserves_pending():
    item = {'id': 'one', 'name': 'Bank policy', 'modifiedTime': 'today'}
    text = drive.reference_text(item, [Part(text='Home loan CIBIL 700'),
        Part(text='My customer needs a home loan'), Part(text='Bank PAN ABCDE1234F')])
    assert 'CIBIL 700' in text
    assert 'customer' not in text and 'ABCDE1234F' not in text
    assert 'Approval status: pending' in text
    assert 'not effective date' in text


def setup_sync(monkeypatch, tmp_path):
    from app.services import knowledge_base as kb
    from app.services import ingestion
    monkeypatch.setattr(drive, 'BASE_DIR', tmp_path)
    monkeypatch.setattr(drive, 'get_settings', lambda: SimpleNamespace(
        drive_sync_folder_ids='root', drive_sync_credentials=tmp_path / 'credentials.json',
        drive_sync_min_free_mb=0, drive_sync_max_file_mb=1))
    root = tmp_path / 'policies'
    root.mkdir()
    monkeypatch.setattr(kb, 'kb_root', lambda: root)
    item = {'id': 'file', 'name': 'Bank policy.txt', 'mimeType': 'text/plain', 'version': '1'}
    monkeypatch.setattr(drive, 'inventory', lambda *a: iter([item]))
    monkeypatch.setattr(drive, 'download', lambda s, i, p, n: p.write_text('Bank loan CIBIL 700'))
    monkeypatch.setattr(ingestion, 'extract', lambda p: [Part(text=p.read_text())])
    return kb, root, item


def test_index_failure_retried_without_redownloading(monkeypatch, tmp_path):
    kb, root, item = setup_sync(monkeypatch, tmp_path)
    calls = []
    def index(**kwargs):
        calls.append(kwargs)
        return {'failed': ['busy'] if len(calls) == 1 else []}
    monkeypatch.setattr(kb, 'sync', index)
    assert drive.sync_once(object())['status'] == 'partial'
    result = drive.sync_once(object())
    assert result['status'] == 'complete' and result['unchanged'] == 1
    assert len(calls) == 2 and not result['downloaded']
    assert calls[1]['only'] == {'Drive Imports/Automatic/file.md'}


def test_changed_reference_archived_and_remote_delete_retained(monkeypatch, tmp_path):
    kb, root, item = setup_sync(monkeypatch, tmp_path)
    monkeypatch.setattr(kb, 'sync', lambda **k: {'failed': []})
    drive.sync_once(object())
    item['version'] = '2'
    monkeypatch.setattr(drive, 'download', lambda s, i, p, n: p.write_text('Bank loan CIBIL 750'))
    drive.sync_once(object())
    target = root / 'Drive Imports/Automatic/file.md'
    assert '750' in target.read_text()
    archived = list((tmp_path / 'var/drive_sync/revisions').glob('*.md'))
    assert len(archived) == 1 and '700' in archived[0].read_text()
    monkeypatch.setattr(drive, 'inventory', lambda *a: iter([]))
    drive.sync_once(object())
    assert target.exists()


def test_low_disk_blocks_before_network(monkeypatch, tmp_path):
    kb, root, item = setup_sync(monkeypatch, tmp_path)
    settings = drive.get_settings()
    settings.drive_sync_min_free_mb = 1
    monkeypatch.setattr(drive, 'get_settings', lambda: settings)
    monkeypatch.setattr(drive.shutil, 'disk_usage', lambda p: SimpleNamespace(free=0))
    monkeypatch.setattr(drive, 'inventory', lambda *a: (_ for _ in ()).throw(AssertionError('network')))
    result = drive.sync_once(object())
    assert result['status'] == 'blocked' and 'disk' in result['error']


def test_download_size_limit_removes_partial_file(tmp_path):
    import pytest
    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def raise_for_status(self):
            pass
        def iter_content(self, size):
            yield b'123456'
    session = SimpleNamespace(get=lambda *a, **k: Response())
    destination = tmp_path / 'file.txt'
    with pytest.raises(ValueError, match='limit'):
        drive.download(session, {'id': 'file', 'mimeType': 'text/plain'}, destination, 5)
    assert not destination.exists()
    assert not destination.with_suffix('.txt.pending').exists()


def test_extensionless_mime_and_temporary_files(monkeypatch, tmp_path):
    kb, root, item = setup_sync(monkeypatch, tmp_path)
    monkeypatch.setattr(kb, 'sync', lambda **k: {'failed': []})
    item['name'] = 'Bank home loan policy'
    assert drive.sync_once(object())['downloaded'] == ['file']
    item.update(id='lock', name='~$Bank.docx')
    result = drive.sync_once(object())
    assert not result['failed']
    assert result['skipped'][0]['reason'] == 'temporary or system file'


def test_sheets_batches_keep_headers_formatted_values_and_escaped_titles():
    from urllib.parse import unquote
    calls = []
    pages = [{'sheets': [{'properties': {'title': "Bank's policy", 'gridProperties':
             {'rowCount': 502, 'columnCount': 2}}}]},
             {'values': [['Lender', 'ROI'], ['Kotak', '8.5%']]},
             {'values': [['Sammaan', '9.25%']]}]
    def get(url, **kwargs):
        calls.append((unquote(url), kwargs))
        page = pages.pop(0)
        return SimpleNamespace(status_code=200, ok=True, json=lambda: page)
    parts = list(drive.sheets_parts(SimpleNamespace(get=get), {'id': 'sheet'}, 10000))
    assert 'ROI: 9.25%' in parts[1].rows[-1]
    assert "'Bank''s policy'!501:502" in calls[-1][0]
    assert calls[-1][1]['params']['valueRenderOption'] == 'FORMATTED_VALUE'


def test_export_size_fallback_only(monkeypatch, tmp_path):
    from requests import HTTPError, Response
    response = Response()
    response.status_code = 403
    response._content = b'{"error":{"errors":[{"reason":"exportSizeLimitExceeded"}]}}'
    monkeypatch.setattr(drive, 'download', lambda *a: (_ for _ in ()).throw(HTTPError(response=response)))
    monkeypatch.setattr(drive, 'sheets_parts', lambda *a: [Part(text='Home loan ROI 8.5%')])
    item = {'id': 'sheet', 'name': 'Loan policy', 'mimeType': 'application/vnd.google-apps.spreadsheet'}
    assert 'ROI 8.5%' in drive.extract_reference(object(), item, tmp_path/'sheet.xlsx', 10000)
    response._content = b'{"error":{"errors":[{"reason":"forbidden"}]}}'
    import pytest
    with pytest.raises(HTTPError):
        drive.extract_reference(object(), item, tmp_path/'sheet.xlsx', 10000)


def test_archive_bounds_paths_and_nested_skips(tmp_path):
    import zipfile
    import pytest
    path = tmp_path/'data.zip'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('../../policy.txt', 'Home loan CIBIL 750')
        z.writestr('~$policy.docx', b'lock')
        z.writestr('nested.zip', b'unsupported')
    item = {}
    parts = list(drive.local_parts(path, 10000, item))
    assert len(parts) == 1 and 'CIBIL 750' in parts[0].text
    assert not (tmp_path.parent/'policy.txt').exists()
    assert len(item['_skipped_members']) == 2
    with pytest.raises(ValueError, match='expanded-size'):
        list(drive.local_parts(path, 2, {}))


def test_pptx_slide_order_and_text(tmp_path):
    import zipfile
    path = tmp_path/'slides.pptx'
    with zipfile.ZipFile(path, 'w') as z:
        for n in [10, 2]:
            z.writestr(f'ppt/slides/slide{n}.xml', f'<r xmlns:a="urn:a"><a:t>Home loan {n}</a:t></r>')
    parts = list(drive.local_parts(path, 10000, {}))
    assert [p.text for p in parts] == ['Home loan 2', 'Home loan 10']


def test_failed_sheet_batch_keeps_previous_reference_and_version(monkeypatch, tmp_path):
    import json
    kb, root, item = setup_sync(monkeypatch, tmp_path)
    monkeypatch.setattr(kb, 'sync', lambda **k: {'failed': []})
    assert drive.sync_once(object())['status'] == 'complete'
    target = root/'Drive Imports/Automatic/file.md'
    previous = target.read_bytes()
    item.update(version='2', size=str(20*1024**2), mimeType='application/vnd.google-apps.spreadsheet')
    settings = drive.get_settings()
    settings.drive_sync_max_file_mb = 50
    monkeypatch.setattr(drive, 'get_settings', lambda: settings)
    def failure(*args):
        raise RuntimeError('Enable Google Sheets API in the credential Cloud project')
    monkeypatch.setattr(drive, 'sheets_parts', failure)
    result = drive.sync_once(object())
    assert result['status'] == 'partial'
    assert 'Enable Google Sheets API' in result['failed'][0]['reason']
    assert target.read_bytes() == previous
    assert json.loads((tmp_path/'var/drive_sync/state.json').read_text())['file']['version'] == '1'


def test_archive_reuses_content_cache_without_mixing_member_labels(monkeypatch, tmp_path):
    import zipfile
    from app.services import knowledge_base as kb
    monkeypatch.setattr(kb, 'get_settings', lambda: SimpleNamespace(kb_cache_dir=tmp_path/'cache'))
    calls = []
    def extract(path):
        calls.append(path)
        return [Part(text='Home loan CIBIL 750')]
    monkeypatch.setattr(kb, 'extract', extract)
    path = tmp_path/'data.zip'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('first.txt', 'identical bytes')
        z.writestr('second.txt', 'identical bytes')
    parts = list(drive.local_parts(path, 10000, {}))
    assert len(calls) == 1
    assert parts[0].label.startswith('first.txt / ')
    assert parts[1].label.startswith('second.txt / ')
