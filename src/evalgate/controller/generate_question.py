from pathlib import Path

import typer
from deepeval.synthesizer import Synthesizer
from deepeval.synthesizer.config import StylingConfig

from ..utils.config import Provider, build_model
from ..utils.i18n import GENERATION_FORMAT, Language, language_name, t
from .load_documents import Context, build_contexts

DATASETS_DIR = "./datasets"
GOLDENS_FILE_NAME = "goldens"  # saved as ./datasets/goldens.json
GOLDENS_PER_CONTEXT = 2


def generate_question(
    docs: list[Path],
    type_generator: str,
    provider: Provider,
    language: Language = Language.auto,
):
    if type_generator == "deepeval":
        deepeval_generator_docs(docs, provider, language)
    else:
        raise ValueError(f"Unknown generator: {type_generator}")


def group_by_language(contexts: list[Context], language: Language) -> dict[Language, list[Context]]:
    """
    Group contexts by the language their questions must be written in.
    With Language.auto each document keeps its detected language; otherwise all use `language`.
    """
    groups: dict[Language, list[Context]] = {}
    for context in contexts:
        target = context.language if language == Language.auto else language
        groups.setdefault(target, []).append(context)
    return groups


def deepeval_generator_docs(docs: list[Path], provider: Provider, language: Language = Language.auto):
    """
    Generate questions from documents using the DeepEval synthesizer.

    The documents are split into chunks here instead of using
    generate_goldens_from_docs, because that one needs an embeddings model
    (Anthropic has none), and this way every provider works the same.

    Args:
        docs (list[Path]): List of document paths to process.
        provider (Provider): LLM provider that writes the questions.
        language (Language): Language of the questions. auto = each document's own language.
    """
    contexts = build_contexts(docs)
    synthesizer = Synthesizer(model=build_model(provider))
    goldens = []

    for target, group in group_by_language(contexts, language).items():
        typer.echo(t("generating_chunks", language=language_name(target), count=len(group)))
        formats = GENERATION_FORMAT[target]
        # Read by the synthesizer on each generate call
        synthesizer.styling_config = StylingConfig(
            input_format=formats["input"],
            expected_output_format=formats["expected_output"],
        )
        goldens.extend(
            synthesizer.generate_goldens_from_contexts(
                contexts=[[c.chunk] for c in group],
                source_files=[c.source_file for c in group],
                max_goldens_per_context=GOLDENS_PER_CONTEXT,
            )
        )

    # Each generate call replaces synthetic_goldens, so put all languages back before saving
    synthesizer.synthetic_goldens = goldens
    synthesizer.save_as(file_type="json", directory=DATASETS_DIR, file_name=GOLDENS_FILE_NAME)
