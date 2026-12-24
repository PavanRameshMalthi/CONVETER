import io
import random
import threading
import time

import pymupdf
import pytest
from PIL import Image

from conftest import convert, download, image_bytes, upload


def make_pdf(pages=4):
    with pymupdf.open() as document:
        for i in range(pages):
            document.new_page().insert_text((50, 50), str(i + 1))
        return document.tobytes()


@pytest.mark.parametrize('source,target,source_format,target_format', [
    ('png', 'jpg', 'PNG', 'JPEG'), ('jpg', 'png', 'JPEG', 'PNG'),
    ('png', 'webp', 'PNG', 'WEBP'), ('webp', 'png', 'WEBP', 'PNG'),
    ('jpg', 'webp', 'JPEG', 'WEBP'), ('webp', 'jpg', 'WEBP', 'JPEG'),
    ('jpeg', 'png', 'JPEG', 'PNG'),
])
def test_image_conversions(client, source, target, source_format, target_format):
    files = upload(client, [('sample.' + source, image_bytes(source_format))])
    result = convert(client, files, target)
    assert result['items'][0]['status'] == 'completed', result
    data = download(client, result['items'][0]['results'][0])
    assert data
    with Image.open(io.BytesIO(data)) as image:
        assert image.format == target_format
        assert image.size == (80, 40)


@pytest.mark.parametrize('source,fmt', [('png', 'PNG'), ('jpg', 'JPEG')])
def test_image_to_pdf(client, source, fmt):
    result = convert(client, upload(client, [('image.' + source, image_bytes(fmt))]), 'pdf')
    data = download(client, result['items'][0]['results'][0])
    with pymupdf.open(stream=data, filetype='pdf') as document:
        assert len(document) == 1


@pytest.mark.parametrize('target,fmt', [('png', 'PNG'), ('jpg', 'JPEG')])
def test_pdf_to_images(client, target, fmt):
    result = convert(client, upload(client, [('pages.pdf', make_pdf(2))]), target)
    assert len(result['items'][0]['results']) == 2
    for item in result['items'][0]['results']:
        with Image.open(io.BytesIO(download(client, item))) as image:
            assert image.format == fmt


def test_text_to_pdf(client):
    result = convert(client, upload(client, [('notes.txt', b'Hello ConvertHub')]), 'pdf')
    with pymupdf.open(stream=download(client, result['items'][0]['results'][0]), filetype='pdf') as document:
        assert 'Hello ConvertHub' in document[0].get_text()


def test_transparency(client):
    buffer = io.BytesIO()
    Image.new('RGBA', (20, 10), (255, 0, 0, 0)).save(buffer, format='PNG')
    result = convert(client, upload(client, [('alpha.png', buffer.getvalue())]), 'jpg',
                     settings={'background': '#00ff00'})
    with Image.open(io.BytesIO(download(client, result['items'][0]['results'][0]))) as image:
        r, g, b = image.getpixel((5, 5))
        assert g > 240 and r < 15 and b < 15
    result = convert(client, upload(client, [('alpha.png', buffer.getvalue())]), 'webp')
    with Image.open(io.BytesIO(download(client, result['items'][0]['results'][0]))) as image:
        assert image.convert('RGBA').getpixel((5, 5))[3] == 0


@pytest.mark.parametrize('action,settings,size', [
    ('resize_image', {'width': 40}, (40, 20)),
    ('resize_image', {'width': 30, 'height': 30, 'aspect': False}, (30, 30)),
    ('resize_image', {'percent': 50}, (40, 20)),
    ('rotate_image', {'rotate': 90}, (40, 80)),
    ('rotate_image', {'rotate': 180}, (80, 40)),
    ('rotate_image', {'rotate': 270}, (40, 80)),
    ('compress_image', {'quality': 60}, (80, 40)),
    ('quality_image', {'quality': 30}, (80, 40)),
])
def test_image_editing(client, action, settings, size):
    result = convert(client, upload(client, [('image.jpg', image_bytes('JPEG'))]),
                     action=action, settings=settings)
    assert result['items'][0]['status'] == 'completed', result
    with Image.open(io.BytesIO(download(client, result['items'][0]['results'][0]))) as image:
        assert image.format == 'JPEG'
        assert image.size == size


