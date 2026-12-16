"""Local ChromaDB index for passages extracted from the supplied IPC PDF."""

import logging
import re
from functools import lru_cache
from pathlib import Path


logger = logging.getLogger(__name__)
COLLECTION_NAME = "ipc_pdf_sections"
CHUNK_SIZE = 900


def _data_dir():
    return Path(__file__).resolve().parents[2] / "data"


@lru_cache(maxsize=1)
def _collection():
    try:
        import chromadb
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
    except ImportError as error:
        raise RuntimeError(
            "ChromaDB is not installed. Run `python -m pip install -r requirements.txt`."
        ) from error

    client = chromadb.PersistentClient(path=str(_data_dir() / "chroma"))
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
        embedding_function=DefaultEmbeddingFunction(),
    )


def _chunks(section):
    text = f"Section {section['number']} — {section['title']}. {section['content']}"
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks = []
    current = ""
    for sentence in sentences:
        if current and len(current) + len(sentence) + 1 > CHUNK_SIZE:
            chunks.append(current)
            # Keep a short overlap so a boundary does not separate a clause
            # from the context that makes it meaningful.
            overlap = current[-180:].lstrip()
            current = f"{overlap} {sentence}" if overlap else sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks or [text]


def _records(sections):
    ids, documents, metadatas = [], [], []
    for section in sections:
        for index, chunk in enumerate(_chunks(section)):
            ids.append(f"{section['number']}-{index}")
            documents.append(chunk)
            metadatas.append({
                "section_number": str(section["number"]),
                "section_title": str(section["title"]),
                "chapter": str(section.get("chapter", "")),
                "page": int(section.get("page", 1)),
                "pdf_page": int(section.get("pdf_page", 1)),
            })
    return ids, documents, metadatas


def rebuild_vector_index(sections):
    """Replace the persistent collection with chunks from the supplied PDF."""
    import chromadb

    client = chromadb.PersistentClient(path=str(_data_dir() / "chroma"))
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        # Chroma raises its version-specific not-found exception on the
        # first index build.
        pass
    collection = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
        embedding_function=_collection_embedding_function(),
    )
    ids, documents, metadatas = _records(sections)
    if documents:
        collection.add(ids=ids, documents=documents, metadatas=metadatas)
    _collection.cache_clear()
    logger.info("Indexed %s PDF passages in ChromaDB.", len(documents))
    return len(documents)


def _collection_embedding_function():
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

    return DefaultEmbeddingFunction()


def _ensure_indexed(collection):
    if collection.count():
        return
    # Supports a first run with the already-ingested SQLite corpus. The next
    # explicit PDF ingestion rebuilds this collection from the new source.
    from .database import connect

    with connect() as connection:
        rows = connection.execute(
            "SELECT number, title, content, chapter, page, pdf_page FROM sections ORDER BY id"
        ).fetchall()
    sections = [dict(row) for row in rows]
    if sections:
        ids, documents, metadatas = _records(sections)
        collection.add(ids=ids, documents=documents, metadatas=metadatas)


def search_vector_sections(query, limit=4):
    """Return full SQLite source sections ranked by Chroma passage similarity."""
    from .database import get_section

    collection = _collection()
    _ensure_indexed(collection)
    count = collection.count()
    if not count:
        return []

    result = collection.query(
        query_texts=[query],
        n_results=min(max(limit * 4, limit), count),
        include=["metadatas", "distances"],
    )
    matches = (result.get("metadatas") or [[]])[0]
    seen, sections = set(), []
    for metadata in matches:
        number = metadata.get("section_number") if metadata else None
        if not number or number in seen:
            continue
        seen.add(number)
        section = get_section(number)
        if section:
            sections.append(section)
        if len(sections) >= limit:
            break
    return sections
