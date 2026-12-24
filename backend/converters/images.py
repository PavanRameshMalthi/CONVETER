from PIL import Image, ImageOps


def convert(source, destination, fmt, settings):
    with Image.open(source) as original:
        image = ImageOps.exif_transpose(original)
        transparent = 'A' in image.getbands() or 'transparency' in image.info
        image = image.convert('RGBA' if transparent else 'RGB')
        width, height = image.size
        percent = settings.get('percent')
        target_w, target_h = settings.get('width'), settings.get('height')
        if percent:
            target_w, target_h = max(1, round(width * percent / 100)), max(1, round(height * percent / 100))
        elif target_w or target_h:
            if settings.get('aspect', True):
                scale = min(target_w / width if target_w else float('inf'),
                            target_h / height if target_h else float('inf'))
                target_w, target_h = max(1, round(width * scale)), max(1, round(height * scale))
            else:
                target_w, target_h = target_w or width, target_h or height
        if target_w and target_h:
            if target_w * target_h > 40_000_000:
                raise ValueError('The requested image dimensions are too large.')
            image = image.resize((target_w, target_h), Image.Resampling.LANCZOS)
        if settings.get('rotate'):
            image = image.rotate(-settings['rotate'], expand=True)
        if fmt in ('jpg', 'pdf'):
            background = Image.new('RGBA', image.size, settings.get('background', '#ffffff'))
            background.alpha_composite(image.convert('RGBA'))
            image = background.convert('RGB')
        options = {}
        if fmt in ('jpg', 'webp'):
            options['quality'] = settings.get('quality', 85)
        if fmt == 'png':
            options['optimize'] = True
        image.save(destination, format={'jpg': 'JPEG'}.get(fmt, fmt.upper()), **options)
