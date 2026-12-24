import os
from pathlib import Path


class Config:
    MAX_FILE_SIZE = int(os.getenv('MAX_FILE_SIZE', 10 * 1024 * 1024))
    MAX_FILES_PER_BATCH = int(os.getenv('MAX_FILES_PER_BATCH', 50))
    MAX_BATCH_SIZE = int(os.getenv('MAX_BATCH_SIZE', 100 * 1024 * 1024))
    MAX_CONTENT_LENGTH = MAX_BATCH_SIZE + 1024 * 1024
    STORAGE_PATH = Path(os.getenv('STORAGE_PATH', 'storage'))
    CLEANUP_INTERVAL = int(os.getenv('CLEANUP_INTERVAL', 300))
    FILE_TTL = int(os.getenv('FILE_TTL', 3600))
    CONVERSION_TIMEOUT = int(os.getenv('CONVERSION_TIMEOUT', 120))
    MAX_JOBS = int(os.getenv('MAX_JOBS', 2))
    LIBREOFFICE_PATH = os.getenv('LIBREOFFICE_PATH', '').strip()
