from import_drive_snapshot import clean, join_phone, messages, stable_id, write_once


def test_explicit_phone_halves_preserve_zeros():
    assert join_phone(98765, 1234) == '9876501234'
    assert join_phone('98765', '00001') == '9876500001'
    assert join_phone('missing', '12345') == ''


def test_sensitive_fields_are_not_published():
    assert 'ABCDE1234F' not in clean('PAN ABCDE1234F; password: do-not-share')
    assert 'do-not-share' not in clean('password: do-not-share')
    assert '700' in clean('CIBIL minimum 700; LTV 75%')


def test_customer_cases_and_duplicate_messages_are_excluded():
    text = ('25/02/2026, 10:30 - Partner: Bajaj business loan minimum CIBIL 700; check current lender policy.\n'
            '25/02/2026, 10:31 - Partner: My customer has salary 50000 and needs a personal loan.\n'
            '25/02/2026, 10:32 - Partner: Bajaj business loan minimum CIBIL 700; check current lender policy.\n')
    result = list(messages(text))
    assert len(result) == 1
    assert 'CIBIL 700' in result[0]
    assert '25/02/2026, 10:30' in result[0]
    assert 'not effective date' in result[0]


def test_idempotent_publish_does_not_replace_existing_data(tmp_path):
    path=tmp_path/'source.md'
    assert write_once(path,b'first')
    assert not write_once(path,b'first')
    try:
        write_once(path,b'changed')
    except ValueError:
        pass
    else:
        raise AssertionError('Existing evidence was overwritten')
    assert path.read_bytes()==b'first'
    assert stable_id({'a':1,'b':2})==stable_id({'b':2,'a':1})


def test_drive_contacts_keep_pending_status_in_authority_metadata():
    from app.services.kb_versions import authority_of
    result=authority_of({'path':'Drive Imports/Urban Money/Contacts.csv','priority':None,
                         'source_type':None,'doc_type':'RM list'})
    assert 'Drive import, pending approval' in result['notes']
