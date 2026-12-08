import zipfile

import pytest

from evalgate.controller.load_documents import (
    build_contexts,
    read_document,
    split_into_chunks,
)
from evalgate.utils.errors import EvalGateError
from evalgate.utils.i18n import Language


def make_docx(path, text):
    """Write a minimal .docx (a zip with word/document.xml) containing `text`."""
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as docx:
        docx.writestr("word/document.xml", document)


class TestSplitIntoChunks:
    def test_short_text_is_one_chunk(self):
        assert split_into_chunks("Hola mundo") == ["Hola mundo"]

    def test_empty_text_has_no_chunks(self):
        assert split_into_chunks("") == []
        assert split_into_chunks("\n\n   \n\n") == []

    def test_paragraphs_are_grouped_up_to_the_limit(self):
        text = "\n\n".join(["a" * 40, "b" * 40, "c" * 40])
        chunks = split_into_chunks(text, chunk_size=90)
        assert chunks == ["a" * 40 + "\n\n" + "b" * 40, "c" * 40]

    def test_long_paragraph_is_cut(self):
        chunks = split_into_chunks("x" * 250, chunk_size=100)
        assert [len(c) for c in chunks] == [100, 100, 50]

    def test_no_chunk_is_longer_than_the_limit(self):
        text = "\n\n".join("palabra " * n for n in range(1, 60))
        assert all(len(c) <= 300 for c in split_into_chunks(text, chunk_size=300))

    def test_no_text_is_lost(self):
        paragraphs = [f"Párrafo número {i}." for i in range(50)]
        chunks = split_into_chunks("\n\n".join(paragraphs), chunk_size=100)
        assert "\n\n".join(chunks).split("\n\n") == paragraphs


class TestReadDocument:
    @pytest.mark.parametrize("name", ["doc.txt", "doc.md", "DOC.TXT"])
    def test_reads_text_files_as_utf8(self, tmp_path, name):
        path = tmp_path / name
        path.write_text("¿Cuántos días? Política de devolución", encoding="utf-8")
        assert read_document(path) == "¿Cuántos días? Política de devolución"

    def test_reads_docx(self, tmp_path):
        path = tmp_path / "doc.docx"
        make_docx(path, "Texto dentro de Word")
        assert "Texto dentro de Word" in read_document(path)

    def test_unsupported_extension(self, tmp_path):
        path = tmp_path / "data.csv"
        path.write_text("a,b", encoding="utf-8")
        with pytest.raises(ValueError):
            read_document(path)


class TestBuildContexts:
    def test_one_context_per_chunk_with_source_and_language(self, tmp_path):
        spanish = tmp_path / "es.md"
        spanish.write_text("La tienda abre de lunes a viernes y los sábados.", encoding="utf-8")
        english = tmp_path / "en.txt"
        english.write_text("The store is open from Monday to Friday.", encoding="utf-8")

        contexts = build_contexts([spanish, english])

        assert [(c.source_file, c.language) for c in contexts] == [
            (str(spanish), Language.es),
            (str(english), Language.en),
        ]

    def test_empty_documents_raise_a_user_error(self, tmp_path):
        empty = tmp_path / "empty.txt"
        empty.write_text("", encoding="utf-8")
        with pytest.raises(EvalGateError, match="no text"):
            build_contexts([empty])

    def test_unreadable_document_raises_a_user_error(self, tmp_path):
        broken = tmp_path / "broken.pdf"
        broken.write_bytes(b"this is not a pdf")
        with pytest.raises(EvalGateError, match="broken.pdf"):
            build_contexts([broken])
