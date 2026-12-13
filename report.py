"""Turn a checked essay into the JSON the web app renders."""

import json
from pathlib import Path

from claims import check_claims
from suggest import needs_replacement, suggest_replacements

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "samples" / "essay.md"
SAVED_SAMPLE = ROOT / "samples" / "demo_report.json"

LABELS = {
    "supports": "Supports",
    "partial": "Partial",
    "unsupported": "Unsupported",
    "missing": "Not found",
    "unchecked": "Unchecked",
}


def sample_essay() -> str:
    if not SAMPLE.exists():
        return ""
    return SAMPLE.read_text(encoding="utf-8")


def _tone(check) -> str:
    if not check.found:
        return "missing"
    if check.verdict in ("supports", "partial", "unsupported"):
        return check.verdict
    return "unchecked"


def _normalized(text: str) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").strip().split("\n")
    return "\n".join(line.rstrip() for line in lines)


def saved_sample_report(essay: str) -> dict | None:
    """Recorded check of the sample essay, used when the hosted model has no quota."""
    if not SAVED_SAMPLE.exists() or _normalized(essay) != _normalized(sample_essay()):
        return None
    return json.loads(SAVED_SAMPLE.read_text(encoding="utf-8"))


def build_report(essay: str) -> dict:
    saved = saved_sample_report(essay)
    if saved is not None:
        try:
            return _live_report(essay)
        except Exception:
            return saved
    return _live_report(essay, raise_model_errors=False)


def _live_report(essay: str, raise_model_errors: bool = True) -> dict:
    checks = check_claims(essay, raise_model_errors=raise_model_errors)
    citations = []
    counts = {key: 0 for key in LABELS}
    for check in checks:
        tone = _tone(check)
        counts[tone] += 1
        item = {
            "authors": list(check.authors),
            "year": check.year,
            "title": check.title,
            "doi": check.doi,
            "sentence": check.sentence,
            "found": check.found,
            "verdict": check.verdict,
            "tone": tone,
            "label": LABELS[tone],
            "reason": check.reason
            or (
                "No matching paper was found on Crossref or OpenAlex."
                if not check.found
                else "No reason was returned."
            ),
            "url": f"https://doi.org/{check.doi}" if check.found and check.doi else None,
            "needs_replacement": needs_replacement(check),
            "retracted": check.retracted,
            "suggestions": [],
        }
        if item["needs_replacement"] and check.sentence:
            try:
                picks = suggest_replacements(check.sentence, exclude_doi=check.doi)
            except Exception:
                if raise_model_errors:
                    raise
                picks = []
            for pick in picks:
                item["suggestions"].append(
                    {
                        "title": pick.title,
                        "year": pick.year,
                        "apa": pick.apa,
                        "doi": pick.doi,
                        "reason": pick.reason,
                    }
                )
        citations.append(item)
    return {"summary": counts, "citations": citations}


def handle_request(method: str, body: bytes) -> tuple[int, dict]:
    if method == "GET":
        return 200, {"essay": sample_essay()}
    if method != "POST":
        return 405, {"error": "Method not allowed."}
    try:
        payload = json.loads(body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return 400, {"error": "Send the essay as JSON."}
    essay = payload.get("essay") if isinstance(payload, dict) else None
    if not isinstance(essay, str) or not essay.strip():
        return 400, {"error": "Paste an essay first."}
    try:
        return 200, build_report(essay)
    except Exception as exc:
        return 500, {"error": str(exc)}
