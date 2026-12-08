from dataclasses import dataclass
from pathlib import Path

from ..utils.errors import EvalGateError
from ..utils.i18n import Language, detect_language, t

# Max characters per chunk. Each chunk becomes one context for the question generator.
CHUNK_SIZE = 1500


def read_document(path: Path) -> str:
    """Return the plain text of a .txt, .md, .pdf or .docx file."""
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md"}:
        return path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(path)
        return "\n\n".join(page.extract_text() or "" for page in reader.pages)
    if suffix == ".docx":
        import docx2txt
        return docx2txt.process(str(path))
    raise ValueError(f"Unsupported file type: {path}")


def split_into_chunks(text: str, chunk_size: int = CHUNK_SIZE) -> list[str]:
    """Group paragraphs into chunks of at most chunk_size characters."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        # A single paragraph longer than chunk_size is cut into pieces
        while len(paragraph) > chunk_size:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(paragraph[:chunk_size])
            paragraph = paragraph[chunk_size:]
        if current and len(current) + len(paragraph) + 2 > chunk_size:
            chunks.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks


@dataclass
class Context:
    chunk: str
    source_file: str
    language: Language  # language of the whole document the chunk came from


def build_contexts(docs: list[Path]) -> list[Context]:
    """
    Read every document and split it into chunks, one Context per chunk.
    Each document's language is detected from its full text.

    Raises:
        EvalGateError: a document can't be read, or no document has any text.
    """
    contexts: list[Context] = []
    for doc in docs:
        try:
            text = read_document(doc)
        except Exception as error:  # corrupt PDF, wrong encoding, permissions...
            raise EvalGateError(t("unreadable_document", path=doc, reason=error)) from error
        language = detect_language(text)
        for chunk in split_into_chunks(text):
            contexts.append(Context(chunk=chunk, source_file=str(doc), language=language))
    if not contexts:
        raise EvalGateError(t("no_text"))
    return contexts
