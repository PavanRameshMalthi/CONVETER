import io

import pymupdf
import pytest

from conftest import convert, download, upload


def sample_pdf():
    with pymupdf.open() as doc:
        for n in range(3):
            page = doc.new_page()
            page.insert_text((50, 50), f'Page {n + 1}')
            for y in range(70, 700, 15):
                page.insert_text((50, y), 'Readable document content ' * 4, fontsize=8)
        doc.set_metadata({'title': 'Editing sample'})
        doc.set_toc([[1, 'First page', 1], [1, 'Second page', 2]])
        return doc.tobytes()


def test_compress_preserves_document_and_never_grows(client):
    original = sample_pdf()
    result = convert(client, upload(client, [('sample.pdf', original)]), action='compress',
                     settings={'level': 'high'})
    assert result['status'] == 'completed', result
    data = download(client, result['items'][0]['results'][0])
    assert len(data) < len(original)
    with pymupdf.open(stream=data, filetype='pdf') as doc:
        assert len(doc) == 3
        assert doc.metadata['title'] == 'Editing sample'
        assert len(doc.get_toc()) == 2
        for n, page in enumerate(doc):
            assert f'Page {n + 1}' in page.get_text()


@pytest.mark.parametrize('action,settings,expected', [
    ('split', {'ranges': '1-2;3'}, [[1, 2], [3]]),
    ('extract', {'pages': '3,1'}, [[3, 1]]),
    ('rearrange', {'pages': '3,1,2'}, [[3, 1, 2]]),
    ('rotate', {'rotate': 90, 'pages': '1,3'}, [[1, 2, 3]]),
])
def test_page_tools_readable_outputs(client, action, settings, expected):
    result = convert(client, upload(client, [('sample.pdf', sample_pdf())]),
                     action=action, settings=settings)
    assert result['status'] == 'completed', result
    outputs = result['items'][0]['results']
    assert len(outputs) == len(expected)
    for output, pages in zip(outputs, expected):
        with pymupdf.open(stream=download(client, output), filetype='pdf') as doc:
            assert len(doc) == len(pages)
            for page, number in zip(doc, pages):
                assert f'Page {number}' in page.get_text()
                if action == 'rotate':
                    assert page.rotation == (90 if number in (1, 3) else 0)


@pytest.mark.parametrize('action,settings', [
    ('split', {'ranges': '1-2;2-3'}),
    ('split', {'ranges': '0-2'}),
    ('extract', {'pages': '4'}),
    ('rearrange', {'pages': '1,2'}),
    ('rotate', {'rotate': 90, 'pages': '2,2'}),
])
def test_invalid_page_choices_have_no_download(client, action, settings):
    result = convert(client, upload(client, [('sample.pdf', sample_pdf())]),
                     action=action, settings=settings)
    assert result['status'] == 'failed'
    assert result['items'][0]['error']
    assert not result['items'][0]['results']


@pytest.mark.parametrize('data', [b'not a PDF', b'%PDF-1.7\ncorrupted'])
def test_invalid_pdf_upload(client, app, data):
    response = client.post('/api/upload', data={'files': (io.BytesIO(data), 'bad.pdf')},
                           content_type='multipart/form-data')
    assert response.status_code == 400
    assert response.json['error']
    assert not app.extensions['conversion'].files
    assert not list((app.extensions['conversion'].root / 'uploads').iterdir())


def test_merge_result_name_and_cleanup(client, app):
    files = upload(client, [('a.pdf', sample_pdf()), ('b.pdf', sample_pdf())])
    result = convert(client, files, action='merge')
    output = result['items'][0]['results'][0]
    assert output['name'] == 'merged.pdf'
    with pymupdf.open(stream=download(client, output), filetype='pdf') as doc:
        assert len(doc) == 6
    service = app.extensions['conversion']
    assert not service.files and not service.results
    for job in service.jobs.values():
        job['created'] = 0
    service.cleanup()
    assert not list((service.root / 'jobs').iterdir())


