"""Ask an LLM whether a source abstract supports the sentence that cites it."""

import json
import os
import re
from dataclasses import dataclass

import requests

from extract import InTextCitation, pair_citations
from lookup import FOUND, lookup_reference

VERDICTS = ("supports", "partial", "unsupported")
_YEAR = re.compile(r"\b(?:19|20)\d{2}[a-z]?\b")
_REFERENCES = re.compile(r"(?m)^#{0,6}\s*References\s*$")
_INSTRUCTIONS = (
    "Does the abstract support the citing sentence?\n"
    "Reply with JSON only, with keys verdict and reason.\n"
    "verdict is supports, partial, or unsupported.\n"
    "supports means the abstract states the claim. "
    "partial means it is related but narrower or hedged. "
    "unsupported means the abstract does not state it.\n"
    "reason is your own one-sentence explanation."
)


@dataclass(frozen=True)
class ClaimJudgment:
    verdict: str
    reason: str


@dataclass(frozen=True)
class ClaimCheck:
    authors: tuple[str, ...]
    year: str
    title: str
    doi: str | None
    sentence: str | None
    found: bool
    abstract: str | None
    verdict: str | None
    reason: str | None
    retracted: bool = False


def build_prompt(sentence: str, abstract: str) -> str:
    return f"{_INSTRUCTIONS}\n\nSentence: {sentence}\nAbstract: {abstract}"


def parse_judgment(text: str) -> ClaimJudgment:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match is None:
        raise ValueError("Model did not return JSON.")
    data = json.loads(match.group(0))
    verdict = str(data.get("verdict", "")).strip().lower()
    if verdict not in VERDICTS:
        raise ValueError(f"Unexpected verdict: {verdict}")
    reason = " ".join(str(data.get("reason", "")).split())
    if not reason:
        raise ValueError("Missing reason.")
    return ClaimJudgment(verdict, reason)


def judge_claim(sentence: str, abstract: str, complete=None) -> ClaimJudgment:
    """Send one citing sentence and one abstract to the LLM."""
    prompt = build_prompt(sentence, abstract)
    ask = complete or default_complete
    try:
        return parse_judgment(ask(prompt))
    except (ValueError, json.JSONDecodeError):
        return parse_judgment(ask(prompt + "\nReply with JSON only."))


def citing_sentence(text: str, citations: tuple[InTextCitation, ...]) -> str | None:
    """Use the sentence that cites this source and as few others as possible."""
    if not citations:
        return None
    body = _body(text)
    sentences = [
        sentence
        for citation in citations
        if (sentence := _sentence_at(body, citation.start, citation.end))
    ]
    if not sentences:
        return None
    sentence = min(sentences, key=lambda item: (len(_YEAR.findall(item)), len(item)))
    if len(sentence.split()) >= 12:
        return sentence
    following = _sentence_after(body, _end_of(body, sentence))
    if not following:
        return sentence
    return f"{sentence} {following}"


def check_claims(
    text: str,
    lookup=lookup_reference,
    complete=None,
    raise_model_errors: bool = True,
) -> list[ClaimCheck]:
    """Judge every found source that has an abstract. Skip the rest."""
    checks: list[ClaimCheck] = []
    for pair in pair_citations(text):
        reference = pair.reference
        if reference is None:
            continue
        sentence = citing_sentence(text, pair.in_text)
        record = lookup(doi=reference.doi, title=reference.title)
        base = ClaimCheck(
            pair.authors,
            pair.year,
            reference.title,
            reference.doi,
            sentence,
            record.status == FOUND,
            record.abstract if record.status == FOUND else None,
            None,
            None,
            record.retracted,
        )
        if record.status != FOUND:
            checks.append(base)
            continue
        if not record.abstract or not sentence:
            reason = (
                "No abstract is available to check this sentence."
                if not record.abstract
                else "No citing sentence was found."
            )
            checks.append(
                ClaimCheck(
                    base.authors,
                    base.year,
                    base.title,
                    base.doi,
                    base.sentence,
                    True,
                    record.abstract,
                    None,
                    reason,
                    base.retracted,
                )
            )
            continue
        try:
            judgment = judge_claim(sentence, record.abstract, complete=complete)
        except (RuntimeError, requests.RequestException) as exc:
            if raise_model_errors:
                raise
            checks.append(
                ClaimCheck(
                    base.authors,
                    base.year,
                    base.title,
                    base.doi,
                    base.sentence,
                    True,
                    record.abstract,
                    None,
                    str(exc),
                    base.retracted,
                )
            )
            continue
        checks.append(
            ClaimCheck(
                base.authors,
                base.year,
                base.title,
                base.doi,
                base.sentence,
                True,
                record.abstract,
                judgment.verdict,
                judgment.reason,
                base.retracted,
            )
        )
    return checks


