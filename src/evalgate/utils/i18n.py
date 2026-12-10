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
    # --- evalgate run: configuration ---
    "config_not_found": {
        "en": "Config file not found: {path}. Create it with: evalgate generate",
        "es": "No se encontró el archivo de configuración: {path}. Créalo con: evalgate generate",
    },
    "config_invalid_yaml": {
        "en": "{path} is not valid YAML: {error}",
        "es": "{path} no es un YAML válido: {error}",
    },
    "config_missing_field": {
        "en": "Missing required field in the config: {field}",
        "es": "Falta un campo obligatorio en la configuración: {field}",
    },
    "config_missing_env": {
        "en": "The config uses ${{{name}}}, but the environment variable {name} is not set.",
        "es": "La configuración usa ${{{name}}}, pero la variable de entorno {name} no está definida.",
    },
    "config_bad_threshold": {
        "en": "{where} must be a number between 0 and 1, got: {value}",
        "es": "{where} debe ser un número entre 0 y 1, se recibió: {value}",
    },
    "config_unknown_metric": {
        "en": "Unknown metric '{name}'. Available: {known}",
        "es": "Métrica desconocida '{name}'. Disponibles: {known}",
    },
    "config_no_metrics": {
        "en": "The config has no metrics. Add at least one under 'thresholds' or 'custom_metrics'.",
        "es": "La configuración no tiene métricas. Agrega al menos una en 'thresholds' o 'custom_metrics'.",
    },
    "config_no_tests": {
        "en": "The config has no tests. Add questions under 'tests' or run: evalgate generate",
        "es": "La configuración no tiene tests. Agrega preguntas en 'tests' o ejecuta: evalgate generate",
    },
    # --- evalgate run: progress and report ---
    "run_start": {
        "en": "Running {tests} test(s) against {endpoint} with {metrics} metric(s), judge: {provider}",
        "es": "Ejecutando {tests} test(s) contra {endpoint} con {metrics} métrica(s), juez: {provider}",
    },
    "run_progress": {
        "en": "[{index}/{total}] {question}",
        "es": "[{index}/{total}] {question}",
    },
    "table_title": {"en": "Scores", "es": "Puntajes"},
    "problems_title": {"en": "Tests that need attention", "es": "Tests que requieren atención"},
    "col_metric": {"en": "Metric", "es": "Métrica"},
    "col_score": {"en": "Score", "es": "Puntaje"},
    "col_threshold": {"en": "Threshold", "es": "Umbral"},
    "col_status": {"en": "Status", "es": "Estado"},
    "col_question": {"en": "Question", "es": "Pregunta"},
    "col_tests": {"en": "Tests", "es": "Tests"},
    "col_detail": {"en": "Detail", "es": "Detalle"},
    "status_passed": {"en": "passed", "es": "aprobado"},
    "status_failed": {"en": "failed", "es": "fallido"},
    "status_skipped": {"en": "skipped", "es": "omitido"},
    "status_errored": {"en": "errored", "es": "con error"},
    "usage_line": {
        "en": "Judge: {calls} call(s), ${cost}, tokens: {tokens}. Time: {seconds}s",
        "es": "Juez: {calls} llamada(s), ${cost}, tokens: {tokens}. Tiempo: {seconds}s",
    },
    "tokens_value": {
        "en": "{input} in / {output} out",
        "es": "{input} de entrada / {output} de salida",
    },
    "tokens_unknown": {
        "en": "not reported by this provider",
        "es": "este proveedor no los reporta",
    },
    "verdict_passed": {
        "en": "[green]PASSED[/]: every metric is at or above its threshold.",
        "es": "[green]APROBADO[/]: todas las métricas alcanzan su umbral.",
    },
    "verdict_failed": {
        "en": "[red]FAILED[/]: at least one metric is below its threshold.",
        "es": "[red]FALLIDO[/]: al menos una métrica está por debajo de su umbral.",
    },
    "verdict_incomplete": {
        "en": "[yellow]INCOMPLETE[/]: no metric failed, but some results errored or a metric could not run.",
        "es": "[yellow]INCOMPLETO[/]: ninguna métrica falló, pero hubo resultados con error o una métrica no pudo ejecutarse.",
    },
    "report_saved": {
        "en": "Report saved to: {path}",
        "es": "Reporte guardado en: {path}",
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
