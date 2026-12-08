"""
English / Spanish support.

- Messages shown by the CLI: t("key", **values) returns the text in the current language.
- Language of the generated questions: detect_language() guesses it from a document's text.
"""
import re
from enum import Enum


class Language(str, Enum):
    auto = "auto"  # messages in English, questions in each document's language
    en = "en"
    es = "es"


# Language used for CLI messages. Changed with set_language().
_current = Language.en

MESSAGES: dict[str, dict[str, str]] = {
    "searching": {
        "en": "Searching for documents in: {path}",
        "es": "Buscando documentos en: {path}",
    },
    "no_documents": {
        "en": "No documents found for evaluation.",
        "es": "No se encontraron documentos para evaluar.",
    },
    "supported_extensions": {
        "en": "Supported extensions: {extensions}",
        "es": "Extensiones soportadas: {extensions}",
    },
    "found_documents": {
        "en": "Found {count} document(s):",
        "es": "Se encontraron {count} documento(s):",
    },
    "generating": {
        "en": "Generating questions with engine: {engine}, provider: {provider}",
        "es": "Generando preguntas con motor: {engine}, proveedor: {provider}",
    },
    "generating_chunks": {
        "en": "Generating questions in {language} from {count} chunk(s)...",
        "es": "Generando preguntas en {language} a partir de {count} fragmento(s)...",
    },
    "tests_written": {
        "en": "Tests written to: {path}",
        "es": "Tests guardados en: {path}",
    },
    "error": {
        "en": "Error: {error}",
        "es": "Error: {error}",
    },
    "no_text": {
        "en": "The documents have no text to generate questions from. Check that they aren't empty.",
        "es": "Los documentos no tienen texto para generar preguntas. Revisa que no estén vacíos.",
    },
    "unreadable_document": {
        "en": "Couldn't read {path}: {reason}",
        "es": "No se pudo leer {path}: {reason}",
    },
    "missing_variable": {
        "en": "{name} is not set, and the '{provider}' provider needs it. Add it to your .env file (see .env.example).",
        "es": "{name} no está configurada y el proveedor '{provider}' la necesita. Agrégala a tu archivo .env (mira .env.example).",
    },
    "ollama_unreachable": {
        "en": "Can't reach Ollama at {url}. Is it running? Start it with: ollama serve",
        "es": "No se puede conectar con Ollama en {url}. ¿Está abierto? Inícialo con: ollama serve",
    },
    "ollama_model_missing": {
        "en": "The Ollama model '{model}' isn't downloaded. Download it with: ollama pull {model}",
        "es": "El modelo de Ollama '{model}' no está descargado. Descárgalo con: ollama pull {model}",
    },
}

# Name of each language, written in each language: LANGUAGE_NAMES[message_language][language]
LANGUAGE_NAMES = {
    "en": {"en": "English", "es": "Spanish"},
    "es": {"en": "inglés", "es": "español"},
}

# Instructions given to the LLM so questions and answers come out in that language
GENERATION_FORMAT = {
    Language.en: {
        "input": "A question written in English.",
        "expected_output": "An answer written in English.",
    },
    Language.es: {
        "input": "Una pregunta escrita en español.",
        "expected_output": "Una respuesta escrita en español.",
    },
}


def set_language(language: Language) -> None:
    """Set the language of CLI messages. 'auto' means English."""
    global _current
    _current = Language.en if language == Language.auto else language


def get_language() -> Language:
    return _current


def t(key: str, **values) -> str:
    """Return the message `key` in the current language, filled with `values`."""
    return MESSAGES[key][_current.value].format(**values)


def language_name(language: Language) -> str:
    """Name of `language`, written in the current message language."""
    return LANGUAGE_NAMES[_current.value][language.value]


_SPANISH_WORDS = {
    "el", "la", "los", "las", "de", "del", "que", "y", "en", "un", "una", "es",
    "por", "con", "para", "como", "pero", "su", "sus", "al", "lo", "se", "no",
    "más", "este", "esta", "son", "está", "también", "puede", "hay",
}
_ENGLISH_WORDS = {
    "the", "of", "and", "to", "in", "is", "that", "for", "it", "with", "as",
    "on", "are", "this", "be", "by", "from", "or", "an", "was", "can", "have",
    "not", "at", "which", "will", "you", "your", "they", "their",
}


def detect_language(text: str) -> Language:
    """
    Guess whether `text` is in English or Spanish by counting common words.
    Spanish-only characters (ñ, ¿, ¡, accents) count extra. Ties go to English.
    """
    words = re.findall(r"[a-záéíóúüñ]+", text.lower())
    spanish = sum(word in _SPANISH_WORDS for word in words)
    english = sum(word in _ENGLISH_WORDS for word in words)
    spanish += 2 * len(re.findall(r"[ñ¿¡áéíóú]", text.lower()))
    return Language.es if spanish > english else Language.en
