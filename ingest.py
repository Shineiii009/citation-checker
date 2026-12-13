"""Read an uploaded .docx or PDF into essay text."""

import re
from io import BytesIO

MAX_UPLOAD = 4_000_000


def extract_request(content_type: str, body: bytes) -> tuple[int, dict]:
    if len(body) > MAX_UPLOAD:
        return 400, {
            "error": "That file is too large. Upload a .docx or PDF under 4 MB, or paste the essay."
        }
    try:
        filename, data = _file_from_multipart(content_type, body)
        essay = essay_from_upload(filename, data)
    except ValueError as exc:
        return 400, {"error": str(exc)}
    except Exception:
        return 400, {"error": "That file could not be read. Upload a .docx or PDF."}
    return 200, {"essay": essay}


def essay_from_upload(filename: str, data: bytes) -> str:
    kind = _kind(filename)
    if kind == "docx":
        text = _docx_text(data)
    elif kind == "pdf":
        text = _pdf_text(data)
    else:
        raise ValueError("Upload a .docx or PDF.")
    text = text.strip()
    if not text:
        if kind == "pdf":
            raise ValueError("No text found in that PDF. If it is a scan, paste the essay instead.")
        raise ValueError("That file has no text to check.")
    return text


def _kind(filename: str) -> str:
    name = filename.lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if name.endswith(".docx"):
        return "docx"
    if name.endswith(".pdf"):
        return "pdf"
    return ""


def _docx_text(data: bytes) -> str:
    from docx import Document

    document = Document(BytesIO(data))
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    parts.append(cell.text)
    return "\n".join(parts)


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _file_from_multipart(content_type: str, body: bytes) -> tuple[str, bytes]:
    match = re.search(r'boundary="?([^";]+)"?', content_type or "")
    if match is None:
        raise ValueError("Upload a .docx or PDF.")
    boundary = match.group(1).encode("utf-8", "replace")
    for chunk in body.split(b"--" + boundary):
        if b"filename=" not in chunk.lower():
            continue
        header, separator, data = chunk.partition(b"\r\n\r\n")
        if not separator:
            header, separator, data = chunk.partition(b"\n\n")
        if not separator:
            continue
        if data.endswith(b"\r\n"):
            data = data[:-2]
        elif data.endswith(b"\n"):
            data = data[:-1]
        filename = _filename(header)
        if filename:
            return filename, data
    raise ValueError("Upload a .docx or PDF.")


def _filename(header: bytes) -> str:
    text = header.decode("utf-8", "replace")
    match = re.search(r'filename="([^"]*)"', text, flags=re.IGNORECASE)
    if match is None:
        match = re.search(r"filename=([^;\r\n]+)", text, flags=re.IGNORECASE)
    if match is None:
        return ""
    return match.group(1).strip().strip('"')