def llm_settings() -> dict[str, str]:
    """Use OPENAI_API_KEY from the environment, or local Ollama when it is absent."""
    api_key = _setting("OPENAI_API_KEY")
    if api_key:
        return {
            "api_key": api_key,
            "base": _setting("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            "model": _setting("OPENAI_MODEL", "gpt-4o-mini"),
        }
    return {
        "api_key": "ollama",
        "base": _setting("OPENAI_BASE_URL", "http://127.0.0.1:11434/v1"),
        "model": _setting("OPENAI_MODEL", "llama3"),
    }


def default_complete(prompt: str) -> str:
    """Call an OpenAI-compatible chat model. Local Ollama is the fallback."""
    settings = llm_settings()
    api_key = settings["api_key"]
    base = settings["base"]
    model = settings["model"]
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": 120,
        "messages": [{"role": "user", "content": prompt}],
    }
    url = base.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        response = requests.post(
            url,
            headers=headers,
            json={**payload, "response_format": {"type": "json_object"}},
            timeout=90,
        )
    except requests.ConnectionError as exc:
        raise RuntimeError(
            "No LLM is reachable. On Vercel, set OPENAI_API_KEY in the project's "
            "environment variables. Locally, run Ollama or set OPENAI_API_KEY. "
            "Optional variables: OPENAI_MODEL and OPENAI_BASE_URL."
        ) from exc
    if response.status_code == 400:
        response = requests.post(url, headers=headers, json=payload, timeout=90)
    if response.status_code == 401:
        raise RuntimeError(
            _provider_message(response)
            or "OpenAI rejected OPENAI_API_KEY. Set that variable to the full key "
            "from the OpenAI dashboard."
        )
    if response.status_code == 429:
        raise RuntimeError(
            _provider_message(response)
            or "OpenAI is refusing requests for this key. Check billing and usage "
            "limits on the OpenAI dashboard."
        )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]


def _provider_message(response: requests.Response) -> str | None:
    try:
        message = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(message, str):
        return None
    message = " ".join(message.split())
    return message or None


def _setting(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None:
        return default
    value = value.strip()
    return value or default


def _body(text: str) -> str:
    match = _REFERENCES.search(text)
    return text if match is None else text[: match.start()]


def _end_of(text: str, sentence: str) -> int:
    found = text.find(sentence)
    return len(text) if found < 0 else found + len(sentence)


def _sentence_after(text: str, end: int) -> str | None:
    start = end
    while start < len(text) and text[start] in " \n\r\t":
        start += 1
    if start >= len(text) or text.startswith("#", start):
        return None
    following = _sentence_at(text, start, start)
    return following or None


def _sentence_at(text: str, start: int, end: int) -> str:
    previous = max(text.rfind(".", 0, start), text.rfind("\n", 0, start))
    begin = 0 if previous < 0 else previous + 1
    endings = [text.find(mark, end) for mark in (". ", ".\n", ".\r")]
    endings = [pos for pos in endings if pos >= 0]
    finish = min(endings) + 1 if endings else len(text)
    return " ".join(text[begin:finish].split())
