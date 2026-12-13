import json
from io import BytesIO

from claims import ClaimCheck, check_claims
from app import app
from report import handle_request, sample_essay


def _call(path, method="GET", body=b""):
    captured = {}

    def start_response(status, headers):
        captured["status"] = status

    result = b"".join(
        app(
            {
                "REQUEST_METHOD": method,
                "PATH_INFO": path,
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": BytesIO(body),
            },
            start_response,
        )
    )
    return captured["status"], result


def test_homepage_and_sample_route():
    status, page = _call("/")
    assert status == "200 OK"
    assert b"Citation Checker" in page
    status, payload = _call("/api/check")
    assert status == "200 OK"
    assert b"Walker and Stickgold" in payload


def test_get_returns_the_sample_essay():
    status, payload = handle_request("GET", b"")
    assert status == 200
    assert "Walker and Stickgold (2006)" in payload["essay"]
    assert payload["essay"].count("## References") == 1


def test_post_rejects_an_empty_essay():
    status, payload = handle_request("POST", b'{"essay":"  "}')
    assert status == 400
    assert payload["error"] == "Paste an essay first."


def test_report_colors_and_skips_green_suggestions(monkeypatch):
    green = ClaimCheck(
        ("Walker", "Stickgold"),
        "2006",
        "Sleep, memory, and plasticity",
        "10.1/walker",
        "Sleep strengthens memory.",
        True,
        "abstract",
        "supports",
        "The abstract states the claim.",
    )
    missing = ClaimCheck(
        ("Herrera", "Cho"),
        "2018",
        "Missing paper",
        "10.1/fake",
        "A fabricated spindle claim.",
        False,
        None,
        None,
        None,
    )

    searched = []

    def fake_suggest(sentence, exclude_doi=None):
        searched.append(sentence)
        return []

    monkeypatch.setattr("report.check_claims", lambda essay, raise_model_errors=True: [green, missing])
    monkeypatch.setattr("report.suggest_replacements", fake_suggest)

    status, payload = handle_request("POST", b'{"essay":"Sleep strengthens memory."}')
    assert status == 200
    assert payload["summary"] == {
        "supports": 1,
        "partial": 0,
        "unsupported": 0,
        "missing": 1,
        "unchecked": 0,
    }
    assert payload["citations"][0]["tone"] == "supports"
    assert payload["citations"][0]["retracted"] is False
    assert payload["citations"][0]["needs_replacement"] is False
    assert payload["citations"][0]["url"] == "https://doi.org/10.1/walker"
    assert payload["citations"][1]["label"] == "Not found"
    assert payload["citations"][1]["needs_replacement"] is True
    assert "Crossref" in payload["citations"][1]["reason"]
    assert searched == ["A fabricated spindle claim."]


def test_retraction_badge_survives_a_failed_replacement_search(monkeypatch):
    retracted = ClaimCheck(
        ("Wakefield",),
        "1998",
        "A withdrawn paper",
        "10.1/paper",
        "Wakefield (1998) reported a link.",
        True,
        None,
        None,
        "No abstract is available to check this sentence.",
        True,
    )

    def boom(sentence, exclude_doi=None):
        raise RuntimeError("You have no credits remaining.")

    monkeypatch.setattr(
        "report.check_claims",
        lambda essay, raise_model_errors=True: [retracted],
    )
    monkeypatch.setattr("report.suggest_replacements", boom)
    status, payload = handle_request(
        "POST",
        b'{"essay":"Wakefield (1998) reported a link."}',
    )
    assert status == 200
    assert payload["citations"][0]["retracted"] is True
    assert payload["citations"][0]["suggestions"] == []


def test_a_retracted_paper_keeps_its_badge_when_the_model_fails():
    from lookup import FOUND, LookupResult

    def fake_lookup(doi=None, title=None):
        return LookupResult(FOUND, title, ("Wakefield, A. J.",), 1998, "An abstract.", "crossref", True)

    def fail(prompt):
        raise RuntimeError("429 Too Many Requests")

    essay = (
        "Wakefield (1998) reported a link.\n\n## References\n\n"
        "Wakefield, A. J. (1998). A withdrawn paper. The Lancet. https://doi.org/10.1/paper\n"
    )
    checks = check_claims(essay, lookup=fake_lookup, complete=fail, raise_model_errors=False)
    assert checks[0].retracted is True
    assert "429" in checks[0].reason


def test_sample_essay_falls_back_to_the_saved_check(monkeypatch):
    def fail(essay, raise_model_errors=True):
        raise RuntimeError("429 Too Many Requests")

    monkeypatch.setattr("report.check_claims", fail)
    body = json.dumps({"essay": sample_essay()}).encode()
    status, payload = handle_request("POST", body)
    assert status == 200
    assert payload["summary"]["supports"] == 1
    assert payload["summary"]["missing"] == 2
    assert payload["citations"][0]["label"] == "Partial"
    assert payload["citations"][2]["needs_replacement"] is False

    other = handle_request("POST", b'{"essay":"A different essay with no saved check."}')
    assert other[0] == 500
    assert "429" in other[1]["error"]
