import json
from pathlib import Path

from extract import extract_dois

ROOT = Path(__file__).resolve().parents[1]
ESSAY = (ROOT / "samples" / "essay.md").read_text(encoding="utf-8")
EXPECTED = json.loads((ROOT / "samples" / "expected.json").read_text(encoding="utf-8"))


def body_text(essay: str) -> str:
    return essay.split("## References")[0].strip()


def test_body_is_400_words():
    assert len(body_text(ESSAY).split()) == EXPECTED["body_word_count"] == 400


def test_five_citations_three_real_two_fake():
    citations = EXPECTED["citations"]
    assert len(citations) == 5
    verdicts = [item["expected_result"] for item in citations]
    assert verdicts.count("real") == 3
    assert verdicts.count("fake") == 2


def test_each_citation_appears_in_the_essay():
    plain = ESSAY.replace("*", "")
    for item in EXPECTED["citations"]:
        assert item["in_text"] in ESSAY
        assert item["title"] in ESSAY
        assert item["doi"] in ESSAY
        assert item["apa"] in plain
        assert item["doi_resolves"] is (item["expected_result"] == "real")


def test_extract_dois_matches_expected_order():
    assert extract_dois(ESSAY) == [item["doi"] for item in EXPECTED["citations"]]
