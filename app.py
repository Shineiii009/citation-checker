"""WSGI app Vercel runs: the page, its files, and POST /api/check."""

import json
from pathlib import Path

from ingest import extract_request
from report import handle_request

PUBLIC = Path(__file__).resolve().parent / "public"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
}
REASONS = {
    200: "OK",
    400: "Bad Request",
    404: "Not Found",
    405: "Method Not Allowed",
    500: "Internal Server Error",
}


def app(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO") or "/"
    if path in {"/api/check", "/api/extract"}:
        length = int(environ.get("CONTENT_LENGTH") or "0")
        body = environ["wsgi.input"].read(length) if length else b""
        if path == "/api/extract":
            status, payload = extract_request(environ.get("CONTENT_TYPE", ""), body)
        else:
            status, payload = handle_request(method, body)
        raw = json.dumps(payload).encode("utf-8")
        start_response(
            f"{status} {REASONS.get(status, 'Error')}",
            [
                ("Content-Type", "application/json; charset=utf-8"),
                ("Cache-Control", "no-store"),
                ("Content-Length", str(len(raw))),
            ],
        )
        return [raw]

    relative = "index.html" if path in ("/", "") else path.lstrip("/")
    root = PUBLIC.resolve()
    file = (PUBLIC / relative).resolve()
    if root not in file.parents or not file.is_file():
        start_response("404 Not Found", [("Content-Type", "text/plain; charset=utf-8")])
        return [b"Not found"]
    data = file.read_bytes()
    start_response(
        "200 OK",
        [
            ("Content-Type", TYPES.get(file.suffix, "application/octet-stream")),
            ("Content-Length", str(len(data))),
        ],
    )
    return [data]
