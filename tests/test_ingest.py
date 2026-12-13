from io import BytesIO

from docx import Document
from pypdf import PdfReader

from app import app
from ingest import essay_from_upload, extract_request


SENTENCE = "Walker and Stickgold (2006) described sleep and memory."


def _docx() -> bytes:
    document = Document()
    document.add_paragraph(SENTENCE)
    document.add_paragraph("## References")
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _pdf() -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({SENTENCE}) Tj ET".encode("ascii")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        b"4 0 obj << /Length " + str(len(stream)).encode() + b" >> stream\n" + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode())
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    PdfReader(BytesIO(bytes(pdf)))
    return bytes(pdf)


def _multipart(filename: str, data: bytes, content_type: str) -> tuple[str, bytes]:
    boundary = "----citation"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    return f"multipart/form-data; boundary={boundary}", body


def test_docx_and_pdf_become_essay_text():
    assert SENTENCE in essay_from_upload("essay.docx", _docx())
    assert SENTENCE in essay_from_upload("essay.pdf", _pdf())


def test_other_file_types_are_refused():
    status, payload = extract_request(*_multipart("notes.txt", b"hello", "text/plain"))
    assert status == 400
    assert payload["error"] == "Upload a .docx or PDF."


def test_upload_route_fills_the_essay():
    content_type, body = _multipart(
        "essay.docx",
        _docx(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    captured = {}

    def start_response(status, headers):
        captured["status"] = status

    raw = b"".join(
        app(
            {
                "REQUEST_METHOD": "POST",
                "PATH_INFO": "/api/extract",
                "CONTENT_TYPE": content_type,
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": BytesIO(body),
            },
            start_response,
        )
    )
    assert captured["status"] == "200 OK"
    assert SENTENCE.encode() in raw
