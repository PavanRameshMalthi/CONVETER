import copy
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
from PIL import Image
from docx import Document

from . import formats
from .converters import images, office, pdf


def identifier():
    return uuid.uuid4().hex


class ConversionService:
    def __init__(self, config):
        self.config = config
        self.root = Path(config['STORAGE_PATH']).resolve()
        for name in ('uploads', 'jobs'):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        self.files, self.jobs, self.results = {}, {}, {}
        self.in_use = set()
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=config['MAX_JOBS'])
        self.stop = threading.Event()
        if config.get('START_CLEANUP', True):
            threading.Thread(target=self._cleanup_loop, daemon=True).start()

    def _cleanup_loop(self):
        while not self.stop.wait(self.config['CLEANUP_INTERVAL']):
            self.cleanup()

    def upload(self, upload):
        name = (upload.filename or '').replace('\\', '/').split('/')[-1]
        ext = formats.extension(name)
        group = formats.category(ext)
        if not group:
            raise ValueError('This file format is not supported.')
        fid = identifier()
        folder = self.root / 'uploads' / fid
        folder.mkdir()
        path = folder / ('source.' + ext)
        try:
            size = 0
            with path.open('wb') as stream:
                while chunk := upload.stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > self.config['MAX_FILE_SIZE']:
                        raise ValueError('File exceeds the size limit.')
                    stream.write(chunk)
            if not size:
                raise ValueError('The file is empty.')
            details = self.inspect(path, ext)
            record = dict(id=fid, name=name, ext=ext, category=group, size=size,
                          path=path, created=time.time(), details=details)
            with self.lock:
                self.files[fid] = record
            return self.public_file(record)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    @staticmethod
    def inspect(path, ext):
        if ext in formats.CATEGORIES['image']:
            with Image.open(path) as image:
                actual = image.format.lower()
                expected = {'jpg': 'jpeg'}.get(ext, ext)
                if actual != expected:
                    raise ValueError('The image format does not match its extension.')
                info = dict(width=image.width, height=image.height)
                image.verify()
                return info
        if ext == 'pdf':
            try:
                # Read the bounded upload first so failed opens do not retain a
                # Windows file handle that prevents removal of the upload.
                with pymupdf.open(stream=path.read_bytes(), filetype='pdf') as document:
                    if not document.is_pdf:
                        raise ValueError('Choose a valid PDF with at least one page.')
                    if document.needs_pass:
                        return dict(encrypted=True, needs_password=True)
                    if document.page_count < 1:
                        raise ValueError('Choose a valid PDF with at least one page.')
                    encrypted = bool((document.metadata or {}).get('encryption'))
                    return dict(pages=len(document), encrypted=encrypted, needs_password=False)
            except (pymupdf.FileDataError, pymupdf.EmptyFileError):
                raise ValueError('This PDF could not be read. Check that the file is complete and valid.') from None
        if ext == 'docx':
            Document(path)
        return {}

    @staticmethod
    def public_file(record):
        return {k: record[k] for k in ('id', 'name', 'ext', 'category', 'size', 'details')} | {
            'outputs': formats.outputs(record['ext'])}

    def remove(self, fid):
        with self.lock:
            if fid in self.in_use:
                return False
            record = self.files.pop(fid, None)
        if record:
            shutil.rmtree(record['path'].parent, ignore_errors=True)
            return True

    def start(self, ids, fmt, action, settings):
        if not isinstance(ids, list) or not ids or len(ids) > self.config['MAX_FILES_PER_BATCH'] or len(set(ids)) != len(ids):
            raise ValueError('Choose a valid list of files.')
        with self.lock:
            if any(fid not in self.files for fid in ids):
                raise ValueError('A selected file is no longer available.')
            if any(fid in self.in_use for fid in ids):
                raise ValueError('A selected file is already being processed. Upload it again for another job.')
            records = [self.files[fid] for fid in ids]
            if len({r['category'] for r in records}) != 1:
                raise ValueError('A batch must contain one file category.')
            if sum(r['size'] for r in records) > self.config['MAX_BATCH_SIZE']:
                raise ValueError('The batch exceeds the size limit.')
            if action == 'convert':
                if any(fmt not in formats.outputs(r['ext']) for r in records):
                    raise ValueError('This output format is unavailable for the selected files.')
            elif action in formats.IMAGE_ACTIONS:
                if records[0]['category'] != 'image':
                    raise ValueError('Select images for this tool.')
                if action == 'resize_image' and not any(settings.get(k) for k in ('width', 'height', 'percent')):
                    raise ValueError('Enter a width, height or percentage to resize.')
                if action == 'rotate_image' and settings.get('rotate') not in (90, 180, 270):
                    raise ValueError('Choose a rotation of 90, 180 or 270 degrees.')
                if action == 'quality_image' and any(r['ext'] == 'png' for r in records):
                    raise ValueError('Quality adjustment is available for JPG and WEBP images.')
            elif action in formats.PDF_ACTIONS:
                if records[0]['category'] != 'pdf' or (action != 'merge' and len(records) != 1):
                    raise ValueError('Select PDF files for this tool.')
                if action == 'merge' and len(records) < 2:
                    raise ValueError('Select at least two PDFs to merge.')
                if action == 'rotate' and settings.get('rotate') not in (90, 180, 270):
                    raise ValueError('Choose a rotation of 90, 180 or 270 degrees.')
                if action in ('lock', 'unlock') and not settings.get('password'):
                    raise ValueError('Enter a password.')
                if action == 'lock':
                    if 'confirm_password' in settings and settings['confirm_password'] != settings['password']:
                        raise ValueError('Passwords do not match.')
                    if len(settings['password']) > 40:
                        raise ValueError('Password must be 40 characters or fewer.')
            else:
                raise ValueError('Unknown conversion tool.')
            run_settings = {k: v for k, v in settings.items() if k != 'confirm_password'}
            job_id = identifier()
            folder = self.root / 'jobs' / job_id
            folder.mkdir()
            event = threading.Event()
            job = dict(id=job_id, status='waiting', created=time.time(), cancel=event,
                       items=[dict(name=r['name'], status='waiting', results=[]) for r in records])
            self.jobs[job_id] = job
            self.in_use.update(ids)
            try:
                self.pool.submit(self._run, job_id, records, fmt, action, run_settings, folder, event)
            except RuntimeError:
                self.in_use.difference_update(ids)
                self.jobs.pop(job_id, None)
                shutil.rmtree(folder, ignore_errors=True)
                raise ValueError('The conversion service is unavailable. Please try again.') from None
        return job_id

    def _run(self, jid, records, fmt, action, settings, folder, event):
        try:
            with self.lock:
                job = self.jobs[jid]
                job['status'] = 'processing'
            for index, record in enumerate(records):
                item = job['items'][index]
                if event.is_set():
                    with self.lock:
                        item['status'] = 'cancelled'
                    continue
                with self.lock:
                    item['status'] = 'processing'
                item_folder = folder / str(index)
                try:
                    item_folder.mkdir()
                    source = record['path']
                    if action in formats.IMAGE_ACTIONS:
                        edit = {}
                        if action == 'resize_image':
                            edit = {k: settings[k] for k in ('width', 'height', 'percent', 'aspect') if k in settings}
                        elif action == 'rotate_image':
                            if settings.get('rotate') not in (90, 180, 270):
                                raise ValueError('Choose a rotation of 90, 180 or 270 degrees.')
                            edit = {'rotate': settings['rotate']}
                        else:
                            edit = {'quality': settings.get('quality', 60 if action == 'compress_image' else 85)}
                        path = item_folder / (identifier() + '.' + record['ext'])
                        images.convert(source, path, record['ext'], edit)
                        paths = [path]
                    elif action != 'convert':
                        paths = pdf.manage([r['path'] for r in records] if action == 'merge' else [source],
                                           item_folder, action, settings)
                    elif record['category'] == 'image':
                        path = item_folder / (identifier() + '.' + fmt)
                        images.convert(source, path, fmt, {'background': settings['background']})
                        paths = [path]
                    elif record['category'] == 'pdf':
                        paths = pdf.render(source, item_folder, fmt, identifier())
                    elif record['category'] == 'document':
                        path = item_folder / (identifier() + '.' + fmt)
                        office.document_convert(source, path, record['ext'], fmt, self.config, event.is_set)
                        paths = [path]
                    else:
                        path = item_folder / (identifier() + '.' + fmt)
                        office.office_convert(source, path, fmt, self.config, event.is_set)
                        paths = [path]
                    if event.is_set():
                        for path in paths:
                            path.unlink(missing_ok=True)
                        raise ValueError('Conversion cancelled.')
                    results = []
                    pending_results = {}
                    with self.lock:
                        for n, path in enumerate(paths):
                            rid = identifier()
                            stem = Path(record['name']).stem
                            suffix = f'-{n + 1}' if len(paths) > 1 else ''
                            if action == 'merge':
                                name = 'merged.pdf'
                            elif action == 'split':
                                name = f'{stem}-part-{n + 1}.pdf'
                            elif action in ('extract', 'rearrange', 'rotate', 'compress', 'lock', 'unlock'):
                                name = f'{stem}-{action}.pdf'
                            else:
                                name = f'{stem}{suffix}.{path.suffix.lstrip(".")}'
                            result = dict(id=rid, name=name, size=path.stat().st_size, path=path,
                                          created=time.time(), job=jid)
                            pending_results[rid] = result
                            results.append({k: result[k] for k in ('id', 'name', 'size')})
                        self.results.update(pending_results)
                        item.update(status='completed', results=results)
                except Exception as exc:
                    shutil.rmtree(item_folder, ignore_errors=True)
                    with self.lock:
                        message = str(exc) if isinstance(exc, ValueError) else 'The file could not be converted. Check the format and try again.'
                        item.update(status='cancelled' if event.is_set() else 'failed', error=message)
                if action == 'merge':
                    with self.lock:
                        for extra in job['items'][1:]:
                            extra['status'] = item['status']
                            if item.get('error'):
                                extra['error'] = item['error']
                    break
            with self.lock:
                job['status'] = 'cancelled' if event.is_set() else ('failed' if all(i['status'] == 'failed' for i in job['items']) else 'completed')
                for record in records:
                    self.in_use.discard(record['id'])
                    self.remove(record['id'])
        finally:
            with self.lock:
                self.in_use.difference_update(record['id'] for record in records)
            settings.pop('password', None)
            settings.pop('confirm_password', None)

    def status(self, jid):
        with self.lock:
            job = self.jobs.get(jid)
            if not job:
                return None
            items = copy.deepcopy(job['items'])
            done = sum(i['status'] in ('completed', 'failed', 'cancelled') for i in items)
            return dict(id=jid, status=job['status'], items=items, progress=round(100 * done / len(items)))

    def cancel(self, jid):
        with self.lock:
            job = self.jobs.get(jid)
            if not job or job['status'] not in ('waiting', 'processing'):
                return False
            job['cancel'].set()
            return True

    def cleanup(self):
        cutoff = time.time() - self.config['FILE_TTL']
        with self.lock:
            active = {jid for jid, job in self.jobs.items() if job['status'] in ('waiting', 'processing')}
            if active:
                return
            for fid, record in list(self.files.items()):
                if record['created'] < cutoff:
                    self.remove(fid)
            for rid, record in list(self.results.items()):
                if record['created'] < cutoff:
                    record['path'].unlink(missing_ok=True)
                    del self.results[rid]
            for jid, job in list(self.jobs.items()):
                if job['created'] < cutoff:
                    shutil.rmtree(self.root / 'jobs' / jid, ignore_errors=True)
                    del self.jobs[jid]
            # Remove abandoned directories left by a previous process.
            for group in ('uploads', 'jobs'):
                for folder in (self.root / group).iterdir():
                    if folder.is_dir() and folder.stat().st_mtime < cutoff and folder.name not in self.files and folder.name not in self.jobs:
                        shutil.rmtree(folder, ignore_errors=True)
