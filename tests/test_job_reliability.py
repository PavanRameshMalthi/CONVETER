import io
import time
import threading
from pathlib import Path

import pytest
from PIL import Image

from conftest import convert, download, image_bytes, upload
from backend.converters import images, pdf


def test_output_folder_failure_finishes_job(client, monkeypatch):
    files = upload(client, [('sample.png', image_bytes())])
    mkdir = Path.mkdir

    def fail_item_folder(path, *args, **kwargs):
        if path.name == '0' and path.parent.parent.name == 'jobs':
            raise OSError('Test disk failure')
        return mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'mkdir', fail_item_folder)
    response = client.post('/api/jobs', json={'files': [files[0]['id']], 'format': 'jpg'})
    assert response.status_code == 202
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        result = client.get('/api/jobs/' + response.json['id']).json
        if result['status'] not in ('waiting', 'processing'):
            break
        time.sleep(.02)
    assert result['status'] == 'failed'
    assert result['items'][0]['status'] == 'failed'
    assert not result['items'][0]['results']


def test_same_upload_cannot_be_consumed_by_two_jobs(client, monkeypatch):
    files = upload(client, [('sample.png', image_bytes())])
    started, release = threading.Event(), threading.Event()
    convert_image = images.convert

    def delayed(*args):
        started.set()
        assert release.wait(5)
        return convert_image(*args)

    monkeypatch.setattr(images, 'convert', delayed)
    payload = {'files': [files[0]['id']], 'format': 'jpg'}
    first = client.post('/api/jobs', json=payload)
    try:
        assert started.wait(3)
        second = client.post('/api/jobs', json=payload)
        assert second.status_code == 400
        assert second.json['error']
        assert client.delete('/api/files/' + files[0]['id']).status_code == 409
    finally:
        release.set()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        result = client.get('/api/jobs/' + first.json['id']).json
        if result['status'] not in ('waiting', 'processing'):
            break
        time.sleep(.02)
    assert result['status'] == 'completed'
    with Image.open(io.BytesIO(download(client, result['items'][0]['results'][0]))) as image:
        assert image.format == 'JPEG'


@pytest.mark.parametrize('payload', [{}, {'files': []}, {'files': ['missing'], 'format': 'jpg'}])
def test_missing_job_inputs(client, payload):
    response = client.post('/api/jobs', json=payload)
    assert response.status_code == 400
    assert response.json['error']


@pytest.mark.parametrize('name,data', [('empty.png', b''), ('unsupported.xyz', b'data')])
def test_invalid_uploads_leave_no_files(client, app, name, data):
    response = client.post('/api/upload', data={'files': (io.BytesIO(data), name)},
                           content_type='multipart/form-data')
    assert response.status_code == 400
    service = app.extensions['conversion']
    assert not service.files
    assert not list((service.root / 'uploads').iterdir())


def test_repeated_conversions_and_download_expiry(client):
    original = image_bytes()
    for _ in range(2):
        result = convert(client, upload(client, [('sample.png', original)]), 'jpg')
        assert result['status'] == 'completed'
        output = result['items'][0]['results'][0]
        with Image.open(io.BytesIO(download(client, output))) as image:
            assert image.format == 'JPEG'
        assert client.get('/api/download/' + output['id']).status_code == 404


def test_partial_output_failure_leaves_no_results(client, app, monkeypatch):
    import pymupdf

    with pymupdf.open() as document:
        document.new_page()
        data = document.tobytes()
    files = upload(client, [('sample.pdf', data)])

    def incomplete_output(sources, folder, action, settings):
        first = folder / 'first.pdf'
        first.write_bytes(sources[0].read_bytes())
        return [first, folder / 'missing.pdf']

    monkeypatch.setattr(pdf, 'manage', incomplete_output)
    result = convert(client, files, action='split', settings={'ranges': '1'})
    assert result['status'] == 'failed'
    assert not result['items'][0]['results']
    assert not app.extensions['conversion'].results


def test_job_creation_failure_returns_service_error(client, monkeypatch):
    files = upload(client, [('sample.png', image_bytes())])
    mkdir = Path.mkdir

    def fail_job_folder(path, *args, **kwargs):
        if path.parent.name == 'jobs':
            raise OSError('Test disk failure')
        return mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'mkdir', fail_job_folder)
    response = client.post('/api/jobs', json={'files': [files[0]['id']], 'format': 'jpg'})
    assert response.status_code == 503
    assert response.json['error']


def test_oversized_batch_is_cleaned_up(client, app):
    data = image_bytes()
    app.config['MAX_BATCH_SIZE'] = len(data) + 1
    response = client.post('/api/upload', data={'files': [
        (io.BytesIO(data), 'one.png'), (io.BytesIO(data), 'two.png')
    ]}, content_type='multipart/form-data')
    assert response.status_code == 400
    service = app.extensions['conversion']
    assert not service.files
    assert not list((service.root / 'uploads').iterdir())
