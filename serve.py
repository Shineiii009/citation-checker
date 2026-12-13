"""Run the same WSGI app locally. Usage: python serve.py"""

from wsgiref.simple_server import make_server

from app import app


def main():
    server = make_server("127.0.0.1", 3000, app)
    print("Citation Checker at http://127.0.0.1:3000", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
