import json
from pathlib import Path

from extract import (
    extract_in_text_citations,
    extract_reference_entries,
    pair_citations,
)

ROOT = Path(__file__).resolve().parents[1]
ESSAY = (ROOT / "samples" / "essay.md").read_text(encoding="utf-8")
EXPECTED = json.loads((ROOT / "samples" / "expected.json").read_text(encoding="utf-8"))


def _parenthetical(narrative: str) -> str:
    return narrative.replace(" and ", " & ").replace(" (", ", ").rstrip(")")


def test_sample_has_ten_in_text_citations_and_five_references():
    in_text = extract_in_text_citations(ESSAY)
    references = extract_reference_entries(ESSAY)
    assert len(in_text) == 10
    assert len(references) == 5
    assert [citation.raw for citation in in_text[:5]] == [
        item["in_text"] for item in EXPECTED["citations"]
    ]
    assert [citation.raw for citation in in_text[5:]] == [
        _parenthetical(item["in_text"]) for item in EXPECTED["citations"]
    ]


def test_reference_entries_match_the_sample_list():
    references = extract_reference_entries(ESSAY)
    assert len(references) == len(EXPECTED["citations"])
    for reference, item in zip(references, EXPECTED["citations"]):
        assert reference.year == str(item["year"])
        assert reference.title == item["title"]
        assert reference.doi == item["doi"]
        assert reference.authors == tuple(item["in_text"].split(" (")[0].split(" and "))


def test_each_reference_pairs_with_both_in_text_mentions():
    pairs = pair_citations(ESSAY)
    assert len(pairs) == 5
    for pair, item in zip(pairs, EXPECTED["citations"]):
        assert pair.reference is not None
        assert pair.year == str(item["year"])
        assert pair.reference.doi == item["doi"]
        assert len(pair.in_text) == 2
        assert [citation.raw for citation in pair.in_text] == [
            item["in_text"],
            _parenthetical(item["in_text"]),
        ]
        assert all(citation.authors == pair.reference.authors for citation in pair.in_text)
        assert all(citation.year == pair.year for citation in pair.in_text)
