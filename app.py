from pathlib import Path

from flask import Flask, jsonify, send_from_directory

from backend.routes import api
from backend.service import ConversionService
from config import Config


def create_app(overrides=None):
    frontend = Path(__file__).parent / 'frontend'
    app = Flask(__name__, static_folder=str(frontend), static_url_path='/assets')
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)
    app.extensions['conversion'] = ConversionService(app.config)
    app.register_blueprint(api)

    @app.get('/')
    def index():
        return send_from_directory(frontend, 'index.html')

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(error='The upload exceeds the batch size limit.'), 413

    return app


if __name__ == '__main__':
    create_app().run(host='127.0.0.1', port=5000, debug=False)
