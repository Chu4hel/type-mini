from typemini import i18n


def test_default_language_is_russian():
    i18n.set_language("ru")
    assert i18n.get_language() == "ru"
    assert i18n.tr("Распознать WAV…") == "Распознать WAV…"


def test_english_translations_and_phrases():
    i18n.set_language("en")
    assert i18n.get_language() == "en"
    assert i18n.tr("Распознать WAV…") == "Transcribe WAV…"
    assert i18n.tr("Движок распознавания:") == "Recognition engine:"
    assert i18n.tr("Готово (GigaAM-v4)") == "Done (GigaAM-v4)"
    assert i18n.tr("Движок готов (PID 123)") == "Engine ready (PID 123)"
    assert i18n.tr("Модель GigaAM скачана") == "Model GigaAM downloaded"
    assert i18n.tr("LLM-сервер вернул HTTP 500: oops") == "LLM server returned HTTP 500: oops"
    i18n.set_language("EN")
    assert i18n.get_language() == "en"
    i18n.set_language("ru")


def test_tr_handles_empty_and_non_string():
    i18n.set_language("en")
    assert i18n.tr("") == ""
    assert i18n.tr(None) is None
    assert i18n.tr(123) == 123
    assert i18n.tr("неизвестная строка") == "неизвестная строка"


def test_translations_and_phrases_are_non_empty():
    for source, target in i18n.TRANSLATIONS.items():
        assert isinstance(source, str) and source
        assert isinstance(target, str) and target.strip(), source
    for source, target in i18n.PHRASES:
        assert source and target


def test_tooltip_texts_are_translated_in_english():
    from typemini.ui_tooltip import TOOLTIPS

    i18n.set_language("en")
    missing = [text for text in TOOLTIPS.values() if i18n.tr(text) == text]
    assert missing == []
