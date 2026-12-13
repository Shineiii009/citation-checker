import json
import re
from pathlib import Path

import pytest

import lookup
from lookup import NOT_FOUND, lookup_reference

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = json.loads((ROOT / "samples" / "expected.json").read_text(encoding="utf-8"))


def _norm(title: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", title.casefold()).split())


@pytest.mark.parametrize("item", EXPECTED["citations"], ids=lambda item: item["id"])
def test_lookup_matches_expected(item):
    result = lookup_reference(doi=item["doi"], title=item["title"])
    if item["expected_result"] == "real":
        assert result.status == "found"
        assert result.source in {"crossref", "openalex"}
        assert result.year == item["year"]
        assert _norm(result.title) == _norm(item["title"])
        surnames = item["in_text"].split(" (")[0].split(" and ")
        assert all(any(surname in author for author in result.authors) for surname in surnames)
        if item["id"] in {"walker2006", "rasch2013"}:
            assert result.abstract
        assert result.retracted is False
        return
    assert result.status == NOT_FOUND
    assert result.title is None
    assert result.authors is None
    assert result.year is None
    assert result.abstract is None


def test_crossref_retraction_in_updated_by(monkeypatch):
    monkeypatch.setattr(lookup, "_get_json", lambda url, params=None: {
        "message": {
            "DOI": "10.1/paper",
            "title": ["A withdrawn study"],
            "author": [{"family": "Wakefield", "given": "A. J."}],
            "issued": {"date-parts": [[1998]]},
            "updated-by": [
                {"DOI": "10.1/correction", "type": "correction", "source": "publisher"},
                {
                    "DOI": "10.1/retraction",
                    "type": "retraction",
                    "source": "retraction-watch",
                    "label": "Retraction",
                },
            ],
        }
    })
    result = lookup_reference(doi="10.1/paper", title="A withdrawn study")
    assert result.status == "found"
    assert result.retracted is True


def test_a_correction_alone_is_not_a_retraction(monkeypatch):
    monkeypatch.setattr(lookup, "_get_json", lambda url, params=None: {
        "message": {
            "DOI": "10.1/fixed",
            "title": ["A corrected study"],
            "author": [{"family": "Author", "given": "A."}],
            "issued": {"date-parts": [[2019]]},
            "updated-by": [{"DOI": "10.1/correction", "type": "correction"}],
        }
    })
    result = lookup_reference(doi="10.1/fixed")
    assert result.retracted is False


def test_openalex_hit_still_checks_crossref_for_a_retraction(monkeypatch):
    calls = {"crossref": 0}

    def fake_get(url, params=None):
        if "crossref" in url:
            calls["crossref"] += 1
            if calls["crossref"] == 1:
                return None
            return {
                "message": {
                    "DOI": "10.1/paper",
                    "updated-by": [{"DOI": "10.1/retraction", "type": "retraction"}],
                }
            }
        if "openalex.org/works/doi:" in url:
            return {
                "title": "A withdrawn study",
                "publication_year": 1998,
                "authorships": [{"author": {"display_name": "A. J. Wakefield"}}],
                "abstract_inverted_index": {"retracted": [0]},
            }
        return None

    monkeypatch.setattr(lookup, "_get_json", fake_get)
    result = lookup_reference(doi="10.1/paper")
    assert result.status == "found"
    assert result.source == "openalex"
    assert result.retracted is True


def test_live_retracted_paper_is_marked():
    result = lookup_reference(doi="10.1016/S0140-6736(97)11096-0")
    assert result.status == "found"
    assert result.retracted is True


def test_fuzzy_title_hits_are_not_found(monkeypatch):
    def fake_get(url, params=None):
        if "crossref" in url:
            return {
                "message": {
                    "items": [
                        {
                            "title": ["Hippocampal theta sequences in REM sleep during spatial learning"],
                            "author": [{"family": "Someone", "given": "Else"}],
                            "issued": {"date-parts": [[2021]]},
                        }
                    ]
                }
            }
        return {
            "results": [
                {
                    "title": "Frontal beta-theta network during REM sleep",
                    "publication_year": 2016,
                    "authorships": [{"author": {"display_name": "Ada Example"}}],
                    "abstract_inverted_index": None,
                }
            ]
        }

    monkeypatch.setattr(lookup, "_get_json", fake_get)
    result = lookup_reference(
        doi="10.48219/jcsr.2018.12.4.301",
        title="Theta-nested spindle bursts during non-REM sleep predict overnight gains in paired-associate learning",
    )
    assert result.status == NOT_FOUND


def test_falls_back_to_openalex_when_crossref_misses(monkeypatch):
    def fake_get(url, params=None):
        if "crossref" in url:
            return None
        if "/works/doi:" in url:
            return None
        return {
            "results": [
                {
                    "title": "The memory function of sleep",
                    "publication_year": 2010,
                    "authorships": [
                        {"author": {"display_name": "Susanne Diekelmann"}},
                        {"author": {"display_name": "Jan Born"}},
                    ],
                    "abstract_inverted_index": {"Sleep": [0], "stores": [1], "memory": [2]},
                }
            ]
        }

    monkeypatch.setattr(lookup, "_get_json", fake_get)
    result = lookup_reference(doi="10.1038/nrn2762", title="The memory function of sleep")
    assert result.status == "found"
    assert result.source == "openalex"
    assert result.year == 2010
    assert result.authors == ("Susanne Diekelmann", "Jan Born")
    assert result.abstract == "Sleep stores memory"
