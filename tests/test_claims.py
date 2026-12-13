import json
from pathlib import Path

import pytest

from claims import VERDICTS, check_claims, citing_sentence, llm_settings, parse_judgment
from extract import pair_citations
from lookup import FOUND, NOT_FOUND, LookupResult

ROOT = Path(__file__).resolve().parents[1]
ESSAY = (ROOT / "samples" / "essay.md").read_text(encoding="utf-8")

WALKER = "10.1146/annurev.psych.56.091103.070307"
DIEKELMANN = "10.1038/nrn2762"
RASCH = "10.1152/physrev.00032.2012"
HERRERA = "10.48219/jcsr.2018.12.4.301"
ADEYEMI = "10.5510/slq.2020.0702"


def test_llm_settings_prefer_streamlit_secrets(monkeypatch):
    values = {"OPENAI_API_KEY": "sk-test", "OPENAI_MODEL": "gpt-4o-mini"}
    monkeypatch.setattr("claims._streamlit_secret", lambda name: values.get(name))
    settings = llm_settings()
    assert settings["api_key"] == "sk-test"
    assert settings["model"] == "gpt-4o-mini"
    assert settings["base"] == "https://api.openai.com/v1"


def test_llm_settings_use_local_ollama_without_a_key(monkeypatch):
    monkeypatch.setattr("claims._streamlit_secret", lambda name: None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    settings = llm_settings()
    assert settings["api_key"] == "ollama"
    assert settings["base"] == "http://127.0.0.1:11434/v1"
    assert settings["model"] == "llama3"


def test_citing_sentences_come_from_the_sample_essay():
    pairs = pair_citations(ESSAY)
    by_doi = {pair.reference.doi: pair for pair in pairs}
    assert citing_sentence(ESSAY, by_doi[WALKER].in_text) == (
        "Walker and Stickgold (2006) described that process as a form of plasticity: "
        "synapses that were active during the day are selectively strengthened or weakened during sleep."
    )
    assert citing_sentence(ESSAY, by_doi[DIEKELMANN].in_text) == (
        "Diekelmann and Born (2010) argued that the memory function of sleep is a dialogue "
        "between the hippocampus and the neocortex."
    )
    assert citing_sentence(ESSAY, by_doi[RASCH].in_text) == (
        "Rasch and Born (2013) set those findings in a broader physiological picture."
    )


def test_a_short_citation_keeps_the_following_claim():
    adeyemi = next(
        pair for pair in pair_citations(ESSAY) if pair.reference.doi.endswith("slq.2020.0702")
    )
    sentence = citing_sentence(ESSAY, adeyemi.in_text)
    assert sentence.startswith("Adeyemi and Brooks (2020) went further.")
    assert "90-minute afternoon nap" in sentence


def test_parse_judgment_reads_json_and_rejects_other_labels():
    parsed = parse_judgment(
        '```json\n{"verdict":"supports","reason":"The abstract states the claim."}\n```'
    )
    assert parsed.verdict == "supports"
    assert parsed.reason == "The abstract states the claim."
    with pytest.raises(ValueError):
        parse_judgment('{"verdict":"yes","reason":"nope"}')


def test_sample_essay_sends_only_found_abstracts(monkeypatch):
    abstracts = {
        WALKER: "Sleep changes synaptic strength and supports memory plasticity.",
        DIEKELMANN: None,
        RASCH: "Replay and systems consolidation both operate during sleep.",
    }
    prompts = []

    def fake_lookup(doi=None, title=None):
        if doi in abstracts:
            return LookupResult(FOUND, title, ("A. Author",), 2006, abstracts[doi], "crossref")
        return LookupResult(NOT_FOUND, None, None, None, None, None)

    def fake_complete(prompt):
        prompts.append(prompt)
        return json.dumps(
            {"verdict": "partial", "reason": "The abstract covers only part of the sentence."}
        )

    checks = check_claims(ESSAY, lookup=fake_lookup, complete=fake_complete)
    judged = [check for check in checks if check.verdict]
    assert [check.doi for check in judged] == [WALKER, RASCH]
    assert all(check.verdict == "partial" for check in judged)
    assert all("\n" not in check.reason for check in judged)
    assert "plasticity" in prompts[0] and "synaptic strength" in prompts[0]
    assert "broader physiological picture" in prompts[1]
    assert DIEKELMANN not in prompts[0] and "Herrera" not in "".join(prompts)
    skipped = next(check for check in checks if check.doi == DIEKELMANN)
    assert skipped.found and skipped.verdict is None
    assert next(check for check in checks if check.doi == HERRERA).verdict is None
    assert next(check for check in checks if check.doi == ADEYEMI).verdict is None


def test_sample_essay_against_the_llm():
    checks = check_claims(ESSAY)
    by_doi = {check.doi: check for check in checks}
    for doi in (WALKER, RASCH):
        check = by_doi[doi]
        assert check.found and check.abstract
        assert check.verdict in VERDICTS
        assert len(check.reason.split()) >= 5
        assert "\n" not in check.reason
    for doi in (HERRERA, ADEYEMI):
        assert by_doi[doi].found is False
        assert by_doi[doi].verdict is None
    assert by_doi[WALKER].sentence.startswith("Walker and Stickgold (2006)")
    assert by_doi[RASCH].sentence.startswith("Rasch and Born (2013)")
