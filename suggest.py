"""Find real OpenAlex papers that support a sentence a citation failed to support."""

import re
from dataclasses import dataclass

import requests

from claims import judge_claim
from lookup import MAILTO, USER_AGENT

_LEADING_CITATION = re.compile(
    r"^[A-Z][A-Za-z'’-]+(?:\s+(?:and|&)\s+[A-Z][A-Za-z'’-]+)*\s+\(\d{4}[a-z]?\)\s+"
)
_REPORTING_VERB = re.compile(
    r"^(?:they\s+)?(?:reported|argued|claimed|found|showed|suggested|noted)\s+that\s+",
    re.IGNORECASE,
)
_DOI = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.IGNORECASE)
_PARTICLES = {"van", "von", "de", "da", "di", "del", "della", "der", "den", "la", "le", "du"}
_CANDIDATES = 8


@dataclass(frozen=True)
class Paper:
    title: str
    year: int | None
    authors: tuple[str, ...]
    abstract: str | None
    doi: str | None
    venue: str | None
    volume: str | None
    issue: str | None
    first_page: str | None
    last_page: str | None


@dataclass(frozen=True)
class Suggestion:
    title: str
    year: int | None
    apa: str
    doi: str | None
    reason: str


def needs_replacement(check) -> bool:
    """Green cards already support the sentence. Red and yellow do not."""
    return not (check.found and check.verdict == "supports")


def claim_text(sentence: str) -> str:
    """Drop the author-year lead-in so the search is about the claim."""
    text = _LEADING_CITATION.sub("", sentence.strip())
    text = re.sub(r"^went further\.\s*", "", text, flags=re.IGNORECASE)
    text = _REPORTING_VERB.sub("", text).strip()
    return text or sentence.strip()


def suggest_replacements(
    sentence: str,
    *,
    exclude_doi: str | None = None,
    limit: int = 3,
    search=None,
    complete=None,
) -> list[Suggestion]:
    """Return up to `limit` papers whose abstracts support the sentence."""
    claim = claim_text(sentence)
    if len(claim.split()) < 8:
        return []
    find = search or search_openalex
    excluded = _bare_doi(exclude_doi)
    picks: list[Suggestion] = []
    for paper in find(claim):
        if excluded and _bare_doi(paper.doi) == excluded:
            continue
        if not paper.abstract:
            continue
        try:
            judgment = judge_claim(claim, paper.abstract[:1500], complete=complete)
        except (ValueError, requests.RequestException):
            continue
        if judgment.verdict != "supports":
            continue
        picks.append(
            Suggestion(
                paper.title,
                paper.year,
                format_apa(paper),
                _bare_doi(paper.doi) or None,
                judgment.reason,
            )
        )
        if len(picks) >= limit:
            break
    return picks


def format_apa(paper: Paper) -> str:
    """APA reference for a journal article, as plain text ready to copy."""
    title = _sentence_case(paper.title).rstrip(".")
    year = paper.year if paper.year else "n.d."
    authors = _apa_authors(paper.authors)
    if authors:
        reference = f"{authors} ({year}). {title}."
    else:
        reference = f"{title}. ({year})."
    details = _source_details(paper)
    if details:
        reference += f" {details}."
    if paper.doi:
        reference += f" https://doi.org/{_bare_doi(paper.doi)}"
    return reference


def search_openalex(query: str) -> list[Paper]:
    try:
        response = requests.get(
            "https://api.openalex.org/works",
            params={
                "search": query[:300],
                "per-page": _CANDIDATES,
                "filter": "has_abstract:true",
                "select": "doi,title,publication_year,authorships,biblio,primary_location,abstract_inverted_index",
                "mailto": MAILTO,
            },
            headers={"User-Agent": USER_AGENT},
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException:
        return []
    papers = []
    for work in payload.get("results") or []:
        paper = paper_from_openalex(work)
        if paper is not None:
            papers.append(paper)
    return papers


def paper_from_openalex(work: dict) -> Paper | None:
    title = (work.get("title") or "").strip()
    if not title:
        return None
    authors = []
    for authorship in work.get("authorships") or []:
        name = ((authorship.get("author") or {}).get("display_name") or "").strip()
        if name:
            authors.append(name)
    biblio = work.get("biblio") or {}
    source = ((work.get("primary_location") or {}).get("source") or {}).get("display_name")
    year = work.get("publication_year")
    return Paper(
        title,
        int(year) if year else None,
        tuple(authors),
        _abstract(work.get("abstract_inverted_index")),
        work.get("doi"),
        source,
        _text(biblio.get("volume")),
        _text(biblio.get("issue")),
        _text(biblio.get("first_page")),
        _text(biblio.get("last_page")),
    )


def _apa_authors(names: tuple[str, ...]) -> str:
    formatted = [_invert_name(name) for name in names if name.strip()]
    if not formatted:
        return ""
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) <= 20:
        return ", ".join(formatted[:-1]) + ", & " + formatted[-1]
    head = ", ".join(formatted[:19])
    return f"{head}, ... {formatted[-1]}"


def _invert_name(name: str) -> str:
    if "," in name:
        return " ".join(name.split())
    parts = name.split()
    if len(parts) == 1:
        return parts[0]
    start = len(parts) - 1
    while start > 0 and parts[start - 1].lower().strip(".") in _PARTICLES:
        start -= 1
    family = " ".join(parts[start:])
    initials = _initials(" ".join(parts[:start]))
    return f"{family}, {initials}" if initials else family


def _initials(given: str) -> str:
    letters = []
    for chunk in re.split(r"[\s-]+", given):
        chunk = chunk.strip(".")
        if not chunk or chunk.lower() in _PARTICLES:
            continue
        letters.append(chunk[0].upper() + ".")
    return " ".join(letters)


def _source_details(paper: Paper) -> str:
    pieces = []
    if paper.venue:
        venue = paper.venue
        if paper.volume and paper.issue:
            venue += f", {paper.volume}({paper.issue})"
        elif paper.volume:
            venue += f", {paper.volume}"
        pieces.append(venue)
    if paper.first_page and paper.last_page and paper.first_page != paper.last_page:
        pieces.append(f"{paper.first_page}–{paper.last_page}")
    elif paper.first_page:
        pieces.append(paper.first_page)
    return ", ".join(pieces)


def _sentence_case(title: str) -> str:
    text = " ".join(title.strip().split())
    if not text:
        return text
    return text[0].upper() + text[1:].lower()


def _abstract(inverted: dict | None) -> str | None:
    if not inverted:
        return None
    placed = []
    for word, positions in inverted.items():
        for position in positions:
            placed.append((position, word))
    placed.sort()
    text = " ".join(word for _, word in placed)
    return text or None


def _bare_doi(doi: str | None) -> str:
    if not doi:
        return ""
    return _DOI.sub("", doi.strip()).lower()


def _text(value) -> str | None:
    if value is None or value == "":
        return None
    return str(value)
