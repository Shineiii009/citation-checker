"""Citation Checker: paste an essay and review each citation."""

import html
from pathlib import Path

import streamlit as st

from claims import check_claims
from suggest import needs_replacement, suggest_replacements

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "samples" / "essay.md"

TONES = {
    "supports": ("#1b7f4e", "#e8f6ee", "#145c32", "Supports"),
    "partial": ("#b58105", "#fff6d8", "#6b4e00", "Partial"),
    "unsupported": ("#c4362c", "#fdecec", "#8f1d1d", "Unsupported"),
    "missing": ("#c4362c", "#fdecec", "#8f1d1d", "Not found"),
    "unchecked": ("#b58105", "#fff6d8", "#6b4e00", "Unchecked"),
}


def _tone(check):
    if not check.found:
        return TONES["missing"]
    if check.verdict in TONES:
        return TONES[check.verdict]
    return TONES["unchecked"]


def _render_report(checks, suggestions):
    counts = {"supports": 0, "partial": 0, "unsupported": 0, "missing": 0, "unchecked": 0}
    for check in checks:
        if not check.found:
            counts["missing"] += 1
        elif check.verdict in counts:
            counts[check.verdict] += 1
        else:
            counts["unchecked"] += 1
    st.subheader("Report")
    st.caption(
        f"{counts['supports']} support · {counts['partial']} partial · "
        f"{counts['unsupported']} unsupported · {counts['unchecked']} unchecked · "
        f"{counts['missing']} not found"
    )
    for index, check in enumerate(checks):
        border, background, ink, label = _tone(check)
        names = " and ".join(check.authors)
        title = html.escape(check.title)
        if check.reason:
            reason = html.escape(check.reason)
        elif not check.found:
            reason = "No matching paper was found on Crossref or OpenAlex."
        else:
            reason = "No reason was returned."
        sentence = html.escape(check.sentence or "")
        link = ""
        if check.found and check.doi:
            url = "https://doi.org/" + html.escape(check.doi, quote=True)
            link = f'<p style="margin:0.35rem 0 0;"><a href="{url}" style="color:{ink};">{url}</a></p>'
        sentence_html = (
            f"<p style='margin:0.45rem 0;color:#3f3f46;'>{sentence}</p>" if sentence else ""
        )
        st.markdown(
            f"""
            <div style="border-left:6px solid {border};background:{background};color:{ink};
                        border-radius:10px;padding:0.9rem 1rem;margin:0.7rem 0;">
              <div style="font-weight:700;">{html.escape(names)} ({html.escape(str(check.year))}) · {label}</div>
              <div style="margin-top:0.25rem;">{title}</div>
              {sentence_html}
              <p style="margin:0.35rem 0 0;">{reason}</p>
              {link}
            </div>
            """,
            unsafe_allow_html=True,
        )
        if suggestions is None or not needs_replacement(check):
            continue
        picks = suggestions[index] if index < len(suggestions) else []
        st.markdown("**Suggested replacements**")
        if not picks:
            st.caption("No supporting paper turned up for this sentence.")
            continue
        for pick in picks:
            st.caption(pick.reason)
            st.code(pick.apa, language="text")


st.set_page_config(page_title="Citation Checker", layout="centered")
st.title("Citation Checker")
st.caption("Paste an essay. Each citation is checked against the real paper.")

if "essay" not in st.session_state:
    st.session_state.essay = SAMPLE.read_text(encoding="utf-8") if SAMPLE.exists() else ""

st.text_area("Essay", key="essay", height=320)
if st.button("Check", type="primary"):
    essay = st.session_state.essay
    if not essay.strip():
        st.warning("Paste an essay first.")
    else:
        with st.spinner("Checking citations and searching for replacements…"):
            try:
                checks = check_claims(essay)
                suggestions = []
                for check in checks:
                    if needs_replacement(check) and check.sentence:
                        suggestions.append(
                            suggest_replacements(check.sentence, exclude_doi=check.doi)
                        )
                    else:
                        suggestions.append([])
            except Exception as exc:
                st.error(str(exc))
            else:
                st.session_state.checks = checks
                st.session_state.suggestions = suggestions

if st.session_state.get("checks"):
    _render_report(st.session_state.checks, st.session_state.get("suggestions"))
