# Chatvocate

Chatvocate is a React and Django REST application that answers questions using only the supplied Indian Penal Code (IPC) PDF. It implements a lightweight retrieval-augmented generation (RAG) workflow: PDF passages are indexed in ChromaDB, relevant text is retrieved for each question, and an optional OpenAI large language model (LLM) selects relevant verbatim quotations from that text. SQLite stores the extracted sections, conversation history, and full-text search fallback; Python logic manages conversation context without a RAG framework. Answers stay limited to the requested section or topic, punishment questions return punishment text only, and each response can link to its PDF page. If the requested information is not present, the app returns exactly: `This information is not available in the provided PDF.`

## Technology

- **Frontend:** React and Vite
- **Backend:** Django REST Framework
- **Vector retrieval:** ChromaDB with a persistent local collection of passages extracted from the PDF
- **Relational storage:** SQLite for extracted sections, conversation history, and full-text search fallback
- **Conversation context:** Custom Python logic; no RAG framework is used
- **Optional language model:** OpenAI API for selecting relevant quotations from retrieved PDF text

## Retrieval and answer flow

1. The ingestion command extracts IPC sections from `data/ipc.pdf`, splits the text into passages, and indexes those passages in ChromaDB.
2. For a question about a topic, Chatvocate retrieves relevant passages from ChromaDB. An exact section-number request is looked up directly.
3. Python conversation logic uses recent messages to resolve follow-up questions, such as a request for the punishment for a section discussed earlier.
4. When an OpenAI API key is configured, the LLM may select relevant quotations from the locally matched PDF text. The application checks that each quotation is present in that text before returning it.
5. Without an API key, or if the LLM is unavailable, Chatvocate uses its local extractive answer logic. It does not need an LLM to search the document or answer from the indexed PDF.

Answers are restricted to the supplied PDF. The assistant focuses on the requested section or topic, and punishment questions return punishment text only. If the PDF does not contain the requested information, the response is exactly:

> This information is not available in the provided PDF.

## Requirements

- Python 3.10 or newer
- Node.js 20.19 or newer
- npm
- An OpenAI API key is optional. It enables LLM-assisted quotation selection; local retrieval and extractive answers work without one.

## Setup

Run these commands from the project root in PowerShell:

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm install
```

Apply Django's local database setup and build the document indexes:

```powershell
python manage.py migrate
python manage.py ingest_ipc
```

The ingestion command reads `data/ipc.pdf`, updates the SQLite section corpus, and builds the ChromaDB collection in `data/chroma`. ChromaDB's default local embedding model may be downloaded the first time the collection is built. If ingestion is skipped, Chatvocate can create the ChromaDB index from the included SQLite corpus when the first question is asked.

## OpenAI configuration

The project reads environment settings from a `.env` file in the project root. Copy `.env.example` to `.env` if needed, then add your key:

```env
CHATVOCATE_DB_PATH=data/chatvocate.sqlite3
OPENAI_API_KEY=your-api-key
OPENAI_MODEL=gpt-4o-mini
```

The key is optional. Keep `.env` private; it is excluded from version control. Restart Django after changing the file so the new settings are loaded.

## Run the application

### Frontend and backend on separate ports

Use the included launcher to open Django on port `8000` and Vite on port `5173`:

```powershell
.\run_chatvocate_dev.bat
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173) and leave both terminal windows running.

Alternatively, run the services in two terminals from the project root. Start Django in the first terminal:

```powershell
python manage.py runserver 127.0.0.1:8000
```

Start Vite in the second terminal:

```powershell
npm run dev
```

### Serve both through Django on port 8000

To build the frontend and serve it together with the API on port `8000`, run:

```powershell
npm run dev:single
```

## API endpoints

- `GET /api/health/` — check API status
- `GET /api/sections/?q=theft` — search section titles and numbers
- `GET /api/sections/302/` — retrieve a section from the indexed PDF
- `GET /api/sessions/<session_id>/` — retrieve conversation history
- `DELETE /api/sessions/<session_id>/` — clear a conversation
- `POST /api/chat/` — submit a question using `{"session_id":"...", "message":"..."}`

## Project data

- `data/ipc.pdf` — the reference document and sole source for answers
- `data/chroma/` — persistent ChromaDB vector index of PDF passages
- `data/chatvocate.sqlite3` — extracted sections, SQLite full-text search index, and chat history
- `data/django.sqlite3` — Django's SQLite database

Run `python manage.py ingest_ipc` again after replacing the source PDF.

## Scope

Chatvocate reports information found in the supplied PDF. It does not verify whether the document reflects current law and is not a substitute for advice from a qualified legal professional.
