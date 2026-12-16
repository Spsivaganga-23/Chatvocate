# Chatvocate — IPC PDF Legal Assistant

An Indian Penal Code (IPC) information assistant built with React, Django REST Framework, LangChain, and ChromaDB. Chatvocate retrieves relevant passages from the supplied PDF and uses an OpenAI language model to select relevant quotations from those passages. An OpenAI API key is required to use the chat endpoint.

## Overview

Chatvocate helps users find information in the IPC PDF through a conversational interface. Its retrieval-augmented generation (RAG) pipeline uses LangChain to connect a ChromaDB retriever with an OpenAI model. Answers are limited to the supplied document: selected model quotations are checked against the retrieved PDF text. The chat endpoint uses a configured API key for model selection. If OpenAI rejects the key, Chatvocate returns a clearly labeled local PDF-text answer instead; other OpenAI service failures are reported.

## Features

- **PDF-grounded legal Q&A:** Search for an IPC section, term, or topic using the supplied PDF.
- **LangChain RAG pipeline:** Uses LangChain's Chroma retriever and prompt/model chain.
- **Passage indexing:** Extracts sections from the PDF and splits them into overlapping text passages.
- **Vector search:** Stores passage embeddings in a persistent local ChromaDB collection.
- **LLM-powered responses:** Requires an OpenAI API key and uses the configured chat model to select source quotations.
- **Source-limited answers:** Returns text from the relevant section and provides a link to the PDF page.
- **Section-focused responses:** Keeps answers focused on the requested section or topic; punishment questions return punishment text only.
- **Conversation context:** Custom Python logic uses recent messages to resolve follow-up questions.
- **Local storage:** SQLite stores extracted sections, chat history, and a full-text search fallback.
- **Exact unavailable response:** Returns `This information is not available in the provided PDF.` when the document does not support an answer.

## Technology stack

### Frontend

- React
- Vite
- JavaScript
- CSS

### Backend

- Python
- Django
- Django REST Framework
- pypdf for PDF text extraction

### RAG and AI

- LangChain for retrieval and model-chain orchestration
- ChromaDB with the LangChain Chroma integration for local vector search
- ChromaDB's local `all-MiniLM-L6-v2` embedding function
- LangChain OpenAI integration (`ChatOpenAI`) for LLM quotation selection
- `gpt-4o-mini` as the default model; configurable with `OPENAI_MODEL`

### Storage

- SQLite for extracted sections, conversation history, and full-text search
- ChromaDB for the persistent vector index

OpenAI embeddings are not used. The local ChromaDB embedding model creates vectors; the required OpenAI API key is used by the chat model to select quotations from retrieved PDF text.

## RAG pipeline

1. **PDF loading and extraction:** pypdf reads `data/ipc.pdf`; Python code extracts numbered IPC sections and their page references.
2. **Text chunking:** Each section is divided into sentence-aware passages of about 900 characters, with overlap between adjacent passages.
3. **Embedding and indexing:** ChromaDB's local MiniLM embedding function encodes passages and stores them in `data/chroma`.
4. **Question retrieval:** LangChain's Chroma retriever searches for relevant passages. Requests for an exact section number use a direct section lookup.
5. **Conversation context:** Custom Python logic uses recent chat messages to resolve follow-up requests, such as asking for a punishment after discussing a section.
6. **Answer selection:** A LangChain prompt/model chain asks the OpenAI model to select exact quotations from the locally selected PDF text. The application validates each quotation against that text before returning it.
7. **Response and sources:** The response includes the section and PDF page when available. If the PDF does not support the answer, the app returns the exact unavailable response. If OpenAI rejects the API key, the app labels and returns the locally matched PDF text without model selection; other OpenAI service failures return a service error.

The LLM is not allowed to add unsupported explanations or external facts. If the PDF does not provide the requested information, the app returns the exact unavailable response shown above.

## Project structure

