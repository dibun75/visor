"""Tokenization shared by the lexical index and its queries.

SQLite's ``unicode61`` tokenizer already splits ``snake_case``. It keeps
``camelCase`` as one token, so both sides expand it here before matching.
"""

from __future__ import annotations

import re

# Bound what one symbol adds to the index; generated files can hold huge ones.
MAX_BODY_CHARS = 64_000

_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")

STOPWORDS = frozenset(
    """
    a an and any are as at be been but by can did do does for from had has have
    how i if in into is it its me my no not of on or our should so than that the
    their them then there these they this those to too was we were what when
    where which who why will with without would you your
    """.split()
)


def split_identifiers(text: str) -> str:
    """Insert spaces at camelCase boundaries: ``getUserID`` -> ``get User ID``."""
    return _CAMEL_BOUNDARY.sub(" ", text)


def query_terms(query: str) -> list[str]:
    """Return distinct words worth searching for, in query order.

    Stopwords are dropped unless the query has nothing else.
    """
    words = list(dict.fromkeys(re.findall(r"\w+", query)))
    return [word for word in words if word.lower() not in STOPWORDS] or words


def fts_match_expression(query: str) -> str:
    """Build an FTS5 expression matching any term; empty when there is none."""
    terms: list[str] = []
    for word in query_terms(query):
        terms.append(word)
        expanded = split_identifiers(word)
        if expanded != word:
            terms.append(expanded)
    return " OR ".join(f'"{term}"' for term in dict.fromkeys(terms))


def index_text(text: str) -> str:
    """Prepare symbol source text for the index."""
    return split_identifiers(text[:MAX_BODY_CHARS])


def index_name(name: str) -> str:
    """Index a name whole and, when it differs, split into words."""
    expanded = split_identifiers(name)
    return name if expanded == name else f"{name} {expanded}"
