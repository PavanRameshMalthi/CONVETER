from pathlib import Path

CONVERSIONS = {
    'png': ('jpg', 'webp', 'pdf'),
    'jpg': ('png', 'webp', 'pdf'),
    'webp': ('png', 'jpg'),
    'pdf': ('jpg', 'png'),
    'docx': ('pdf',),
    'doc': ('pdf', 'docx'),
    'txt': ('pdf',),
    'pptx': ('pdf',),
    'ppt': ('pdf',),
}
CATEGORIES = {
    'image': ('png', 'jpg', 'webp'),
    'pdf': ('pdf',),
    'document': ('docx', 'doc', 'txt'),
    'presentation': ('pptx', 'ppt'),
}
IMAGE_ACTIONS = ('resize_image', 'compress_image', 'rotate_image', 'quality_image')
PDF_ACTIONS = ('merge', 'split', 'extract', 'rearrange', 'rotate', 'compress', 'lock', 'unlock')


def category(ext):
    return next((name for name, extensions in CATEGORIES.items() if ext in extensions), None)


def outputs(ext):
    return CONVERSIONS.get(ext, ())


def extension(name):
    ext = Path(name).suffix.lower().lstrip('.')
    return 'jpg' if ext == 'jpeg' else ext


def catalog():
    return {
        'categories': CATEGORIES,
        'conversions': [{'from': src, 'to': dest} for src, targets in CONVERSIONS.items() for dest in targets],
        'image_actions': IMAGE_ACTIONS,
        'pdf_actions': PDF_ACTIONS,
    }
