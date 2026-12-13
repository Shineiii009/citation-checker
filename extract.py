"""Pull in-text citations and reference-list entries out of an essay and pair them."""

import re
from dataclasses import dataclass

DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s\"'<>]+", re.IGNORECASE)
REFERENCES_HEADING = re.compile(r"(?m)^#{0,6}\s*References\s*$")
PARENTHETICAL = re.compile(
    r"\("
    r"[A-Z][A-Za-z'’-]+(?:\s*(?:,|&|and)\s*[A-Z][A-Za-z'’-]+)*"
    r",\s*\d{4}[a-z]?"
    r"(?:;\s*[A-Z][A-Za-z'’-]+(?:\s*(?:,|&|and)\s*[A-Z][A-Za-z'’-]+)*"
    r",\s*\d{4}[a-z]?)*"
    r"\)"
)
NARRATIVE = re.compile(
    r"[A-Z][A-Za-z'’-]+(?:\s+(?:and|&)\s+[A-Z][A-Za-z'’-]+)*"
    r"\s+\(\d{4}[a-z]?\)"
)
REFERENCE_ENTRY = re.compile(
    r"(?P<authors>.+?)\s+\((?P<year>\d{4}[a-z]?)\)\.\s+(?P<rest>.*)$"
)
IN_TEXT_SEGMENT = re.compile(r"(?P<authors>.+?),\s*(?P<year>\d{4}[a-z]?)$")
AUTHOR_SPLIT = re.compile(r"\s*(?:,|&|\band\b)\s*")


@dataclass(frozen=True)
class InTextCitation:
    raw: str
    authors: tuple[str, ...]
    year: str
    start: int
    end: int


@dataclass(frozen=True)
class ReferenceEntry:
    raw: str
    authors: tuple[str, ...]
    year: str
    title: str
    doi: str | None


@dataclass(frozen=True)
class PairedCitation:
    authors: tuple[str, ...]
    year: str
    in_text: tuple[InTextCitation, ...]
    reference: ReferenceEntry | None


def extract_dois(text: str) -> list[str]:
    found: list[str] = []
    for raw in DOI_PATTERN.findall(text):
        doi = raw.rstrip(".,);")
        if doi not in found:
            found.append(doi)
    return found


def extract_in_text_citations(text: str) -> list[InTextCitation]:
    """Return every in-text citation in document order."""
    body, _ = _split_essay(text)
    citations: list[InTextCitation] = []
    covered: list[tuple[int, int]] = []
    for match in PARENTHETICAL.finditer(body):
        covered.append(match.span())
        for segment in match.group(0)[1:-1].split(";"):
            parsed = _parse_in_text_segment(segment.strip(), match.start(), body)
            if parsed is not None:
                citations.append(parsed)
    for match in NARRATIVE.finditer(body):
        if any(start <= match.start() < end for start, end in covered):
            continue
        raw = match.group(0)
        year = raw[raw.rfind("(") + 1 : raw.rfind(")")]
        authors = _surnames(raw[: raw.rfind("(")])
        citations.append(
            InTextCitation(raw, authors, year, match.start(), match.end())
        )
    citations.sort(key=lambda citation: (citation.start, citation.end))
    return citations


def extract_reference_entries(text: str) -> list[ReferenceEntry]:
    """Return every reference-list entry, in list order."""
    _, section = _split_essay(text)
    entries: list[ReferenceEntry] = []
    for block in re.split(r"\n\s*\n", section.strip()):
        parsed = _parse_reference(block.strip())
        if parsed is not None:
            entries.append(parsed)
    return entries


def pair_citations(text: str) -> list[PairedCitation]:
    """Pair each reference with the in-text citations that name it.

    An in-text citation with no reference, or a reference with no in-text
    citation, is still returned so the mismatch stays visible.
    """
    in_text = extract_in_text_citations(text)
    references = extract_reference_entries(text)
    grouped: dict[tuple[tuple[str, ...], str], list[InTextCitation]] = {}
    order: list[tuple[tuple[str, ...], str]] = []
    for citation in in_text:
        key = _pair_key(citation.authors, citation.year)
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(citation)

    used: set[tuple[tuple[str, ...], str]] = set()
    pairs: list[PairedCitation] = []
    for reference in references:
        key = _pair_key(reference.authors, reference.year)
        used.add(key)
        pairs.append(
            PairedCitation(
                reference.authors,
                reference.year,
                tuple(grouped.get(key, ())),
                reference,
            )
        )
    for key in order:
        if key in used:
            continue
        citations = tuple(grouped[key])
        pairs.append(
            PairedCitation(citations[0].authors, citations[0].year, citations, None)
        )
    return pairs


def _split_essay(text: str) -> tuple[str, str]:
    match = REFERENCES_HEADING.search(text)
    if match is None:
        return text, ""
    return text[: match.start()], text[match.end() :]


def _parse_in_text_segment(
    segment: str, group_start: int, body: str
) -> InTextCitation | None:
    match = IN_TEXT_SEGMENT.match(segment)
    if match is None:
        return None
    authors = _surnames(match.group("authors"))
    year = match.group("year")
    start = body.find(segment, group_start)
    end = start + len(segment) if start >= 0 else -1
    return InTextCitation(segment, authors, year, start, end)


def _parse_reference(block: str) -> ReferenceEntry | None:
    if not block:
        return None
    flat = " ".join(block.split())
    match = REFERENCE_ENTRY.match(flat)
    if match is None:
        return None
    rest = match.group("rest")
    title = rest.split(". ")[0].replace("*", "").strip().rstrip(".")
    dois = extract_dois(rest)
    return ReferenceEntry(
        block,
        _reference_surnames(match.group("authors")),
        match.group("year"),
        title,
        dois[0] if dois else None,
    )


def _surnames(authors: str) -> tuple[str, ...]:
    parts = [part.strip(" .") for part in AUTHOR_SPLIT.split(authors.strip())]
    return tuple(part for part in parts if part)


def _reference_surnames(authors: str) -> tuple[str, ...]:
    people = re.split(r"\s+&\s+|\s+and\s+", authors.strip())
    surnames = []
    for person in people:
        surname = person.split(",")[0].strip(" .")
        if surname:
            surnames.append(surname)
    return tuple(surnames)


def _pair_key(authors: tuple[str, ...], year: str) -> tuple[tuple[str, ...], str]:
    return tuple(sorted(author.casefold() for author in authors)), year
