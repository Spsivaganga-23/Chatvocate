"""PDF-only retrieval and quotation selection for Chatvocate."""

import logging
import os
import re

from .database import get_section, search_sections


logger = logging.getLogger(__name__)


SECTION_QUERY = re.compile(r"\b(?:section|sec\.?|s\.)\s*(\d{1,3}[A-Za-z]?)\b", re.IGNORECASE)
NUMBER_QUERY = re.compile(r"^\s*(?:what\s+is\s+)?(?:ipc\s*)?(\d{1,3}[A-Za-z]?)\s*\??\s*$", re.IGNORECASE)
UNAVAILABLE = "This information is not available in the provided PDF."
LLM_KEY_REQUIRED = (
    "An OpenAI API key is required to chat. Add OPENAI_API_KEY to the project-root .env file "
    "and restart Django."
)


class LLMServiceError(RuntimeError):
    """Raised when the required LLM is not configured or cannot answer."""


def _openai_failure_message(error):
    error_name = type(error).__name__
    normalized_name = error_name.lower()
    status_code = getattr(error, "status_code", None)
    if "authentication" in normalized_name or status_code == 401:
        return "OpenAI rejected the API key. Check that OPENAI_API_KEY is a valid API key, then restart Django."
    if "permission" in normalized_name or status_code == 403:
        return "OpenAI denied access to this model or project. Check the API key's project access and model permissions."
    if "ratelimit" in normalized_name or "rate_limit" in normalized_name or status_code == 429:
        return "The OpenAI API quota or rate limit was reached. Check API billing and usage, then try again."
    if "notfound" in normalized_name or "not_found" in normalized_name or status_code == 404:
        return "The configured OpenAI model was not found or is unavailable. Check OPENAI_MODEL in .env."
    if "connection" in normalized_name or "timeout" in normalized_name:
        return "Could not connect to the OpenAI API. Check your internet connection and try again."

    status = f", HTTP {status_code}" if status_code else ""
    return f"The OpenAI API request failed ({error_name}{status}). Check the backend terminal for details."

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

    try:
        from .vector_store import search_vector_sections

        results = search_vector_sections(message, limit=4)
    except Exception:
        # ChromaDB is the primary retrieval store. Keep chat available if its
        # local model/index is not yet installed or initialized.
        logger.exception("ChromaDB retrieval failed; falling back to SQLite FTS.")
        results = search_sections(message, limit=4)
    if not results and recent_messages:
        previous_user_text = next(
            (item.get("content", "") for item in reversed(recent_messages) if item.get("role") == "user"),
            "",
        )
        if previous_user_text:
            combined_query = f"{previous_user_text} {message}"
            try:
                from .vector_store import search_vector_sections

                results = search_vector_sections(combined_query, limit=4)
            except Exception:
                results = search_sections(combined_query, limit=4)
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
    """Use the required LLM to select exact PDF quotations."""
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise LLMServiceError(LLM_KEY_REQUIRED)

    local_answer = _local_answer(message, sources)
    if local_answer == UNAVAILABLE:
        return local_answer

    # The local extractor first limits the candidate answer to matched source
    # text. The LLM can only select exact quotes from that text; its output is
    # checked before it is returned, so it cannot introduce paraphrases.
    parts = local_answer.split("\n\n", 1)
    if len(parts) != 2:
        return local_answer
    heading, candidate_text = parts
    has_missing_info = UNAVAILABLE in candidate_text
    candidate_text = candidate_text.replace(UNAVAILABLE, "").strip()
    if not candidate_text:
        return local_answer

    try:
        from langchain_core.output_parsers import JsonOutputParser
        from langchain_core.prompts import ChatPromptTemplate
        from langchain_openai import ChatOpenAI

        prompt = ChatPromptTemplate.from_messages([
            (
                "system",
                "You select evidence from an Indian Penal Code PDF. Return a JSON object with one "
                "key named quotes, containing an array of exact quotations copied verbatim from the "
                "candidate text. Do not paraphrase, add explanations, use outside knowledge, or quote "
                "anything absent from that text. Select only the requested subject; if asked for "
                "punishment, select punishment text only. If nothing directly answers the question, "
                "return an empty quotes array.",
            ),
            ("human", "Question: {question}\nCandidate text:\n{candidate_text}"),
        ])
        model = ChatOpenAI(
            model=os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
            api_key=api_key,
            temperature=0,
            timeout=20.0,
            max_retries=1,
        )
        rag_chain = prompt | model | JsonOutputParser()
        payload = rag_chain.invoke({
            "question": message,
            "candidate_text": candidate_text,
        })
        quotes = payload.get("quotes", [])
        if not isinstance(quotes, list):
            raise LLMServiceError("The OpenAI model returned an invalid response. Please try again.")

        normalized_candidate = re.sub(r"\s+", " ", candidate_text).strip()
        verified = []
        for quote in quotes[:8]:
            if not isinstance(quote, str) or not quote.strip():
                continue
            quote = quote.strip()
            normalized_quote = re.sub(r"\s+", " ", quote).strip()
            if normalized_quote in normalized_candidate and quote not in verified:
                verified.append(quote)
        if not verified:
            return local_answer

        answer = f"{heading}\n\n" + " ".join(verified)
        if has_missing_info:
            answer += f"\n\n{UNAVAILABLE}"
        return answer
    except LLMServiceError:
        raise
    except Exception as error:
        if "authentication" in type(error).__name__.lower() or getattr(error, "status_code", None) == 401:
            logger.warning("OpenAI authentication failed; returning a local PDF-based answer.")
            return (
                "OpenAI rejected the API key; this answer uses local PDF text matching "
                "without model selection.\n\n"
                f"{local_answer}"
            )
        logger.warning(
            "Required LLM request failed (%s, HTTP %s).",
            type(error).__name__,
            getattr(error, "status_code", None),
        )
        raise LLMServiceError(_openai_failure_message(error)) from error