def test_lock_and_unlock_aes256_roundtrip(client, app):
    original = sample_pdf()
    password = 'Str0ng!Password#2026'

    uploaded = upload(client, [('secret-report.pdf', original)])
    assert uploaded[0]['details']['pages'] == 3
    assert uploaded[0]['details']['encrypted'] is False

    lock_result = convert(client, uploaded, action='lock',
                          settings={'password': password, 'confirm_password': password})
    assert lock_result['status'] == 'completed', lock_result
    assert password not in str(lock_result)
    lock_output = lock_result['items'][0]['results'][0]
    assert lock_output['name'] == 'secret-report-lock.pdf'

    protected_bytes = download(client, lock_output)
    assert client.get('/api/download/' + lock_output['id']).status_code == 404
    assert b'/AESV3' in protected_bytes

    with pymupdf.open(stream=protected_bytes, filetype='pdf') as locked_doc:
        assert locked_doc.needs_pass
        assert locked_doc.authenticate('wrong-password') == 0
        assert locked_doc.authenticate(password) != 0
        assert len(locked_doc) == 3
        assert locked_doc.metadata['title'] == 'Editing sample'
        assert len(locked_doc.get_toc()) == 2
        assert 'Page 1' in locked_doc[0].get_text()

    uploaded_locked = upload(client, [('secret-report-lock.pdf', protected_bytes)])
    assert uploaded_locked[0]['details']['encrypted'] is True
    assert uploaded_locked[0]['details']['needs_password'] is True

    unlock_result = convert(client, uploaded_locked, action='unlock',
                            settings={'password': password})
    assert unlock_result['status'] == 'completed', unlock_result
    assert password not in str(unlock_result)
    unlock_output = unlock_result['items'][0]['results'][0]
    assert unlock_output['name'] == 'secret-report-lock-unlock.pdf'

    unlocked_bytes = download(client, unlock_output)
    assert client.get('/api/download/' + unlock_output['id']).status_code == 404

    with pymupdf.open(stream=unlocked_bytes, filetype='pdf') as doc:
        assert not doc.needs_pass
        assert not doc.is_encrypted
        assert doc.metadata.get('encryption') is None
        assert len(doc) == 3
        assert doc.metadata['title'] == 'Editing sample'
        assert len(doc.get_toc()) == 2
        for n, page in enumerate(doc):
            assert f'Page {n + 1}' in page.get_text()

    import pypdf
    reader = pypdf.PdfReader(io.BytesIO(unlocked_bytes))
    assert not reader.is_encrypted
    assert len(reader.pages) == 3

    service = app.extensions['conversion']
    assert not service.files and not service.results
    for job in service.jobs.values():
        job['created'] = 0
    service.cleanup()
    assert not list((service.root / 'jobs').iterdir())


def test_unlock_rejects_wrong_password_and_cleans_up(client, app):
    with pymupdf.open(stream=sample_pdf(), filetype='pdf') as doc:
        protected = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                                user_pw='correct-pw', owner_pw='correct-pw')

    result = convert(client, upload(client, [('locked.pdf', protected)]),
                     action='unlock', settings={'password': 'wrong-pw'})
    assert result['status'] == 'failed'
    assert 'incorrect password' in result['items'][0]['error'].lower()
    assert 'wrong-pw' not in result['items'][0]['error']
    assert not result['items'][0]['results']
    service = app.extensions['conversion']
    assert not service.files and not service.results


def test_unlock_handles_already_unencrypted_pdf(client):
    result = convert(client, upload(client, [('plain.pdf', sample_pdf())]),
                     action='unlock', settings={'password': 'any-password'})
    assert result['status'] == 'failed'
    assert 'not password-protected' in result['items'][0]['error'].lower()
    assert not result['items'][0]['results']


def test_lock_handles_already_encrypted_pdf(client):
    with pymupdf.open(stream=sample_pdf(), filetype='pdf') as doc:
        protected = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                                user_pw='pw1', owner_pw='pw1')
    result = convert(client, upload(client, [('locked.pdf', protected)]),
                     action='lock', settings={'password': 'pw2', 'confirm_password': 'pw2'})
    assert result['status'] == 'failed'
    assert 'already password-protected' in result['items'][0]['error'].lower()
    assert not result['items'][0]['results']


