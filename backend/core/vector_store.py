"""LangChain Chroma vector store for the supplied IPC PDF passages."""

import hashlib
import json
import logging
import re
from functools import lru_cache
from pathlib import Path


logger = logging.getLogger(__name__)
COLLECTION_NAME = "ipc_pdf_sections"
CHUNK_SIZE = 900
BATCH_SIZE = 32


def _data_dir():
    return Path(__file__).resolve().parents[2] / "data"


def _index_dir():
    return _data_dir() / "chroma"


def _state_path():
    return _index_dir() / "index-state.json"


def _langchain_embeddings():
    """Adapt Chroma's local default embedding model to LangChain's interface."""
    try:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
        from langchain_core.embeddings import Embeddings
    except ImportError as error:
        raise RuntimeError(
            "Install project dependencies with `python -m pip install -r requirements.txt`."
        ) from error

    class LocalChromaEmbeddings(Embeddings):
        def __init__(self):
            self.function = DefaultEmbeddingFunction()

        def embed_documents(self, texts):
            vectors = self.function(list(texts))
            return [vector.tolist() if hasattr(vector, "tolist") else list(vector) for vector in vectors]

        def embed_query(self, text):
            return self.embed_documents([text])[0]

    return LocalChromaEmbeddings()


@lru_cache(maxsize=1)
def _vector_store():
    try:
        from langchain_chroma import Chroma
    except ImportError as error:
        raise RuntimeError(
            "LangChain Chroma integration is not installed. Run `python -m pip install -r requirements.txt`."
        ) from error

    _index_dir().mkdir(parents=True, exist_ok=True)
    return Chroma(
        collection_name=COLLECTION_NAME,
        persist_directory=str(_index_dir()),
        embedding_function=_langchain_embeddings(),
        collection_metadata={"hnsw:space": "cosine"},
    )


def _chunks(section):
    text = f"Section {section['number']} — {section['title']}. {section['content']}"
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks = []
    current = ""
    for sentence in sentences:
        if current and len(current) + len(sentence) + 1 > CHUNK_SIZE:
            chunks.append(current)
            overlap = current[-180:].lstrip()
            current = f"{overlap} {sentence}" if overlap else sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks or [text]


def _records(sections):
    from langchain_core.documents import Document

    ids, documents = [], []
    for section in sections:
        for index, chunk in enumerate(_chunks(section)):
            ids.append(f"{section['number']}-{index}")
            documents.append(Document(
                page_content=chunk,
                metadata={
                    "section_number": str(section["number"]),
                    "section_title": str(section["title"]),
                    "chapter": str(section.get("chapter", "")),
                    "page": int(section.get("page", 1)),
                    "pdf_page": int(section.get("pdf_page", 1)),
                },
            ))
    return ids, documents


def _fingerprint(sections):
    digest = hashlib.sha256()
    for section in sections:
        for key in ("number", "title", "content", "chapter", "page", "pdf_page"):
            digest.update(str(section.get(key, "")).encode("utf-8"))
            digest.update(b"\0")
    return digest.hexdigest()


def _read_state():
    try:
        return json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_state(fingerprint, complete):
    _index_dir().mkdir(parents=True, exist_ok=True)
    _state_path().write_text(
        json.dumps({"fingerprint": fingerprint, "complete": complete}),
        encoding="utf-8",
    )


def _index_sections(sections, show_progress=False):
    store = _vector_store()
    ids, documents = _records(sections)
    fingerprint = _fingerprint(sections)
    state = _read_state()
    collection = store._collection

    if state.get("fingerprint") == fingerprint and state.get("complete") is True:
        if collection.count() == len(ids):
            return len(ids)

    if state.get("fingerprint") != fingerprint:
        store.reset_collection()
        collection = store._collection

    # Persist the fingerprint before indexing. If indexing is interrupted, a
    # subsequent run can safely continue from the records already stored.
    _write_state(fingerprint, complete=False)
    existing_ids = set(collection.get(include=["metadatas"]).get("ids", []))
    missing = [(doc_id, document) for doc_id, document in zip(ids, documents) if doc_id not in existing_ids]
    indexed = len(existing_ids.intersection(ids))

    for offset in range(0, len(missing), BATCH_SIZE):
        batch = missing[offset:offset + BATCH_SIZE]
        store.add_documents(
            documents=[document for _, document in batch],
            ids=[doc_id for doc_id, _ in batch],
        )
        indexed += len(batch)
        if show_progress:
            print(f"ChromaDB indexing: {indexed}/{len(ids)} passages", flush=True)

    # Remove any old extra rows left by a previous, incomplete schema.
    current_ids = set(collection.get(include=["metadatas"]).get("ids", []))
    stale_ids = list(current_ids.difference(ids))
    for offset in range(0, len(stale_ids), BATCH_SIZE):
        collection.delete(ids=stale_ids[offset:offset + BATCH_SIZE])

    _write_state(fingerprint, complete=True)
    logger.info("Indexed %s PDF passages in ChromaDB through LangChain.", len(ids))
    return len(ids)


def rebuild_vector_index(sections):
    """Build or resume the persistent LangChain-managed Chroma index."""
    _vector_store.cache_clear()
    return _index_sections(sections, show_progress=True)


def _ensure_indexed():
    store = _vector_store()
    state = _read_state()
    if state.get("complete") is True and store._collection.count():
        return

    from .database import connect

    with connect() as connection:
        rows = connection.execute(
            "SELECT number, title, content, chapter, page, pdf_page FROM sections ORDER BY id"
        ).fetchall()
    sections = [dict(row) for row in rows]
    if sections:
        _index_sections(sections)


def search_vector_sections(query, limit=4):
    """Retrieve PDF passages through LangChain's Chroma retriever."""
    from .database import get_section

    _ensure_indexed()
    store = _vector_store()
    if not store._collection.count():
        return []
    retriever = store.as_retriever(search_kwargs={"k": max(limit * 4, limit)})
    matches = retriever.invoke(query)
    seen, sections = set(), []
    for document in matches:
        number = document.metadata.get("section_number")
        if not number or number in seen:
            continue
        seen.add(number)
        section = get_section(number)
        if section:
            sections.append(section)
        if len(sections) >= limit:
            break
    return sections
