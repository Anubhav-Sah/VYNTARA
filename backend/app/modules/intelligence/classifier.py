"""Intent classification routing queries to Document RAG, Structured SQL, or Mixed."""

from enum import Enum
import re


class QueryIntent(str, Enum):
    """Execution path selected by the query classifier."""

    DOCUMENT = "document"
    STRUCTURED = "structured"
    INVESTIGATION = "investigation"
    MIXED = "mixed"
    GENERAL = "general"


_GREETING_RE = re.compile(
    r"^\s*(hi|hello|hey|thanks|thank you|good morning|good evening)[!.\s]*$", re.I
)

_INVESTIGATION_PATTERN = re.compile(
    r"\b("
    r"root[- ]cause|investigate|investigation|what caused|"
    r"why\s+(?:did|has|have|is|are)\s+.*?\b(?:decreas\w*|drop\w*|declin\w*|fall\w*|dip\w*|churn\w*|down|spike\w*|increas\w*)"
    r")\b",
    re.I,
)

_STRUCTURED_PATTERN = re.compile(
    r"\b("
    r"revenue|sales|total|sum|average|avg|mean|count|percentage|percent|"
    r"top|bottom|highest|lowest|worst|best|compare|comparison|"
    r"quarter|month|year|region|product|customer|cost|profit|margin|"
    r"retention|churn|how many|how much|which|rank|trend|breakdown|"
    r"decline|increase|decrease|drop"
    r")\b",
    re.I,
)

_DOCUMENT_PATTERN = re.compile(
    r"\b("
    r"document|report|memo|policy|guideline|contract|pdf|docx|"
    r"summary|summarize|explain|reason|why|mentioned|according to"
    r")\b",
    re.I,
)


def classify_query_intent(
    query: str,
    *,
    has_datasets: bool,
    has_documents: bool,
) -> QueryIntent:
    """Classify user query into document, structured, mixed, or general execution path."""
    clean = query.strip()
    if _GREETING_RE.match(clean) or (not has_datasets and not has_documents):
        return QueryIntent.GENERAL

    if has_datasets and _INVESTIGATION_PATTERN.search(clean):
        return QueryIntent.INVESTIGATION

    wants_structured = bool(_STRUCTURED_PATTERN.search(clean)) or "%" in clean
    wants_document = bool(_DOCUMENT_PATTERN.search(clean))

    if has_datasets and has_documents:
        if wants_structured and wants_document:
            return QueryIntent.MIXED
        if wants_structured:
            return QueryIntent.STRUCTURED
        if wants_document:
            return QueryIntent.DOCUMENT
        return QueryIntent.MIXED

    if has_datasets:
        return QueryIntent.STRUCTURED
    return QueryIntent.DOCUMENT
