import io

import pytest

from backend import formats


def test_conversion_matrix():
    assert formats.CONVERSIONS == {
        'png': ('jpg', 'webp', 'pdf'), 'jpg': ('png', 'webp', 'pdf'),
        'webp': ('png', 'jpg'), 'pdf': ('jpg', 'png'),
        'docx': ('pdf',), 'doc': ('pdf', 'docx'), 'txt': ('pdf',),
        'pptx': ('pdf',), 'ppt': ('pdf',),
    }


@pytest.mark.parametrize('extension', ['gif', 'bmp', 'tiff', 'svg', 'xlsx', 'xls', 'csv', 'ods', 'odp'])
def test_removed_formats_are_not_accepted(client, extension):
    response = client.post('/api/upload', data={'files': (io.BytesIO(b'example'), 'sample.' + extension)},
                           content_type='multipart/form-data')
    assert response.status_code == 400
