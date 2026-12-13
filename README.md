# Chatvocate — IPC legal assistant

Chatvocate is a small React and Django REST app that searches the IPC text in the supplied PDF. SQLite stores the extracted sections, full chat history, and a full-text search index. Answers are composed only of verbatim text from one section in the PDF. A question about a specific topic returns matching source sentences; a punishment question returns only punishment sentences. Unsupported questions return exactly: `This information is not available in the provided PDF.` The app includes a source link back to the PDF page for each response.

## Requirements

- Python 3.10 or newer
- Node.js 20.19 or newer
- npm

## Run the full app on port 8000

Open a terminal in the project folder and install the backend packages:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Install the React packages:

```powershell
npm install
```

The included `data/chatvocate.sqlite3` already contains the index built from `data/ipc.pdf`. If you replace the source PDF, rebuild the search index with:

```powershell
python manage.py ingest_ipc
```

Apply Django's local database setup:

```powershell
python manage.py migrate
```

Run the frontend and backend on separate ports with this launcher:

```powershell
.\run_chatvocate_dev.bat
```

It opens Django on port 8000 and Vite on port 5173. Open `http://127.0.0.1:5173` and keep both terminals open. The frontend calls Django directly; it does not use Vite's HTTP proxy.

You can also run them manually in two terminals opened in the project root. Start Django in one:

```powershell
python manage.py runserver 127.0.0.1:8000
```

Start Vite in the other:

```powershell
npm run dev
```

The frontend uses `http://127.0.0.1:8000` for API requests during development. To serve the built frontend and API together on port 8000 instead, run `npm run dev:single`.

## API

- `GET /api/health/` — service status
- `GET /api/sections/?q=theft` — search section titles and numbers
- `GET /api/sections/302/` — read a section
- `GET /api/sessions/<session_id>/` — retrieve conversation history
- `DELETE /api/sessions/<session_id>/` — clear one conversation
- `POST /api/chat/` with `{"session_id":"...", "message":"..."}` — retrieve passages and answer

## Data and scope

- `data/ipc.pdf` is the reference document supplied for this project.
- `data/chatvocate.sqlite3` holds the extracted sections and browser chat sessions.
- `data/django.sqlite3` is Django's own SQLite database.
- Re-run `python manage.py ingest_ipc` if the PDF changes.
- The app reports only what it finds in the supplied document. It does not establish the current state of law and is not a substitute for advice from a qualified legal professional.
