import io

from conftest import image_bytes


def test_file_size_limit(app, client):
    app.config['MAX_FILE_SIZE'] = 10
    response = client.post('/api/upload', data={'files': (io.BytesIO(image_bytes()), 'sample.png')},
                           content_type='multipart/form-data')
    assert response.status_code == 400
    assert not app.extensions['conversion'].files


def test_unreadable_image(client):
    response = client.post('/api/upload', data={'files': (io.BytesIO(b'not an image'), 'sample.png')},
                           content_type='multipart/form-data')
    assert response.status_code == 400
    assert response.json['error']