def test_compression_reduces_noisy_image(client):
    rng = random.Random(42)
    buffer = io.BytesIO()
    Image.frombytes('RGB', (160, 120), rng.randbytes(160 * 120 * 3)).save(buffer, format='JPEG', quality=100)
    files = upload(client, [('photo.jpg', buffer.getvalue())])
    result = convert(client, files, action='compress_image', settings={'quality': 30})
    data = download(client, result['items'][0]['results'][0])
    assert len(data) < len(buffer.getvalue())
    with Image.open(io.BytesIO(data)) as image:
        image.load()


@pytest.mark.parametrize('action,settings,counts', [
    ('split', {'ranges': '1-2;3-4'}, [2, 2]),
    ('extract', {'pages': '3,1'}, [2]),
    ('rearrange', {'pages': '4,3,2,1'}, [4]),
    ('rotate', {'rotate': 90}, [4]),
    ('rotate', {'rotate': 180, 'pages': '2'}, [4]),
    ('rotate', {'rotate': 270}, [4]),
    ('compress', {'level': 'low'}, [4]),
    ('compress', {'level': 'medium'}, [4]),
    ('compress', {'level': 'high'}, [4]),
])
def test_pdf_editing(client, action, settings, counts):
    result = convert(client, upload(client, [('pages.pdf', make_pdf())]), action=action, settings=settings)
    assert result['items'][0]['status'] == 'completed', result
    outputs = result['items'][0]['results']
    assert len(outputs) == len(counts)
    for output, count in zip(outputs, counts):
        with pymupdf.open(stream=download(client, output), filetype='pdf') as document:
            assert len(document) == count
            if action == 'rearrange':
                assert '4' in document[0].get_text()
            if action == 'rotate':
                page = 1 if settings.get('pages') else 0
                assert document[page].rotation == settings['rotate']


def test_merge_order(client):
    files = upload(client, [('first.pdf', make_pdf(1)), ('second.pdf', make_pdf(2))])
    result = convert(client, files[::-1], action='merge')
    with pymupdf.open(stream=download(client, result['items'][0]['results'][0]), filetype='pdf') as document:
        assert len(document) == 3
        assert '2' in document[1].get_text()


def test_batch_downloads_and_cleanup(client, app):
    files = upload(client, [('one.png', image_bytes()), ('two.png', image_bytes())])
    result = convert(client, files, 'jpg')
    assert result['progress'] == 100
    for item in result['items']:
        assert item['status'] == 'completed'
        output = item['results'][0]
        with Image.open(io.BytesIO(download(client, output))) as image:
            image.load()
        assert client.get('/api/download/' + output['id']).status_code == 404
    service = app.extensions['conversion']
    assert not service.files and not service.results
    for job in service.jobs.values():
        job['created'] = 0
    service.cleanup()
    assert not service.jobs


def test_invalid_range_and_retry(client):
    result = convert(client, upload(client, [('pages.pdf', make_pdf())]),
                     action='split', settings={'ranges': '1-3;3-4'})
    assert result['items'][0]['status'] == 'failed'
    result = convert(client, upload(client, [('pages.pdf', make_pdf())]),
                     action='split', settings={'ranges': '1-2;3-4'})
    assert result['items'][0]['status'] == 'completed'


def test_cancel(client, monkeypatch):
    from backend.converters import images
    started, release = threading.Event(), threading.Event()
    original = images.convert

    def delayed(*args):
        started.set()
        release.wait(5)
        return original(*args)

    monkeypatch.setattr(images, 'convert', delayed)
    files = upload(client, [('one.png', image_bytes())])
    response = client.post('/api/jobs', json={'files': [files[0]['id']], 'format': 'jpg'})
    jid = response.json['id']
    assert started.wait(3)
    assert client.post('/api/jobs/' + jid + '/cancel').status_code == 200
    release.set()
    for _ in range(500):
        result = client.get('/api/jobs/' + jid).json
        if result['status'] == 'cancelled':
            break
        time.sleep(.01)
    assert result['status'] == 'cancelled'
    assert not result['items'][0]['results']
