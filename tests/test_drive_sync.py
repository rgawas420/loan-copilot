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
