import json

from claims import ClaimCheck
from suggest import claim_text, format_apa, needs_replacement, paper_from_openalex, suggest_replacements

SENTENCE = (
    "Herrera and Cho (2018) reported that theta-nested spindle bursts during non-REM sleep "
    "predicted overnight gains on a paired-associate test in healthy adults."
)


def _check(found: bool, verdict: str | None) -> ClaimCheck:
    return ClaimCheck(("Ada",), "2018", "Title", "10.1000/original", SENTENCE, found, None, verdict, None)


def test_only_red_and_yellow_citations_need_replacements():
    assert needs_replacement(_check(True, "supports")) is False
    assert needs_replacement(_check(True, "partial")) is True
    assert needs_replacement(_check(True, "unsupported")) is True
    assert needs_replacement(_check(True, None)) is True
    assert needs_replacement(_check(False, None)) is True


def test_apa_reference_is_ready_to_copy():
    paper = paper_from_openalex(
        {
            "title": "Sleep, Memory, and Plasticity",
            "publication_year": 2006,
            "doi": "https://doi.org/10.1146/annurev.psych.56.091103.070307",
            "authorships": [
                {"author": {"display_name": "Matthew P. Walker"}},
                {"author": {"display_name": "Robert Stickgold"}},
            ],
            "biblio": {"volume": "57", "issue": "1", "first_page": "139", "last_page": "166"},
            "primary_location": {"source": {"display_name": "Annual Review of Psychology"}},
            "abstract_inverted_index": {"Sleep": [0], "supports": [1], "plasticity": [2]},
        }
    )
    assert format_apa(paper) == (
        "Walker, M. P., & Stickgold, R. (2006). Sleep, memory, and plasticity. "
        "Annual Review of Psychology, 57(1), 139–166. "
        "https://doi.org/10.1146/annurev.psych.56.091103.070307"
    )


def test_a_vague_fragment_is_not_searched():
    def search(query):
        raise AssertionError(query)

    assert suggest_replacements("Adeyemi and Brooks (2020) went further.", search=search) == []


def test_suggests_up_to_three_papers_that_support_the_sentence():
    papers = [
        _paper("Excluded", "10.1000/original", "SUPPORTS"),
        _paper("Only related", "10.1000/partial", "PARTIAL"),
        _paper("Spindle replay", "10.1000/a", "SUPPORTS"),
        _paper("Different topic", "10.1000/no", "UNSUPPORTED"),
        _paper("Overnight gains", "10.1000/b", "SUPPORTS"),
        _paper("Paired associates", "10.1000/c", "SUPPORTS"),
        _paper("Fourth support", "10.1000/d", "SUPPORTS"),
    ]
    queries = []

    def search(query):
        queries.append(query)
        return papers

    def complete(prompt):
        if "SUPPORTS" in prompt:
            return json.dumps({"verdict": "supports", "reason": "The abstract states the spindle claim."})
        if "PARTIAL" in prompt:
            return json.dumps({"verdict": "partial", "reason": "The abstract is only related."})
        return json.dumps({"verdict": "unsupported", "reason": "The abstract does not state it."})

    picks = suggest_replacements(
        SENTENCE,
        exclude_doi="10.1000/original",
        search=search,
        complete=complete,
    )
    assert queries == [
        "theta-nested spindle bursts during non-REM sleep predicted overnight gains "
        "on a paired-associate test in healthy adults."
    ]
    assert claim_text(SENTENCE) == queries[0]
    assert [pick.doi for pick in picks] == ["10.1000/a", "10.1000/b", "10.1000/c"]
    assert all(pick.reason == "The abstract states the spindle claim." for pick in picks)
    assert picks[0].apa.startswith("One, A. (2019). Spindle replay.")
    assert picks[0].apa.endswith("https://doi.org/10.1000/a")


def _paper(title: str, doi: str, marker: str):
    work = paper_from_openalex(
        {
            "title": title,
            "publication_year": 2019,
            "doi": f"https://doi.org/{doi}",
            "authorships": [{"author": {"display_name": "Ada One"}}],
            "biblio": {"volume": "4", "issue": "2", "first_page": "10", "last_page": "20"},
            "primary_location": {"source": {"display_name": "Journal of Sleep"}},
            "abstract_inverted_index": {marker: [0], "finding": [1]},
        }
    )
    assert work is not None
    return work
