"""
Tiny "RAG app" to try `evalgate run` locally. Standard library only.

It answers each question with the paragraph from playground/docs that shares the most
words with it, and returns that paragraph as the retrieved context.

    python playground/demo_app.py          # listens on http://localhost:8000
    evalgate run -c playground/evalgate_files/evalgate.yaml

Request:  POST any path, JSON {"input": "question"}
Response: {"output": "answer", "retrieval_context": ["chunk", ...]}

Start it with --bad to make it answer with an unrelated paragraph (to see a failing run).
"""
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

DOCS = Path(__file__).parent / "docs"
PORT = 8000
BAD = "--bad" in sys.argv


def load_paragraphs() -> list[str]:
    paragraphs = []
    for path in sorted(DOCS.glob("*")):
        text = path.read_text(encoding="utf-8")
        paragraphs += [line.strip("# ").strip() for line in text.splitlines() if len(line.strip()) > 20]
    return paragraphs


PARAGRAPHS = load_paragraphs()


def words(text: str) -> set[str]:
    return set(re.findall(r"\w{3,}", text.lower()))


def answer(question: str) -> tuple[str, list[str]]:
    ranked = sorted(PARAGRAPHS, key=lambda p: len(words(p) & words(question)), reverse=True)
    best = ranked[-1] if BAD else ranked[0]
    return best, ranked[:2]


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        try:
            question = json.loads(self.rfile.read(length))["input"]
        except (ValueError, KeyError):
            self.send_error(400, 'Send JSON like {"input": "your question"}')
            return
        output, context = answer(question)
        body = json.dumps({"output": output, "retrieval_context": context}, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass  # keep the console quiet


if __name__ == "__main__":
    mode = "BAD answers" if BAD else "normal"
    print(f"Demo app ({mode}) on http://localhost:{PORT} with {len(PARAGRAPHS)} paragraphs")
    HTTPServer(("localhost", PORT), Handler).serve_forever()
