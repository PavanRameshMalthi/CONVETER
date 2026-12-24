import pymupdf
from pypdf import PdfReader, PdfWriter


def render(source, folder, fmt, prefix):
    results = []
    with pymupdf.open(source) as document:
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
    if action == 'merge':
        writer = PdfWriter()
        for source in sources:
            writer.append(str(source))
        output = folder / 'merged.pdf'
        writer.write(output)
        return [output]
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
        for number in group:
            page = reader.pages[number - 1]
            if action == 'rotate' and (rotated is None or number in rotated):
                page.rotate(settings.get('rotate', 90))
            added = writer.add_page(page)
            if action == 'compress':
                added.compress_content_streams(level={'low': 1, 'medium': 6, 'high': 9}[settings.get('level', 'medium')])
        if action == 'compress':
            writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
        path = folder / f'{action}-{index + 1}.pdf'
        writer.write(path)
        outputs.append(path)
    return outputs
