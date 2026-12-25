# ConvertHub

ConvertHub is a single-page file conversion and editing workspace built with Flask, HTML, CSS and vanilla JavaScript. It supports batch uploads, per-file downloads, previews and background jobs.

## Supported conversions

| Input | Output |
| --- | --- |
| PNG | JPG, WEBP, PDF |
| JPG / JPEG | PNG, WEBP, PDF |
| WEBP | PNG, JPG |
| PDF | JPG, PNG |
| DOCX | PDF |
| DOC | PDF, DOCX |
| TXT | PDF |
| PPTX, PPT | PDF |

PDF image conversion produces one downloadable image per page. JPG and PDF outputs flatten transparent images onto the selected background. Image dimensions are retained during conversion.

Word and presentation conversions use LibreOffice. TXT to PDF runs locally. Office layout can vary between formats.

## Editing tools

Image tools resize by dimensions or percentage, rotate by 90, 180 or 270 degrees, optimize file size and adjust JPG or WEBP quality. PNG optimization is lossless. Compression results show the actual size change.

PDF tools merge files in the selected order, split by page ranges, extract pages, rearrange pages, rotate selected or all pages, optimize content streams at three compression levels, lock PDFs with AES-256 passwords, and unlock password-protected PDFs using the correct password. Page numbers start at one. Split ranges use semicolons, for example 1-3;4-6.

## Installation

Use Python 3.12 or newer. From the project directory on Windows PowerShell

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
~~~

On Linux

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
~~~

Open http://127.0.0.1:5000.

### LibreOffice

Install LibreOffice Writer and Impress for office conversions. On Debian or Ubuntu

~~~bash
sudo apt-get update
sudo apt-get install libreoffice-writer libreoffice-impress
~~~

On Windows, install LibreOffice from its official distribution. Standard Windows, Linux and macOS installation locations are detected automatically, followed by the system PATH. To select a specific installation, set its executable location before starting ConvertHub

~~~powershell
$env:LIBREOFFICE_PATH = "C:\Program Files\LibreOffice\program\soffice.exe"
.\.venv\Scripts\python.exe app.py
~~~

## Configuration

Set environment variables before starting the app. The defaults are listed in .env.example. The application does not automatically load a .env file.

| Variable | Default | Meaning |
| --- | --- | --- |
| MAX_FILE_SIZE | 10485760 | Maximum bytes per file |
| MAX_FILES_PER_BATCH | 50 | Maximum files per job |
| MAX_BATCH_SIZE | 104857600 | Maximum total bytes per batch |
| STORAGE_PATH | storage | Temporary working directory |
| CLEANUP_INTERVAL | 300 | Cleanup interval in seconds |
| FILE_TTL | 3600 | Retention period in seconds |
| CONVERSION_TIMEOUT | 120 | LibreOffice process timeout in seconds |
| MAX_JOBS | 2 | Concurrent background jobs |
| LIBREOFFICE_PATH | Empty (automatic detection) | Optional LibreOffice executable path or command |

## Application behavior

The backend catalog supplies the conversion choices to the interface. A batch must contain files from one input category and share the selected output format. Editing preserves each image's format. PDF tools other than merging operate on one file at a time.

Progress reflects completed files. Cancellation stops between files and can stop a running LibreOffice process. An image or PDF operation already in progress finishes before its output is discarded.

Uploads are removed after the job finishes. Downloaded results are removed after the response is streamed. Scheduled cleanup removes abandoned temporary files after the retention period.

## API

| Method | Route | Purpose |
| --- | --- | --- |
| GET | /api/health | Service status, limits and LibreOffice availability |
| GET | /api/catalog | Supported conversions and editing actions |
| POST | /api/upload | Multipart upload with repeated files fields |
| DELETE | /api/files/{id} | Remove an upload |
| POST | /api/jobs | Start a job using files, format, action and settings |
| GET | /api/jobs/{id} | Job and individual file status |
| POST | /api/jobs/{id}/cancel | Request cancellation |
| GET | /api/preview/{id} | Preview an upload or result |
| GET | /api/download/{id} | Download a result |

The default action is convert. Image actions are resize_image, compress_image, rotate_image and quality_image. PDF actions are merge, split, extract, rearrange, rotate, compress, lock and unlock.

## Tests

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
~~~

~~~bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
~~~

Tests generate their own files and open converted outputs with the corresponding readers. Office integration tests are skipped when LibreOffice is unavailable.

## Container deployment

~~~bash
docker compose -f deployment/docker-compose.yml up --build -d
docker compose -f deployment/docker-compose.yml logs -f
~~~

Open http://127.0.0.1:5000. Stop the service with

~~~bash
docker compose -f deployment/docker-compose.yml down
~~~

The container includes LibreOffice Writer and Impress and runs Gunicorn with one worker and multiple threads. Compose uses a named volume for temporary storage. The job registry is in memory, so multiple workers or replicas require a shared job system. Set LIBREOFFICE_PATH in the container environment only if the container uses a nonstandard installation path.

The application is intended for local evaluation. A public deployment requires a separate assessment of the requested cybersecurity controls. Container builds and hosted deployment have not been verified in this workspace.

## Project layout

~~~text
app.py                    Flask entry point
config.py                 Environment settings
backend/formats.py        Conversion catalog
backend/routes.py         API endpoints
backend/service.py        Jobs and temporary files
backend/converters/       Image, PDF and office engines
frontend/                 Single-page interface and PDF.js
tests/                    Generated-file tests
deployment/               Container configuration
~~~
