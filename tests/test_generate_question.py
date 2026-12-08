import pytest

from evalgate.controller import generate_question as gq
from evalgate.controller.load_documents import Context
from evalgate.utils.config import Provider
from evalgate.utils.i18n import Language


def ctx(text, language):
    return Context(chunk=text, source_file=f"{text}.txt", language=language)


class TestGroupByLanguage:
    CONTEXTS = [ctx("a", Language.es), ctx("b", Language.en), ctx("c", Language.es)]

    def test_auto_keeps_each_document_language(self):
        groups = gq.group_by_language(self.CONTEXTS, Language.auto)
        assert {lang: [c.chunk for c in group] for lang, group in groups.items()} == {
            Language.es: ["a", "c"],
            Language.en: ["b"],
        }

    @pytest.mark.parametrize("forced", [Language.en, Language.es])
    def test_forced_language_applies_to_everything(self, forced):
        groups = gq.group_by_language(self.CONTEXTS, forced)
        assert list(groups) == [forced]
        assert len(groups[forced]) == 3


class FakeSynthesizer:
    """Records what EvalGate asks DeepEval for, without calling any LLM."""

    instances = []

    def __init__(self, model):
        self.model = model
        self.calls = []
        self.saved = None
        self.synthetic_goldens = []
        FakeSynthesizer.instances.append(self)

    def generate_goldens_from_contexts(self, contexts, source_files, max_goldens_per_context):
        self.calls.append(
            {"style": self.styling_config, "contexts": contexts, "source_files": source_files}
        )
        goldens = [f"golden for {c[0]}" for c in contexts]
        self.synthetic_goldens = goldens  # DeepEval replaces the list on every call
        return goldens

    def save_as(self, file_type, directory, file_name):
        self.saved = {
            "file_type": file_type,
            "directory": directory,
            "file_name": file_name,
            "goldens": list(self.synthetic_goldens),
        }


@pytest.fixture
def fake_deepeval(monkeypatch):
    FakeSynthesizer.instances = []
    monkeypatch.setattr(gq, "Synthesizer", FakeSynthesizer)
    monkeypatch.setattr(gq, "build_model", lambda provider: f"model:{provider.value}")
    return FakeSynthesizer


@pytest.fixture
def mixed_docs(tmp_path):
    spanish = tmp_path / "es.txt"
    spanish.write_text("Los clientes pueden devolver el producto en 30 días.", encoding="utf-8")
    english = tmp_path / "en.txt"
    english.write_text("The store is open from Monday to Friday.", encoding="utf-8")
    return [spanish, english]


def test_auto_generates_each_document_in_its_own_language(fake_deepeval, mixed_docs):
    gq.generate_question(mixed_docs, "deepeval", Provider.ollama, Language.auto)

    synthesizer = fake_deepeval.instances[0]
    assert synthesizer.model == "model:ollama"
    styles = [call["style"].input_format for call in synthesizer.calls]
    assert styles == [
        gq.GENERATION_FORMAT[Language.es]["input"],
        gq.GENERATION_FORMAT[Language.en]["input"],
    ]


def test_forced_language_uses_one_call(fake_deepeval, mixed_docs):
    gq.generate_question(mixed_docs, "deepeval", Provider.anthropic, Language.es)

    calls = fake_deepeval.instances[0].calls
    assert len(calls) == 1
    assert calls[0]["style"].expected_output_format == gq.GENERATION_FORMAT[Language.es]["expected_output"]
    assert calls[0]["source_files"] == [str(p) for p in mixed_docs]


def test_saves_goldens_of_every_language(fake_deepeval, mixed_docs):
    gq.generate_question(mixed_docs, "deepeval", Provider.ollama, Language.auto)

    saved = fake_deepeval.instances[0].saved
    assert saved["file_name"] == "goldens"
    assert saved["file_type"] == "json"
    assert len(saved["goldens"]) == 2  # one per language group, not only the last one


def test_unknown_engine(mixed_docs):
    with pytest.raises(ValueError):
        gq.generate_question(mixed_docs, "other", Provider.anthropic)
