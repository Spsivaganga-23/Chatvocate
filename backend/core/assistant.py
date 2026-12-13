"""Extractive answers grounded only in the supplied IPC PDF corpus."""

import re

from .database import get_section, search_sections


SECTION_QUERY = re.compile(r"\b(?:section|sec\.?|s\.)\s*(\d{1,3}[A-Za-z]?)\b", re.IGNORECASE)
NUMBER_QUERY = re.compile(r"^\s*(?:what\s+is\s+)?(?:ipc\s*)?(\d{1,3}[A-Za-z]?)\s*\??\s*$", re.IGNORECASE)
UNAVAILABLE = "This information is not available in the provided PDF."

FOLLOW_UP_TERMS = (
    "it", "that", "this", "there", "same", "and ", "what about", "how about",
    "punishment", "penalty", "sentence", "more", "explain further", "what happens",
)

QUERY_VARIANTS = {
    "offense": {"offense", "offence"},
    "offence": {"offense", "offence"},
    "defense": {"defense", "defence"},
    "defence": {"defense", "defence"},
}

QUESTION_WORDS = {
    "what", "which", "who", "whom", "whose", "when", "where", "why", "how",
    "is", "are", "was", "were", "be", "been", "being", "do", "does", "did",
    "has", "have", "had", "can", "could", "will", "would", "shall", "should",
    "may", "might", "must", "the", "a", "an", "of", "for", "in", "on", "at",
    "to", "from", "by", "with", "about", "and", "or", "but", "if", "then",
    "me", "my", "i", "you", "we", "they", "it", "this", "that", "these", "those",
    "ipc", "section", "sec", "s", "tell", "explain", "describe", "mean", "means",
    "say", "says", "state", "states", "give", "show", "provide", "please", "only",
    "information", "details", "detail", "text", "contents", "content", "under",
    "definition", "define", "meaning", "meaningful",
    "pdf", "document", "documents", "provided", "supplied", "source",
}

PUNISHMENT_WORDS = {
    "punishment", "punishments", "punished", "punishable", "punish", "penalty",
    "penalties", "sentence", "sentenced", "imprisonment", "imprisoned", "imprison",
    "fine", "fined", "death", "transportation", "forfeiture", "liable",
}

PUNISHMENT_PATTERN = re.compile(
    r"\b(?:punish\w*|penalt\w*|sentenc\w*|imprison\w*|fine|fined|death|"
    r"transportation|forfeiture|liable)\b",
    re.IGNORECASE,
)
PUNISHMENT_CLAUSE_PATTERN = re.compile(
    r"\b(?:punish\w*|penalt\w*|sentenc\w*|imprison\w*|fine|fined|death|"
    r"transportation|forfeiture|liable)\b[^;.!?]*",
    re.IGNORECASE,
)


def _explicit_section(message):
    match = SECTION_QUERY.search(message) or NUMBER_QUERY.match(message)
    return match.group(1).upper() if match else None


def _follow_up_section(message, recent_messages):
    lowered = message.lower().strip()
    if len(lowered.split()) > 9 or not any(term in lowered for term in FOLLOW_UP_TERMS):
        return None
    for item in reversed(recent_messages):
        if item.get("role") == "assistant" and item.get("sources"):
            return item["sources"][0].get("number")
    for item in reversed(recent_messages):
        if item.get("role") == "user":
            return _explicit_section(item.get("content", ""))
    return None


def retrieve(message, recent_messages):
    """Select at most one exact or best-matching section from the PDF index."""
    explicit = _explicit_section(message)
    follow_up = None if explicit else _follow_up_section(message, recent_messages)
    requested = explicit or follow_up
    if requested:
        section = get_section(requested)
        # Never silently answer a missing exact-section request with a different section.
        return [section] if section else []

    results = search_sections(message, limit=4)
    if not results and recent_messages:
        previous_user_text = next(
            (item.get("content", "") for item in reversed(recent_messages) if item.get("role") == "user"),
            "",
        )
        if previous_user_text:
            results = search_sections(f"{previous_user_text} {message}", limit=4)
    return results[:1]


