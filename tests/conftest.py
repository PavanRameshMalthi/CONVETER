import io
import time

import pytest
from PIL import Image

from app import create_app


@pytest.fixture
def app(tmp_path):
    application = create_app({'TESTING': True, 'STORAGE_PATH': tmp_path, 'START_CLEANUP': False})
    yield application
    service = application.extensions['conversion']
    service.pool.shutdown(wait=True)
    service.stop.set()


@pytest.fixture
def client(app):
    return app.test_client()


def image_bytes(fmt='PNG'):
    buffer = io.BytesIO()
    Image.new('RGB', (80, 40), '#6699cc').save(buffer, format=fmt)
    return buffer.getvalue()


def upload(client, files):
    response = client.post('/api/upload', data={
        'files': [(io.BytesIO(content), name) for name, content in files]
    }, content_type='multipart/form-data')
    assert response.status_code == 201, response.json
    return response.json['files']


def convert(client, files, fmt='pdf', action='convert', settings=None):
    response = client.post('/api/jobs', json={'files': [f['id'] for f in files], 'format': fmt,
                                            'action': action, 'settings': settings or {}})
    assert response.status_code == 202, response.json
    for _ in range(3000):
        status = client.get('/api/jobs/' + response.json['id']).json
        if status['status'] not in ('waiting', 'processing'):
            return status
        time.sleep(.05)
    pytest.fail('Job did not finish')


def download(client, result):
    response = client.get('/api/download/' + result['id'])
    assert response.status_code == 200
    data = response.data
    response.close()
    return data
