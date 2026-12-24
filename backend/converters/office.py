import logging
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import textwrap
from pathlib import Path

import pymupdf

logger = logging.getLogger(__name__)


def find_libreoffice(config):
    """Resolve the configured executable, standard installations, then PATH."""
    configured = (config.get('LIBREOFFICE_PATH') or '').strip().strip('"')
    if sys.platform == 'win32':
        locations = [
            r'C:\Program Files\LibreOffice\program\soffice.exe',
            r'C:\Program Files (x86)\LibreOffice\program\soffice.exe',
        ]
    elif sys.platform == 'darwin':
        locations = ['/Applications/LibreOffice.app/Contents/MacOS/soffice']
    else:
        locations = ['/usr/bin/soffice', '/usr/bin/libreoffice']
    for candidate in [configured, *locations, 'soffice', 'libreoffice']:
        if candidate:
            executable = shutil.which(candidate)
            if executable:
                return str(Path(executable).resolve())
    return None


def stop_office_process(process):
    """Stop the conversion process and its children on cancellation or timeout."""
    if os.name == 'nt':
        if process.poll() is None:
            try:
                subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False)
            except (OSError, subprocess.TimeoutExpired):
                logger.exception('Could not stop LibreOffice process tree')
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    process.communicate()


def office_convert(source, destination, fmt, config, cancelled):
    executable = find_libreoffice(config)
    if not executable:
        if config.get('LIBREOFFICE_PATH'):
            raise ValueError('The configured LibreOffice executable was not found. Check the server configuration.')
        raise ValueError('LibreOffice is not installed or could not be located. Please contact the administrator.')

    # A separate profile lets simultaneous jobs run independently.
    with tempfile.TemporaryDirectory(prefix='office-', dir=destination.parent, ignore_cleanup_errors=True) as folder:
        work = Path(folder).resolve()
        profile = (work / 'profile').as_uri()
        command = [executable, '-env:UserInstallation=' + profile, '--headless',
                   '--convert-to', fmt, '--outdir', str(work), str(source.resolve())]
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       start_new_session=os.name != 'nt')
        except FileNotFoundError as exc:
            logger.exception('LibreOffice executable could not be started')
            raise ValueError('The LibreOffice executable was not found. Please contact the administrator.') from exc
        except OSError as exc:
            logger.exception('LibreOffice process could not be started')
            raise ValueError('LibreOffice could not be started. Please contact the administrator.') from exc

        deadline = time.monotonic() + max(1, config['CONVERSION_TIMEOUT'])
        finished = False
        try:
            while True:
                if cancelled():
                    raise ValueError('Conversion cancelled.')
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    logger.warning('LibreOffice conversion timed out')
                    raise ValueError('The conversion timed out. Please try a smaller document.')
                try:
                    stdout, stderr = process.communicate(timeout=min(.15, remaining))
                    finished = True
                    break
                except subprocess.TimeoutExpired:
                    continue
            result = work / (source.stem + '.' + fmt)
            diagnostic = (stdout + b'\n' + stderr).decode('utf-8', errors='replace')
            if process.returncode or not result.is_file() or result.stat().st_size == 0:
                logger.warning('LibreOffice conversion failed (exit %s): %s', process.returncode, diagnostic)
                if 'source file could not be loaded' in diagnostic.lower():
                    raise ValueError('The document could not be read. It may be damaged or unsupported.')
                if process.returncode:
                    raise ValueError('LibreOffice could not complete the conversion. Please try again.')
                if fmt == 'pdf':
                    raise ValueError('LibreOffice did not generate a PDF. Check that the document is valid.')
                raise ValueError('LibreOffice did not generate the requested document.')
            shutil.move(str(result), str(destination))
        finally:
            if not finished:
                stop_office_process(process)


def document_convert(source, destination, ext, fmt, config, cancelled):
    if ext == 'txt' and fmt == 'pdf':
        font = pymupdf.Font('cjk')
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_font(fontname='unicode', fontbuffer=font.buffer)
            y = 50
            for paragraph in source.read_text(encoding='utf-8-sig').splitlines():
                for line in textwrap.wrap(paragraph, width=65) or ['']:
                    if y > 790:
                        page = document.new_page()
                        page.insert_font(fontname='unicode', fontbuffer=font.buffer)
                        y = 50
                    page.insert_text((45, y), line, fontname='unicode', fontsize=11)
                    y += 16
            document.save(destination, deflate=True)
    else:
        office_convert(source, destination, fmt, config, cancelled)
