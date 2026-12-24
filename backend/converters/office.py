import shutil
import subprocess
import time
import textwrap
import pymupdf


def office_convert(source, destination, fmt, config, cancelled):
    executable = shutil.which(config['LIBREOFFICE_PATH'])
    if not executable:
        raise ValueError('LibreOffice is unavailable. Install it and configure LIBREOFFICE_PATH.')
    work = destination.parent / ('office-' + destination.stem)
    work.mkdir()
    profile = (work / 'profile').resolve().as_uri()
    command = [executable, '-env:UserInstallation=' + profile, '--headless',
               '--convert-to', fmt, '--outdir', str(work), str(source.resolve())]
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + config['CONVERSION_TIMEOUT']
    try:
        while process.poll() is None:
            if cancelled():
                raise ValueError('Conversion cancelled.')
            if time.monotonic() > deadline:
                raise ValueError('The conversion timed out.')
            time.sleep(.15)
        result = work / (source.stem + '.' + fmt)
        if process.returncode or not result.exists():
            raise ValueError('LibreOffice could not convert this file.')
        shutil.move(str(result), str(destination))
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        shutil.rmtree(work, ignore_errors=True)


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