def _question_terms(message):
    words = re.findall(r"[a-z]+", message.lower())
    return list(dict.fromkeys(word for word in words if word not in QUESTION_WORDS))


def _is_punishment_question(message):
    return bool(PUNISHMENT_PATTERN.search(message))


def _split_source_text(text):
    # Preserve each source sentence verbatim. PDF text extraction stores section
    # bodies as one line, so punctuation is the most reliable sentence boundary.
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+(?=[A-Z\[(])", text.strip()) if part.strip()]


def _term_in_source(term, source):
    variants = {
        "punishment": PUNISHMENT_WORDS,
        "punishments": PUNISHMENT_WORDS,
        "punished": PUNISHMENT_WORDS,
        "punishable": PUNISHMENT_WORDS,
        "punish": PUNISHMENT_WORDS,
    }.get(term, QUERY_VARIANTS.get(term, {term}))
    lowered = source.lower()
    return any(re.search(rf"\b{re.escape(variant)}\w*\b", lowered) for variant in variants)


def _has_nearby_query_terms(terms, section):
    if len(terms) < 2:
        return True
    for text in (section.get("title", ""), section.get("content", "")):
        words = re.findall(r"[a-z]+", text.lower())
        positions = [
            [index for index, word in enumerate(words) if _term_in_source(term, word)]
            for term in terms
        ]
        for left in range(len(terms)):
            if not positions[left]:
                continue
            for right in range(left + 1, len(terms)):
                if positions[right] and any(abs(a - b) <= 4 for a in positions[left] for b in positions[right]):
                    return True
    return False


def _is_whole_section_request(message):
    terms = _question_terms(message)
    # With no requested subject beyond the section itself, the request is for
    # the section text as printed in the source.
    return not terms


def _local_answer(message, sources):
    if not sources:
        return UNAVAILABLE

    section = sources[0]
    title = section.get("title", "").strip()
    body = section.get("content", "").strip()
    if not body:
        return UNAVAILABLE

    heading = f"Section {section['number']} — {title}" if title else f"Section {section['number']}"
    if _is_whole_section_request(message):
        return f"{heading}\n\n{body}"

    terms = _question_terms(message)
    source_text = f"{title} {body}"
    matched_terms = [term for term in terms if _term_in_source(term, source_text)]
    has_multiple_parts = bool(re.search(r"\b(?:and|or|also|whether)\b", message, re.IGNORECASE))
    if len(terms) > 1 and not _has_nearby_query_terms(terms, section) and not has_multiple_parts:
        return UNAVAILABLE
    if len(terms) > 1 and len(matched_terms) < 2 and not has_multiple_parts:
        return UNAVAILABLE

    if _is_punishment_question(message):
        matches = [
            clause.strip()
            for sentence in _split_source_text(body)
            for clause in PUNISHMENT_CLAUSE_PATTERN.findall(sentence)
            if clause.strip()
        ]
        if not matches:
            return UNAVAILABLE
        answer = f"{heading}\n\n" + " ".join(matches)
        if len(matched_terms) < len(terms):
            answer += f"\n\n{UNAVAILABLE}"
        return answer

    if not matched_terms:
        return UNAVAILABLE

    # If the requested subject appears in the section heading, its body is the
    # PDF's complete explanation. Otherwise return only sentences that contain
    # the requested subject, verbatim.
    if all(_term_in_source(term, title) for term in terms):
        return f"{heading}\n\n{body}"

    sentences = _split_source_text(body)
    matching_sentences = [
        sentence for sentence in sentences
        if any(_term_in_source(term, sentence) for term in terms)
    ]
    if not matching_sentences:
        return UNAVAILABLE

    answer = f"{heading}\n\n" + " ".join(matching_sentences)
    if len(matched_terms) < len(terms):
        answer += f"\n\n{UNAVAILABLE}"
    return answer


def answer_question(message, sources, recent_messages=None):
    """Return only verbatim source text, or the required exact fallback."""
    return _local_answer(message, sources)
