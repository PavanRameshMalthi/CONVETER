import shutil

import pymupdf
from pypdf import PdfReader, PdfWriter


def _is_encrypted_document(document):
    """Return whether an opened PyMuPDF document has password or encryption protection."""
    # Check needs_pass first because metadata is None when locked and needs_pass
    # must never be called after authenticate() in PyMuPDF 2.3.
    return bool(document.needs_pass or (document.metadata or {}).get('encryption'))


def _ensure_unencrypted_pdf(source):
    """Verify that a PDF file is readable and not password-protected."""
    try:
        with pymupdf.open(stream=source.read_bytes(), filetype='pdf') as document:
            if not document.is_pdf:
                raise ValueError('Choose a valid PDF with at least one page.')
            if _is_encrypted_document(document):
                raise ValueError('Encrypted PDFs are not supported by this workspace.')
            if document.page_count < 1:
                raise ValueError('Choose a valid PDF with at least one page.')
    except (pymupdf.FileDataError, pymupdf.EmptyFileError, RuntimeError):
        raise ValueError('This PDF could not be read. Check that the file is complete and valid.') from None


def _lock_pdf(source, output, password):
    """Encrypt an unencrypted PDF using AES-256 protection."""
    if not isinstance(password, str) or not password:
        raise ValueError('Enter a password.')
    if len(password) > 40:
        raise ValueError('Password must be 40 characters or fewer.')
    try:
        with pymupdf.open(stream=source.read_bytes(), filetype='pdf') as document:
            if not document.is_pdf:
                raise ValueError('Choose a valid PDF with at least one page.')
            if _is_encrypted_document(document):
                raise ValueError('This PDF is already password-protected.')
            if document.page_count < 1:
                raise ValueError('Choose a valid PDF with at least one page.')
            document.save(
                output,
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                user_pw=password,
                owner_pw=password,
                permissions=4095,
            )
    except (pymupdf.FileDataError, pymupdf.EmptyFileError, RuntimeError):
        output.unlink(missing_ok=True)
        raise ValueError('This PDF could not be protected. Check that the file is valid and try again.') from None


def _unlock_pdf(source, output, password):
    """Authenticate the password and write an unencrypted copy of the PDF."""
    if not isinstance(password, str) or not password:
        raise ValueError('Enter a password.')
    try:
        with pymupdf.open(stream=source.read_bytes(), filetype='pdf') as document:
            if not document.is_pdf:
                raise ValueError('Choose a valid PDF with at least one page.')
            needs_open_password = bool(document.needs_pass)
            if not needs_open_password and not (document.metadata or {}).get('encryption'):
                raise ValueError('This PDF is not password-protected.')
            auth = document.authenticate(password)
            if not auth or (not needs_open_password and not (auth & 4)):
                raise ValueError('Incorrect password. Please check the password and try again.')
            if document.page_count < 1:
                raise ValueError('Choose a valid PDF with at least one page.')
            document.save(output, encryption=pymupdf.PDF_ENCRYPT_NONE)
    except (pymupdf.FileDataError, pymupdf.EmptyFileError, RuntimeError):
        output.unlink(missing_ok=True)
        raise ValueError('This PDF could not be unlocked. Check that the file is valid and try again.') from None


def render(source, folder, fmt, prefix):
    results = []
    with pymupdf.open(stream=source.read_bytes(), filetype='pdf') as document:
        if _is_encrypted_document(document):
            raise ValueError('Encrypted PDFs are not supported by this workspace.')
        for index, page in enumerate(document):
            path = folder / f'{prefix}-page-{index + 1}.{fmt}'
            pix = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
            pix.save(str(path), jpg_quality=85)
            results.append(path)
    return results


def page_numbers(value, count):
    result = []
    try:
        for part in str(value).split(','):
            part = part.strip()
            if '-' in part:
                start, end = map(int, part.split('-', 1))
                if start < 1 or end > count or start > end:
                    raise ValueError
                result.extend(range(start, end + 1))
            else:
                result.append(int(part))
    except ValueError:
        raise ValueError('Enter valid page numbers or ascending ranges, such as 1-3,5.') from None
    if not result or any(n < 1 or n > count for n in result) or len(set(result)) != len(result):
        raise ValueError('Choose valid, non-repeating page numbers.')
    return result


def manage(sources, folder, action, settings):
    if action == 'lock':
        output = folder / 'lock.pdf'
        _lock_pdf(sources[0], output, settings.get('password', ''))
        return [output]
    if action == 'unlock':
        output = folder / 'unlock.pdf'
        _unlock_pdf(sources[0], output, settings.get('password', ''))
        return [output]
    if action == 'merge':
        writer = PdfWriter()
        for source in sources:
            _ensure_unencrypted_pdf(source)
            writer.append(str(source))
        output = folder / 'merged.pdf'
        writer.write(output)
        return [output]
    if action == 'compress':
        output = folder / 'compressed.pdf'
        level = settings.get('level', 'medium')
        with pymupdf.open(stream=sources[0].read_bytes(), filetype='pdf') as document:
            if _is_encrypted_document(document):
                raise ValueError('Encrypted PDFs are not supported by this workspace.')
            document.save(output, garbage={'low': 1, 'medium': 3, 'high': 4}[level],
                          deflate=True, deflate_images=True, deflate_fonts=True,
                          use_objstms=0 if level == 'low' else 1)
        # Lossless optimization can increase the size of an already optimized file.
        if output.stat().st_size >= sources[0].stat().st_size:
            shutil.copyfile(sources[0], output)
        return [output]
    _ensure_unencrypted_pdf(sources[0])
    reader = PdfReader(sources[0])
    if reader.is_encrypted:
        raise ValueError('Encrypted PDFs are not supported by this workspace.')
    count = len(reader.pages)
    if action == 'split':
        groups = [page_numbers(x, count) for x in settings['ranges'].split(';')]
        flat = [n for group in groups for n in group]
        if len(set(flat)) != len(flat):
            raise ValueError('Split ranges must not overlap.')
    elif action in ('extract', 'rearrange'):
        groups = [page_numbers(settings['pages'], count)]
        if action == 'rearrange' and len(groups[0]) != count:
            raise ValueError('Rearrangement must include every page once.')
    else:
        groups = [list(range(1, count + 1))]
    rotated = set(page_numbers(settings['pages'], count)) if action == 'rotate' and settings.get('pages') else None
    outputs = []
    for index, group in enumerate(groups):
        writer = PdfWriter()
        if action == 'rotate':
            for number in group:
                if rotated is None or number in rotated:
                    reader.pages[number - 1].rotate(settings.get('rotate', 90))
        writer.append(reader, pages=[number - 1 for number in group])
        path = folder / f'{action}-{index + 1}.pdf'
        writer.write(path)
        outputs.append(path)
    return outputs
