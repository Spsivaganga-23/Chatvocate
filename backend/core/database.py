"""SQLite corpus and conversation storage for Chatvocate."""

import os
import re
import sqlite3
import logging
from pathlib import Path


SECTION_HEADING = re.compile(
    r"^\s*(?:\d+\[)?(?P<number>\d{1,3}[A-Za-z]?)(?=\.|\s|[\ufffd\u2013\u2014])\.?\s*(?P<title>.*)$"
)
CHAPTER_HEADING = re.compile(r"^\s*(CHAPTER\s+[IVXLCDM]+[A-Z]?)\s*$", re.IGNORECASE)


def database_path():
    configured = os.environ.get("CHATVOCATE_DB_PATH")
    base_dir = Path(__file__).resolve().parents[2]
    path = Path(configured) if configured else base_dir / "data" / "chatvocate.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect():
    connection = sqlite3.connect(database_path(), timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    with connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS sections (
                id INTEGER PRIMARY KEY,
                number TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                chapter TEXT NOT NULL DEFAULT '',
                page INTEGER NOT NULL DEFAULT 1,
                pdf_page INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                sources_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS messages_session_id_id
                ON messages(session_id, id);
            """
        )
        try:
            connection.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS sections_fts "
                "USING fts5(title, number, content, tokenize='unicode61 remove_diacritics 2')"
            )
        except sqlite3.OperationalError:
            # A LIKE-based fallback below keeps the app usable if FTS5 is absent.
            pass


def _clean_text(value):
    value = value.replace("\x00", "")
    # pypdf can expose a few embedded CFF punctuation glyphs as U+FFFD.
    value = re.sub(r"(?<=\.)\ufffd(?=[A-Z])", " — ", value)
    value = value.replace("\ufffd", '"')
    return value.strip()


def _section_sort_key(number):
    match = re.fullmatch(r"(\d+)([A-Z]?)", number.upper())
    return (int(match.group(1)), match.group(2)) if match else (9999, "")


def _extract_sections(pdf_path):
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise RuntimeError("Install the Python dependencies with `pip install -r requirements.txt`.") from error

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    reader = PdfReader(str(pdf_path))
    parsed = {}
    current = None
    chapter = "Introduction"

    def save_current():
        if not current:
            return
        body = "\n".join(current["lines"])
        body = re.sub(r"(?<=[A-Za-z])-\s*\n\s*(?=[a-z])", "", body)
        body = re.sub(r"\s*\n\s*", " ", body)
        body = re.sub(r"\s+", " ", _clean_text(body)).strip()
        title = re.sub(r"\s+", " ", _clean_text(current["title"])).strip(" .-—")
        if title and current["number"] not in parsed:
            parsed[current["number"]] = {
                "number": current["number"],
                "title": title,
                "content": body,
                "chapter": current["chapter"],
                "page": max(1, current["pdf_page"] - 14),
                "pdf_page": current["pdf_page"],
            }

    # The first fourteen PDF pages are the printed table of contents. The Act
    # text begins at PDF page 15 (printed page 1).
    for pdf_page, page in enumerate(reader.pages[14:], start=15):
        page_text = page.extract_text() or ""
        lines = page_text.splitlines()
        line_index = 0
        while line_index < len(lines):
            raw_line = lines[line_index]
            line = raw_line.strip()
            chapter_match = CHAPTER_HEADING.match(line)
            if chapter_match:
                chapter = chapter_match.group(1).title()

            heading = SECTION_HEADING.match(line)
            if heading:
                number = heading.group("number").upper()
                tail = heading.group("title")
                # The body text marks a real section heading with an em dash
                # glyph. Some long titles wrap onto the next extracted line,
                # so look ahead a little before classifying a numbered line.
                body_boundary = re.search(r"\.\s*[\ufffd\u2013\u2014]", tail)
                repealed_entry = bool(re.match(r"\s*\[", tail)) and bool(
                    re.search(r"\b(?:omitted|repealed)\b|\brep\.", tail, re.IGNORECASE)
                )
                marker_line = line_index
                if not body_boundary and not repealed_entry:
                    for lookahead in range(line_index + 1, min(line_index + 4, len(lines))):
                        candidate = lines[lookahead].strip()
                        if CHAPTER_HEADING.match(candidate) or SECTION_HEADING.match(candidate):
                            break
                        future_boundary = re.search(r"\.\s*[\ufffd\u2013\u2014]", candidate)
                        if future_boundary:
                            marker_line = lookahead
                            body_boundary = future_boundary
                            break

                is_plausible_number = 1 <= int(re.match(r"\d+", number).group(0)) <= 600
                has_bad_suffix = bool(re.fullmatch(r"[1-9][A-Z]", number))
                if is_plausible_number and not has_bad_suffix and (body_boundary or repealed_entry):
                    save_current()
                    if body_boundary:
                        heading_text = " ".join(
                            [tail] + [lines[index].strip() for index in range(line_index + 1, marker_line + 1)]
                        )
                        # When the marker was already on this line, don't add it twice.
                        if marker_line == line_index:
                            heading_text = tail
                        boundary = re.search(r"\.\s*[\ufffd\u2013\u2014]", heading_text)
                        title = heading_text[: boundary.start() + 1]
                        first_body_line = heading_text[boundary.end() :]
                    else:
                        title = tail
                        first_body_line = ""
                    current = {
                        "number": number,
                        "title": title,
                        "lines": [first_body_line] if first_body_line.strip() else [],
                        "chapter": chapter,
                        "pdf_page": pdf_page,
                    }
                    line_index = marker_line + 1 if body_boundary else line_index + 1
                    continue

            if current:
                current["lines"].append(raw_line)
            line_index += 1

    save_current()
    return sorted(parsed.values(), key=lambda item: _section_sort_key(item["number"]))


def ingest_pdf(pdf_path, replace=True):
    """Extract numbered IPC sections from the supplied PDF into SQLite."""
    initialize_database()
    sections = _extract_sections(pdf_path)
    if not sections:
        raise RuntimeError("No IPC sections were extracted. Check that the supplied PDF contains selectable text.")

    with connect() as connection:
        if replace:
            connection.execute("DELETE FROM sections")
            try:
                connection.execute("DELETE FROM sections_fts")
            except sqlite3.OperationalError:
                pass

        for section in sections:
            cursor = connection.execute(
                """INSERT INTO sections(number, title, content, chapter, page, pdf_page)
                   VALUES (:number, :title, :content, :chapter, :page, :pdf_page)
                   ON CONFLICT(number) DO UPDATE SET
                     title=excluded.title, content=excluded.content,
                     chapter=excluded.chapter, page=excluded.page,
                     pdf_page=excluded.pdf_page""",
                section,
            )
            section_id = connection.execute(
                "SELECT id FROM sections WHERE number = ?", (section["number"],)
            ).fetchone()["id"]
            try:
                connection.execute(
                    "INSERT INTO sections_fts(rowid, title, number, content) VALUES (?, ?, ?, ?)",
                    (section_id, section["title"], section["number"], section["content"]),
                )
            except sqlite3.OperationalError:
                # FTS indexing may be unavailable on system SQLite builds.
                pass
    try:
        from .vector_store import rebuild_vector_index

        rebuild_vector_index(sections)
    except Exception as error:
        # Keep the PDF and chat database usable if the local embedding model
        # cannot be initialized; retrieval falls back to SQLite FTS.
        logging.getLogger(__name__).warning(
            "Could not build the ChromaDB index (%s); SQLite search remains available.", error
        )
    return len(sections)


def list_sections(query="", limit=200):
    initialize_database()
    query = query.strip()
    with connect() as connection:
        if query:
            rows = connection.execute(
                """SELECT number, title, chapter, page, pdf_page
                   FROM sections
                   WHERE number = ? COLLATE NOCASE OR title LIKE ? OR number LIKE ?
                   ORDER BY id LIMIT ?""",
                (query.upper(), f"%{query}%", f"{query}%", limit),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT number, title, chapter, page, pdf_page FROM sections ORDER BY id LIMIT ?",
                (limit,),
            ).fetchall()
    return [dict(row) for row in rows]


def get_section(number):
    initialize_database()
    with connect() as connection:
        row = connection.execute(
            "SELECT number, title, content, chapter, page, pdf_page FROM sections WHERE number = ? COLLATE NOCASE",
            (number.strip().upper(),),
        ).fetchone()
    return dict(row) if row else None


def search_sections(query, limit=4):
    """Rank source sections with SQLite FTS5 and fall back to LIKE search."""
    initialize_database()
    terms = list(dict.fromkeys(re.findall(r"[A-Za-z0-9]+", query.lower())))
    stop_words = {
        "what", "is", "the", "of", "for", "in", "an", "a", "to", "and", "does", "mean",
        "explain", "tell", "me", "about", "ipc", "section", "only", "want", "i", "would",
        "could", "you", "please", "give", "information", "on", "can", "we", "know", "do",
        "show", "provide", "when", "ask", "asked", "just", "under", "from",
        "pdf", "document", "documents", "provided", "supplied", "source",
    }
    terms = [term for term in terms if term not in stop_words]
    if not terms:
        return []

    with connect() as connection:
        try:
            synonyms = {
                "punishment": ("punishment", "punishments", "punished", "punishable"),
                "punishments": ("punishments", "punishment", "punished", "punishable"),
            }
            groups = [
                "(" + " OR ".join(f'"{word}"' for word in synonyms[term]) + ")"
                if term in synonyms
                else f'"{term}"'
                for term in terms[:12]
            ]
            rows = []
            for operator in (" AND ", " OR "):
                fts_query = operator.join(groups)
                rows = connection.execute(
                    """SELECT s.number, s.title, s.content, s.chapter, s.page, s.pdf_page
                       FROM sections_fts f JOIN sections s ON s.id = f.rowid
                       WHERE sections_fts MATCH ?
                       ORDER BY bm25(sections_fts, 4.0, 5.0, 1.0)
                       LIMIT ?""",
                    (fts_query, limit),
                ).fetchall()
                if rows:
                    break
        except sqlite3.OperationalError:
            likes = [f"%{term}%" for term in terms[:6]]
            where = " OR ".join("title LIKE ? OR content LIKE ?" for _ in terms[:6])
            parameters = [value for like in likes for value in (like, like)] + [limit]
            rows = connection.execute(
                f"""SELECT number, title, content, chapter, page, pdf_page FROM sections
                    WHERE {where} ORDER BY id LIMIT ?""",
                parameters,
            ).fetchall()
    return [dict(row) for row in rows]


def create_session(session_id):
    initialize_database()
    with connect() as connection:
        connection.execute("INSERT OR IGNORE INTO sessions(id) VALUES (?)", (session_id,))


def read_messages(session_id, limit=40):
    initialize_database()
    with connect() as connection:
        rows = connection.execute(
            """SELECT id, role, content, sources_json, created_at FROM (
                   SELECT id, role, content, sources_json, created_at
                   FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?
               ) ORDER BY id""",
            (session_id, limit),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        try:
            import json

            item["sources"] = json.loads(item.pop("sources_json"))
        except (ValueError, TypeError):
            item["sources"] = []
        result.append(item)
    return result


def add_message(session_id, role, content, sources=None):
    import json

    create_session(session_id)
    with connect() as connection:
        cursor = connection.execute(
            "INSERT INTO messages(session_id, role, content, sources_json) VALUES (?, ?, ?, ?)",
            (session_id, role, content, json.dumps(sources or [], ensure_ascii=False)),
        )
        row = connection.execute(
            "SELECT id, created_at FROM messages WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    return dict(row)


def clear_session(session_id):
    with connect() as connection:
        connection.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