def test_lock_and_unlock_validation_errors(client, app):
    files = upload(client, [('sample.pdf', sample_pdf())])
    fid = files[0]['id']

    for action, settings in [
        ('lock', {'password': '', 'confirm_password': ''}),
        ('lock', {'password': 'abc', 'confirm_password': 'xyz'}),
        ('lock', {'password': 'a' * 41, 'confirm_password': 'a' * 41}),
        ('lock', {'password': 123, 'confirm_password': 123}),
        ('unlock', {'password': ''}),
        ('unlock', {}),
    ]:
        resp = client.post('/api/jobs', json={'files': [fid], 'format': 'pdf',
                                              'action': action, 'settings': settings})
        assert resp.status_code == 400, (action, settings, resp.json)
        assert resp.json['error']

    assert client.delete('/api/files/' + fid).status_code == 200
    assert not app.extensions['conversion'].files


def test_unlock_supports_object_streams_pypdf_rc4_and_owner_only(client):
    # Object-stream encrypted PDF
    with pymupdf.open(stream=sample_pdf(), filetype='pdf') as doc:
        objstm_enc = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                                 user_pw='objpw', owner_pw='objpw', use_objstms=1)
    res1 = convert(client, upload(client, [('objstm.pdf', objstm_enc)]),
                   action='unlock', settings={'password': 'objpw'})
    assert res1['status'] == 'completed', res1
    with pymupdf.open(stream=download(client, res1['items'][0]['results'][0]), filetype='pdf') as d1:
        assert not d1.needs_pass and len(d1) == 3

    # pypdf RC4-128 encrypted PDF
    import pypdf
    writer = pypdf.PdfWriter()
    writer.append(io.BytesIO(sample_pdf()))
    writer.encrypt('rc4pw', algorithm='RC4-128')
    buf = io.BytesIO()
    writer.write(buf)
    res2 = convert(client, upload(client, [('rc4.pdf', buf.getvalue())]),
                   action='unlock', settings={'password': 'rc4pw'})
    assert res2['status'] == 'completed', res2
    with pymupdf.open(stream=download(client, res2['items'][0]['results'][0]), filetype='pdf') as d2:
        assert not d2.needs_pass and len(d2) == 3

    # Owner-only encrypted PDF (empty user password, non-empty owner password)
    with pymupdf.open(stream=sample_pdf(), filetype='pdf') as doc:
        owner_enc = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                                user_pw='', owner_pw='owner-secret')
    wrong_owner = convert(client, upload(client, [('owner.pdf', owner_enc)]),
                          action='unlock', settings={'password': 'not-owner'})
    assert wrong_owner['status'] == 'failed'
    right_owner = convert(client, upload(client, [('owner.pdf', owner_enc)]),
                          action='unlock', settings={'password': 'owner-secret'})
    assert right_owner['status'] == 'completed', right_owner
    with pymupdf.open(stream=download(client, right_owner['items'][0]['results'][0]), filetype='pdf') as d3:
        assert d3.metadata.get('encryption') is None


def test_other_pdf_tools_reject_encrypted_pdf_safely(client):
    with pymupdf.open(stream=sample_pdf(), filetype='pdf') as doc:
        protected = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                                user_pw='secret', owner_pw='secret')

    for fmt, action, settings in [
        ('png', 'convert', {}),
        ('pdf', 'compress', {'level': 'medium'}),
        ('pdf', 'split', {'ranges': '1-2;3'}),
        ('pdf', 'rotate', {'rotate': 90}),
    ]:
        res = convert(client, upload(client, [('locked.pdf', protected)]),
                      fmt=fmt, action=action, settings=settings)
        assert res['status'] == 'failed'
        assert res['items'][0]['error']
        assert not res['items'][0]['results']

    pair = upload(client, [('a.pdf', protected), ('b.pdf', sample_pdf())])
    merge_res = convert(client, pair, action='merge')
    assert merge_res['status'] == 'failed'
    assert merge_res['items'][0]['error']


def test_catalog_and_frontend_expose_lock_and_unlock(client):
    catalog = client.get('/api/catalog').json
    assert 'lock' in catalog['pdf_actions']
    assert 'unlock' in catalog['pdf_actions']

    app_js = client.get('/assets/js/app.js')
    assert app_js.status_code == 200
    assert b'Protect your PDF document with a password.' in app_js.data
    assert b'Remove PDF password protection using the correct password.' in app_js.data
    app_js.close()
