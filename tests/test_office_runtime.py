import concurrent.futures
import subprocess
import sys
import threading
from pathlib import Path

import pymupdf
import pytest

from backend.converters import office


def test_detection_priority(monkeypatch):
    calls = []

    def which(name):
        calls.append(name)
        return sys.executable if name == '/usr/bin/libreoffice' else None

    monkeypatch.setattr(office.sys, 'platform', 'linux')
    monkeypatch.setattr(office.shutil, 'which', which)
    assert office.find_libreoffice({'LIBREOFFICE_PATH': '/custom/soffice'}) == str(Path(sys.executable).resolve())
    assert calls == ['/custom/soffice', '/usr/bin/soffice', '/usr/bin/libreoffice']


def test_configured_executable_wins(monkeypatch):
    calls = []

    def which(name):
        calls.append(name)
        return sys.executable

    monkeypatch.setattr(office.shutil, 'which', which)
    assert office.find_libreoffice({'LIBREOFFICE_PATH': '"custom-office"'}) == str(Path(sys.executable).resolve())
    assert calls == ['custom-office']


@pytest.mark.parametrize('platform,first', [
    ('win32', r'C:\Program Files\LibreOffice\program\soffice.exe'),
    ('darwin', '/Applications/LibreOffice.app/Contents/MacOS/soffice'),
    ('linux', '/usr/bin/soffice'),
])
def test_standard_locations_and_path_fallback(monkeypatch, platform, first):
    calls = []

    def which(name):
        calls.append(name)
        return sys.executable if name == 'soffice' else None

    monkeypatch.setattr(office.sys, 'platform', platform)
    monkeypatch.setattr(office.shutil, 'which', which)
    assert office.find_libreoffice({}) == str(Path(sys.executable).resolve())
    assert calls[0] == first
    assert calls[-1] == 'soffice'


def test_missing_executable_messages(monkeypatch, tmp_path):
    monkeypatch.setattr(office, 'find_libreoffice', lambda config: None)
    for configured, message in [('', 'not installed'), ('/missing', 'configured LibreOffice executable')]:
        with pytest.raises(ValueError, match=message):
            office.office_convert(tmp_path / 'source.doc', tmp_path / 'out.pdf', 'pdf',
                                  {'LIBREOFFICE_PATH': configured}, lambda: False)


@pytest.mark.parametrize('error,message', [
    (FileNotFoundError('private path'), 'executable was not found'),
    (PermissionError('private path'), 'could not be started'),
])
def test_start_failure_message(monkeypatch, tmp_path, error, message):
    monkeypatch.setattr(office, 'find_libreoffice', lambda config: 'office')

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(office.subprocess, 'Popen', fail)
    with pytest.raises(ValueError, match=message) as caught:
        office.office_convert(tmp_path / 'source.doc', tmp_path / 'out.pdf', 'pdf',
                              {'CONVERSION_TIMEOUT': 10}, lambda: False)
    assert 'private path' not in str(caught.value)
    assert not list(tmp_path.glob('office-*'))


@pytest.fixture
def office_process(monkeypatch, tmp_path):
    # Exercise real subprocess lifecycle and files with a controlled stand-in.
    script = tmp_path / 'office_fixture.py'
    script.write_text("""
import sys, time
from pathlib import Path
import pymupdf
from docx import Document
args = sys.argv[1:]
source = Path(args[-1])
out = Path(args[args.index('--outdir') + 1])
fmt = args[args.index('--convert-to') + 1]
mode = source.read_text()
if mode == 'sleep':
    time.sleep(10)
if mode == 'invalid':
    print('Error: source file could not be loaded', file=sys.stderr)
    sys.exit(1)
if mode == 'failure':
    print('internal diagnostic', file=sys.stderr)
    sys.exit(2)
if mode == 'missing':
    sys.exit(0)
result = out / (source.stem + '.' + fmt)
if mode == 'empty':
    result.touch()
elif fmt == 'pdf':
    with pymupdf.open() as doc:
        doc.new_page().insert_text((30, 30), 'Converted')
        doc.save(result)
else:
    Document().save(result)
""", encoding='utf-8')
    original = subprocess.Popen

    def popen(args, **kwargs):
        if args[0] == 'test-office':
            args = [sys.executable, str(script), *args[1:]]
        return original(args, **kwargs)

    monkeypatch.setattr(office, 'find_libreoffice', lambda config: 'test-office')
    monkeypatch.setattr(office.subprocess, 'Popen', popen)
    return tmp_path


def test_concurrent_conversions_and_cleanup(office_process):
    root = office_process
    source = root / 'source.doc'
    source.write_text('valid')
    config = {'CONVERSION_TIMEOUT': 15}

    def convert(index):
        target = root / f'output-{index}.pdf'
        office.office_convert(source, target, 'pdf', config, lambda: False)
        with pymupdf.open(target) as doc:
            assert 'Converted' in doc[0].get_text()

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(convert, range(3)))
    target = root / 'output.docx'
    office.office_convert(source, target, 'docx', config, lambda: False)
    from docx import Document
    assert Document(target) is not None
    assert not list(root.glob('office-*'))


@pytest.mark.parametrize('mode,message', [
    ('invalid', 'document could not be read'),
    ('failure', 'could not complete'),
    ('missing', 'did not generate a PDF'),
    ('empty', 'did not generate a PDF'),
    ('sleep', 'timed out'),
])
def test_conversion_errors_and_cleanup(office_process, mode, message):
    source = office_process / 'source.doc'
    source.write_text(mode)
    with pytest.raises(ValueError, match=message):
        office.office_convert(source, office_process / 'out.pdf', 'pdf',
                              {'CONVERSION_TIMEOUT': 1 if mode == 'sleep' else 15}, lambda: False)
    assert not list(office_process.glob('office-*'))
    assert not (office_process / 'out.pdf').exists()


def test_cancellation_cleans_up(office_process):
    source = office_process / 'source.doc'
    source.write_text('sleep')
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(ValueError, match='cancelled'):
        office.office_convert(source, office_process / 'out.pdf', 'pdf',
                              {'CONVERSION_TIMEOUT': 15}, cancelled.is_set)
    assert not list(office_process.glob('office-*'))
