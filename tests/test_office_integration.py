import io
import shutil

import pymupdf
import pytest
from docx import Document

from backend.converters.office import office_convert
from conftest import convert, download, upload


@pytest.mark.parametrize('family,source,target', [
    ('word', 'docx', 'pdf'), ('word', 'doc', 'pdf'), ('word', 'doc', 'docx'),
    ('slides', 'pptx', 'pdf'), ('slides', 'ppt', 'pdf'),
])
def test_office_conversions(app, client, tmp_path, family, source, target):
    if not shutil.which(app.config['LIBREOFFICE_PATH']):
        pytest.skip('LibreOffice is not installed')
    if family == 'word':
        base = tmp_path / 'base.docx'
        document = Document()
        document.add_paragraph('ConvertHub test document')
        document.save(base)
    else:
        from pptx import Presentation
        base = tmp_path / 'base.pptx'
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[0])
        slide.shapes.title.text = 'ConvertHub test slide'
        deck.save(base)
    if source != base.suffix[1:]:
        seed = tmp_path / ('seed.' + source)
        office_convert(base, seed, source, app.config, lambda: False)
    else:
        seed = base
    result = convert(client, upload(client, [('sample.' + source, seed.read_bytes())]), target)
    assert result['items'][0]['status'] == 'completed', result
    data = download(client, result['items'][0]['results'][0])
    assert data
    if target == 'pdf':
        with pymupdf.open(stream=data, filetype='pdf') as document:
            assert len(document) > 0
    else:
        assert Document(io.BytesIO(data)).paragraphs