```text
chatvocate/
├── backend/
│   ├── config/
│   │   ├── settings.py
│   │   ├── urls.py
│   │   └── wsgi.py
│   ├── core/
│   │   ├── management/commands/ingest_ipc.py
│   │   ├── assistant.py
│   │   ├── database.py
│   │   ├── middleware.py
│   │   ├── serializers.py
│   │   ├── vector_store.py
│   │   ├── views.py
│   │   └── urls.py
│   └── static/app/              # Built frontend assets
├── data/
│   ├── ipc.pdf
│   ├── chatvocate.sqlite3
│   └── django.sqlite3
├── frontend/
│   ├── src/
│   │   ├── main.jsx
│   │   └── styles.css
│   └── index.html
├── scripts/
│   ├── ingest_ipc.py
│   └── start-dev.mjs
├── .env.example
├── manage.py
├── package.json
├── requirements.txt
├── run_chatvocate_dev.bat
└── README.md
```

The ChromaDB index is generated locally in `data/chroma/` when the PDF is ingested.

## Installation and setup

### Prerequisites

- Python 3.10 or newer
- Node.js 20.19 or newer
- npm
- An OpenAI API key (required for chat)

### 1. Install dependencies

Run from the project root in PowerShell:

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm install
```

Use `python -m pip` to install Python packages into the active virtual environment.

### 2. Configure environment variables

The backend reads `.env` from the project root. Copy `.env.example` to `.env` and set your OpenAI API key before starting Django:

```env
CHATVOCATE_DB_PATH=data/chatvocate.sqlite3
OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=gpt-4o-mini
```

The key is required for chat. Keep `.env` private and do not commit real credentials. Restart Django after changing the key.

For frontend development, make sure `frontend/.env.development` contains:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
```

### 3. Prepare the database and index the PDF

```powershell
python manage.py migrate
python manage.py ingest_ipc
```

The ingestion command updates the SQLite section corpus and builds the ChromaDB vector index from `data/ipc.pdf`. The first indexing run may take a few minutes while the local embedding model processes the passages. Indexing is batched and can resume if interrupted. Re-run the command whenever you replace the PDF.

### 4. Start the application

#### Run frontend and backend separately

The launcher opens Django on port `8000` and Vite on port `5173`:

```powershell
.\run_chatvocate_dev.bat
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173) and leave both terminal windows running.

You can also start the services manually in two terminals from the project root.

Backend:

```powershell
python manage.py runserver 127.0.0.1:8000
```

Frontend:

```powershell
npm run dev
```

#### Serve the built frontend and backend on port 8000

```powershell
npm run dev:single
```

This builds the React frontend and serves it with Django at [http://127.0.0.1:8000](http://127.0.0.1:8000).

## API usage

### Chat endpoint

`POST /api/chat/`

Request body:

```json
{
  "session_id": "unique-session-id",
  "message": "What does the supplied PDF say about Section 302?"
}
```

The response includes the session ID and assistant message, with source section and PDF page metadata when a matching passage is available.

### Other endpoints

- `GET /api/health/` — check backend status
- `GET /api/sections/?q=theft` — search section titles and numbers
- `GET /api/sections/302/` — retrieve a section from the indexed PDF
- `GET /api/sessions/<session_id>/` — retrieve conversation history
- `DELETE /api/sessions/<session_id>/` — clear a conversation

## Environment variables

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Required OpenAI API key for chat |
| `OPENAI_MODEL` | OpenAI chat model; defaults to `gpt-4o-mini` |
| `CHATVOCATE_DB_PATH` | Optional path override for the SQLite corpus database |
| `VITE_API_BASE_URL` | Django API base URL for the Vite frontend; set in `frontend/.env.development` |

## Disclaimer

Chatvocate is an educational document-search project. It reports information from the supplied PDF, does not verify whether that document reflects current law, and is not a substitute for advice from a qualified legal professional.

## Possible future enhancements

- Evaluate retrieval quality against a larger set of IPC questions.
- Add automated ingestion for additional user-provided legal documents.
- Prepare deployment instructions for a production environment.
