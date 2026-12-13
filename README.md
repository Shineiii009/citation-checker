# Citation Checker

Paste an essay, or upload a Word file or PDF, and check every citation against the real paper. Each one comes back as a card: the paper supports the sentence, only partly supports it, could not be checked, or could not be found. A paper Crossref lists as retracted gets a red badge. Citations that fail get up to three real replacement papers, with an APA reference ready to copy.

The public app is at https://citation-checker-blue.vercel.app.

## Run it

```bash
pip install -r requirements.txt
python serve.py
```

Open http://127.0.0.1:3000. Leave the sample essay in the box and click Check, or replace it with your own text. Upload accepts `.docx` and PDF files under 4 MB. A scanned PDF has no text to read, so paste that essay instead.

Set `OPENAI_API_KEY` to judge claims with OpenAI (`gpt-4o-mini`). Optional: `OPENAI_MODEL`, `OPENAI_BASE_URL`. With no key, the app uses a local Ollama model named `llama3` at http://127.0.0.1:11434/v1.

```bash
python -m pytest
```

## How it works

1. Read the essay and pair each in-text citation with the matching reference.
2. Look the paper up on Crossref, then OpenAlex, and read Crossref’s update record for a retraction.
3. Ask the model whether the paper’s abstract supports the citing sentence.
4. When the citation is missing, partial, or unsupported, suggest real papers from OpenAlex and format an APA reference for each.
