"""Supported card languages, shared by settings, prompts, and rendering."""

LANGUAGES = {
    "ar": "Arabic",
    "bn": "Bengali",
    "nl": "Dutch",
    "en": "English",
    "fil": "Filipino",
    "fr": "French",
    "de": "German",
    "hi": "Hindi",
    "id": "Indonesian",
    "it": "Italian",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Mandarin Chinese",
    "mr": "Marathi",
    "fa": "Persian",
    "pl": "Polish",
    "pt": "Portuguese",
    "pa": "Punjabi",
    "ru": "Russian",
    "es": "Spanish",
    "sw": "Swahili",
    "ta": "Tamil",
    "te": "Telugu",
    "th": "Thai",
    "tr": "Turkish",
    "uk": "Ukrainian",
    "ur": "Urdu",
    "vi": "Vietnamese",
}

DEFAULT_SOURCE = "en"
DEFAULT_TARGET = "ru"


def supported(code):
    return isinstance(code, str) and code in LANGUAGES


def configured_languages(llm):
    source = llm.get("source_language")
    target = llm.get("target_language")
    return (source if supported(source) else DEFAULT_SOURCE,
            target if supported(target) else DEFAULT_TARGET)
