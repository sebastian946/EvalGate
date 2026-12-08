import pytest

from evalgate.utils import i18n
from evalgate.utils.i18n import Language, detect_language, language_name, set_language, t


class TestDetectLanguage:
    @pytest.mark.parametrize(
        "text",
        [
            "Los clientes pueden devolver un producto dentro de los 30 días.",
            "¿La tienda abre los domingos?",
            "El soporte por chat está disponible para todos los usuarios.",
        ],
    )
    def test_spanish(self, text):
        assert detect_language(text) == Language.es

    @pytest.mark.parametrize(
        "text",
        [
            "Customers can return a product within 30 days of the purchase.",
            "Is the store open on Sundays?",
            "The chat support is available for all of the users.",
        ],
    )
    def test_english(self, text):
        assert detect_language(text) == Language.en

    def test_text_without_words_defaults_to_english(self):
        assert detect_language("") == Language.en
        assert detect_language("12345 !!!") == Language.en


class TestMessages:
    def test_every_message_has_english_and_spanish(self):
        for key, translations in i18n.MESSAGES.items():
            assert set(translations) == {"en", "es"}, key

    def test_both_languages_use_the_same_placeholders(self):
        import string

        def placeholders(text):
            return {name for _, name, _, _ in string.Formatter().parse(text) if name}

        for key, translations in i18n.MESSAGES.items():
            assert placeholders(translations["en"]) == placeholders(translations["es"]), key

    def test_english_by_default(self):
        assert t("found_documents", count=2) == "Found 2 document(s):"

    def test_spanish(self):
        set_language(Language.es)
        assert t("found_documents", count=2) == "Se encontraron 2 documento(s):"

    def test_auto_shows_messages_in_english(self):
        set_language(Language.auto)
        assert i18n.get_language() == Language.en

    def test_language_names_follow_the_message_language(self):
        assert language_name(Language.es) == "Spanish"
        set_language(Language.es)
        assert language_name(Language.es) == "español"
        assert language_name(Language.en) == "inglés"

    def test_generation_format_for_each_language(self):
        assert set(i18n.GENERATION_FORMAT) == {Language.en, Language.es}
        assert "español" in i18n.GENERATION_FORMAT[Language.es]["input"]
        assert "English" in i18n.GENERATION_FORMAT[Language.en]["input"]
