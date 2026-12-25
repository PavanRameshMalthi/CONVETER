import mimetypes

from flask import Blueprint, Response, current_app, jsonify, request, send_file
from . import formats
from .converters.office import find_libreoffice

api = Blueprint('api', __name__, url_prefix='/api')


def service():
    return current_app.extensions['conversion']


def error(message, status=400):
    return jsonify(error=message), status


@api.get('/health')
def health():
    config = current_app.config
    return jsonify(status='ok', office=bool(find_libreoffice(config)),
                   limits=dict(file=config['MAX_FILE_SIZE'], batch=config['MAX_BATCH_SIZE'],
                               count=config['MAX_FILES_PER_BATCH']))


@api.get('/catalog')
def catalog():
    return jsonify(formats.catalog())


@api.post('/upload')
def upload():
    uploads = request.files.getlist('files')
    if not uploads or len(uploads) > current_app.config['MAX_FILES_PER_BATCH']:
        return error('Choose between 1 and 50 files.')
    records = []
    try:
        for item in uploads:
            records.append(service().upload(item))
        if len({r['category'] for r in records}) > 1:
            raise ValueError('Choose files from one category at a time.')
        if sum(r['size'] for r in records) > current_app.config['MAX_BATCH_SIZE']:
            raise ValueError('The batch exceeds the size limit.')
    except Exception as exc:
        for record in records:
            service().remove(record['id'])
        return error(str(exc) if isinstance(exc, ValueError) else 'A file could not be read. Check its format and try again.')
    return jsonify(files=records), 201


@api.delete('/files/<fid>')
def remove_file(fid):
    if not service().remove(fid):
        return error('This file is currently being processed.', 409)
    return jsonify(ok=True)


def parse_settings(raw):
    if not isinstance(raw, dict):
        raise ValueError('Invalid settings.')
    settings = {}
    for key, minimum, maximum in [('width', 1, 20000), ('height', 1, 20000),
                                   ('percent', 1, 500), ('quality', 1, 100)]:
        if raw.get(key) not in (None, ''):
            value = int(raw[key])
            if not minimum <= value <= maximum:
                raise ValueError('A setting is outside its supported range.')
            settings[key] = value
    for key in ('aspect',):
        if key in raw:
            settings[key] = bool(raw[key])
    if raw.get('rotate', 0) not in (0, 90, 180, 270):
        raise ValueError('Choose a supported rotation.')
    settings['rotate'] = raw.get('rotate', 0)
    color = raw.get('background', '#ffffff')
    if not isinstance(color, str) or len(color) != 7 or color[0] != '#' or any(c not in '0123456789abcdefABCDEF' for c in color[1:]):
        raise ValueError('Choose a valid background color.')
    settings['background'] = color
    if raw.get('level', 'medium') not in ('low', 'medium', 'high'):
        raise ValueError('Choose a supported compression level.')
    settings['level'] = raw.get('level', 'medium')
    for key in ('pages', 'ranges'):
        settings[key] = str(raw.get(key, ''))[:2000]
    for key in ('password', 'confirm_password'):
        if key in raw and raw[key] is not None:
            if not isinstance(raw[key], str):
                raise ValueError('Invalid password format.')
            if len(raw[key]) > 256:
                raise ValueError('Password is too long.')
            settings[key] = raw[key]
    return settings


@api.post('/jobs')
def start_job():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error('Provide conversion options.')
    try:
        jid = service().start(data.get('files'), data.get('format'), data.get('action', 'convert'),
                              parse_settings(data.get('settings', {})))
    except OSError:
        current_app.logger.exception('Could not prepare conversion workspace')
        return error('The conversion workspace is temporarily unavailable. Please try again.', 503)
    except (ValueError, TypeError, KeyError) as exc:
        return error(str(exc) if isinstance(exc, ValueError) else 'Invalid conversion options.')
    return jsonify(id=jid), 202


@api.get('/jobs/<jid>')
def job_status(jid):
    result = service().status(jid)
    return jsonify(result) if result else error('Job not found.', 404)


@api.post('/jobs/<jid>/cancel')
def cancel(jid):
    return jsonify(ok=True) if service().cancel(jid) else error('Job is no longer running.', 409)


def find_record(fid):
    instance = service()
    with instance.lock:
        return instance.results.get(fid) or instance.files.get(fid)


@api.get('/preview/<fid>')
def preview(fid):
    record = find_record(fid)
    if not record or not record['path'].exists():
        return error('File is no longer available.', 404)
    return send_file(record['path'], mimetype=mimetypes.guess_type(record['name'])[0] or 'application/octet-stream',
                     download_name=record['name'], conditional=True)


@api.get('/download/<fid>')
def download(fid):
    instance = service()
    with instance.lock:
        record = instance.results.get(fid)
    if not record or not record['path'].exists():
        return error('Download is no longer available.', 404)

    def stream():
        try:
            with record['path'].open('rb') as file:
                while chunk := file.read(1024 * 1024):
                    yield chunk
        finally:
            with instance.lock:
                instance.results.pop(fid, None)
                record['path'].unlink(missing_ok=True)

    from urllib.parse import quote
    response = Response(stream(), mimetype='application/octet-stream')
    response.headers['Content-Disposition'] = "attachment; filename*=UTF-8''" + quote(record['name'])
    response.headers['Content-Length'] = str(record['size'])
    return response
