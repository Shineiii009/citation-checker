"""Find a reference on Crossref, then OpenAlex if Crossref has no record."""

import html
import re
import time
from dataclasses import dataclass
from urllib.parse import quote

import requests

USER_AGENT = "CitationChecker/0.1 (mailto:citation-checker@example.com)"
MAILTO = "citation-checker@example.com"
FOUND = "found"
NOT_FOUND = "not found"

_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT
_last_request = 0.0


@dataclass(frozen=True)
class LookupResult:
    status: str
    title: str | None
    authors: tuple[str, ...] | None
    year: int | None
    abstract: str | None
    source: str | None = None
    retracted: bool = False


def lookup_reference(doi: str | None = None, title: str | None = None) -> LookupResult:
    """Look up one reference by DOI or title.

    Crossref is tried first (DOI, then title). OpenAlex is used only when
    Crossref has no matching record. Title search accepts an exact title match.
    """
    doi = _clean_doi(doi)
    title = (title or "").strip() or None
    if doi:
        found = _crossref_doi(doi)
        if found is not None:
            return found
    if title:
        found = _crossref_title(title)
        if found is not None:
            return found
    if doi:
        found = _openalex_doi(doi)
        if found is not None:
            return _with_crossref_retraction(found, doi)
    if title:
        found = _openalex_title(title)
        if found is not None:
            return found
    return LookupResult(NOT_FOUND, None, None, None, None, None)


def _crossref_doi(doi: str) -> LookupResult | None:
    data = _get_json(f"https://api.crossref.org/works/{quote(doi, safe='/')}")
    message = (data or {}).get("message") if isinstance(data, dict) else None
    if not isinstance(message, dict) or not (message.get("title") or message.get("DOI")):
        return None
    return _from_crossref(message)


def _crossref_title(title: str) -> LookupResult | None:
    data = _get_json(
        "https://api.crossref.org/works",
        {
            "query.title": title,
            "rows": 8,
            "select": "DOI,title,author,issued,abstract,updated-by",
        },
    )
    items = ((data or {}).get("message") or {}).get("items") or []
    for item in items:
        result = _from_crossref(item)
        if _same_title(result.title, title):
            return result
    return None


def _openalex_doi(doi: str) -> LookupResult | None:
    data = _get_json(
        f"https://api.openalex.org/works/doi:{quote(doi, safe='/')}",
        {"mailto": MAILTO},
    )
    if not isinstance(data, dict) or data.get("error") or not data.get("title"):
        return None
    return _from_openalex(data)


def _openalex_title(title: str) -> LookupResult | None:
    data = _get_json(
        "https://api.openalex.org/works",
        {"search": title, "per-page": 8, "mailto": MAILTO},
    )
    for work in (data or {}).get("results") or []:
        result = _from_openalex(work)
        if _same_title(result.title, title):
            return result
    return None


def _from_crossref(message: dict) -> LookupResult:
    titles = message.get("title") or []
    return LookupResult(
        FOUND,
        titles[0] if titles else None,
        _crossref_authors(message.get("author") or []),
        _crossref_year(message.get("issued") or {}),
        _plain_abstract(message.get("abstract")),
        "crossref",
        _is_retracted(message),
    )


def _with_crossref_retraction(result: LookupResult, doi: str) -> LookupResult:
    """OpenAlex has no retraction record. Ask Crossref when the DOI is known."""
    if result.retracted:
        return result
    data = _get_json(f"https://api.crossref.org/works/{quote(doi, safe='/')}")
    message = (data or {}).get("message") if isinstance(data, dict) else None
    if isinstance(message, dict) and _is_retracted(message):
        return LookupResult(
            result.status,
            result.title,
            result.authors,
            result.year,
            result.abstract,
            result.source,
            True,
        )
    return result


def _is_retracted(message: dict) -> bool:
    """A paper is retracted when Crossref lists a retraction in updated-by.

    Corrections and expressions of concern are other update types and do not count.
    """
    for update in message.get("updated-by") or []:
        if str(update.get("type") or "").casefold() == "retraction":
            return True
    return False


def _from_openalex(work: dict) -> LookupResult:
    names = []
    for authorship in work.get("authorships") or []:
        name = ((authorship.get("author") or {}).get("display_name")) or ""
        if name:
            names.append(name)
    year = work.get("publication_year")
    return LookupResult(
        FOUND,
        work.get("title"),
        tuple(names),
        int(year) if year else None,
        _openalex_abstract(work.get("abstract_inverted_index")),
        "openalex",
    )


def _crossref_authors(authors: list[dict]) -> tuple[str, ...]:
    names = []
    for author in authors:
        family = (author.get("family") or "").strip()
        given = (author.get("given") or "").strip()
        if family and given:
            names.append(f"{family}, {given}")
        elif family or given or author.get("name"):
            names.append(family or given or author["name"])
    return tuple(names)


def _crossref_year(issued: dict) -> int | None:
    parts = issued.get("date-parts") or []
    if parts and parts[0]:
        return int(parts[0][0])
    return None


def _plain_abstract(value: str | None) -> str | None:
    if not value:
        return None
    text = re.sub(r"<[^>]+>", " ", value)
    text = html.unescape(text)
    text = " ".join(text.split())
    return text or None


def _openalex_abstract(inverted: dict | None) -> str | None:
    if not inverted:
        return None
    placed: list[tuple[int, str]] = []
    for word, positions in inverted.items():
        for position in positions:
            placed.append((position, word))
    placed.sort()
    text = " ".join(word for _, word in placed)
    return text or None


def _same_title(found: str | None, query: str) -> bool:
    return bool(found) and _normalize_title(found) == _normalize_title(query)


def _normalize_title(title: str) -> str:
    text = title.casefold().replace("’", "'").replace("‘", "'")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _clean_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    cleaned = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi.strip(), flags=re.IGNORECASE)
    return cleaned or None


def _get_json(url: str, params: dict | None = None) -> dict | None:
    global _last_request
    delay = 1.0
    response = None
    for _ in range(4):
        wait = 0.3 - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        response = _session.get(url, params=params, timeout=30)
        _last_request = time.monotonic()
        if response.status_code == 404:
            return None
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(delay)
            delay *= 2
            continue
        response.raise_for_status()
        return response.json()
    if response is not None:
        response.raise_for_status()
    return None
