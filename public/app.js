const essay = document.querySelector("#essay");
const check = document.querySelector("#check");
const file = document.querySelector("#file");
const status = document.querySelector("#status");
const report = document.querySelector("#report");

const escapeHtml = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));

const showError = (message) => {
  status.hidden = false;
  status.textContent = message;
};

const clearError = () => {
  status.hidden = true;
  status.textContent = "";
};

const summaryLine = (summary) =>
  `${summary.supports} support · ${summary.partial} partial · ${summary.unsupported} unsupported · ${summary.unchecked} unchecked · ${summary.missing} not found`;

const suggestionBlock = (citation) => {
  if (!citation.needs_replacement) return "";
  if (!citation.suggestions.length) {
    return `<div class="replacements"><h3>Suggested replacements</h3><p class="quiet">No supporting paper turned up for this sentence.</p></div>`;
  }
  const items = citation.suggestions
    .map(
      (pick) => `
        <div class="apa">
          <p>${escapeHtml(pick.reason)}</p>
          <p>${escapeHtml(pick.apa)}</p>
          <button type="button" data-copy="${escapeHtml(pick.apa)}">Copy reference</button>
        </div>`
    )
    .join("");
  return `<div class="replacements"><h3>Suggested replacements</h3>${items}</div>`;
};

const render = (payload) => {
  const cards = payload.citations
    .map((citation) => {
      const names = citation.authors.join(" and ");
      const link = citation.url
        ? `<p class="reason"><a href="${escapeHtml(citation.url)}">${escapeHtml(citation.url)}</a></p>`
        : "";
      const sentence = citation.sentence
        ? `<p class="sentence">${escapeHtml(citation.sentence)}</p>`
        : "";
      return `
        <article class="card ${escapeHtml(citation.tone)}">
          <h2>${escapeHtml(names)} (${escapeHtml(citation.year)}) · ${escapeHtml(citation.label)}${citation.retracted ? '<span class="retracted">Retracted</span>' : ""}</h2>
          <p class="title">${escapeHtml(citation.title)}</p>
          ${sentence}
          <p class="reason">${escapeHtml(citation.reason)}</p>
          ${link}
        </article>
        ${suggestionBlock(citation)}`;
    })
    .join("");
  report.hidden = false;
  report.innerHTML = `<p class="summary">${escapeHtml(summaryLine(payload.summary))}</p>${cards}`;
};

report.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-copy]");
  if (!button) return;
  await navigator.clipboard.writeText(button.dataset.copy);
  const previous = button.textContent;
  button.textContent = "Copied";
  setTimeout(() => {
    button.textContent = previous;
  }, 1200);
});

file.addEventListener("change", async () => {
  const chosen = file.files && file.files[0];
  file.value = "";
  if (!chosen) return;
  clearError();
  report.hidden = true;
  check.disabled = true;
  try {
    const body = new FormData();
    body.append("file", chosen, chosen.name);
    const response = await fetch("/api/extract", { method: "POST", body });
    const payload = await response.json();
    if (!response.ok) {
      showError(payload.error || "That file could not be read.");
      return;
    }
    essay.value = payload.essay;
  } catch (error) {
    showError("The file could not be uploaded.");
  } finally {
    check.disabled = false;
  }
});

check.addEventListener("click", async () => {
  clearError();
  report.hidden = true;
  check.disabled = true;
  check.textContent = "Checking…";
  try {
    const response = await fetch("/api/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ essay: essay.value }),
    });
    const payload = await response.json();
    if (!response.ok) {
      showError(payload.error || "The check failed.");
      return;
    }
    render(payload);
  } catch (error) {
    showError("The check could not be reached.");
  } finally {
    check.disabled = false;
    check.textContent = "Check";
  }
});

fetch("/api/check")
  .then((response) => response.json())
  .then((payload) => {
    if (!essay.value && payload.essay) essay.value = payload.essay;
  })
  .catch(() => {
    showError("The sample essay could not be loaded.");
  });
