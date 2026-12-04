import pytest

from awt.describe import (
    EM_DASH,
    EN_DASH,
    IMPORTANCE_COMMENTS,
    build_meaning_html,
    build_word_html,
    importance_comment,
    parse_llm_json,
    sanitize,
)


def test_importance_comment_clamps_out_of_range():
    assert importance_comment(0) == IMPORTANCE_COMMENTS[1]
    assert importance_comment(99) == IMPORTANCE_COMMENTS[10]
    assert importance_comment(7) == IMPORTANCE_COMMENTS[7]


def test_sanitize_escapes_and_flattens():
    assert sanitize("a & b <i>c</i>") == "a &amp; b &lt;i&gt;c&lt;/i&gt;"
    assert sanitize("one\ntwo\r\nthree") == "one two  three"
    assert sanitize(None) == ""


def test_build_word_html_wraps_in_div():
    assert build_word_html("dodge") == '<div lang="en" dir="auto">dodge</div>'
    assert build_word_html("لغة <script>", "ar") == '<div lang="ar" dir="auto">لغة &lt;script&gt;</div>'


def test_build_meaning_html_matches_card_format():
    html = build_meaning_html(
        {
            "definition": "To avoid something.",
            "importance": 8,
            "translation": "уклоняться",
            "formed_from": "From dodge + suffix -ing.",
            "sentence": "He tried to dodge the question.",
        }
    )
    assert html == (
        '<div>Definition (English):<br><span data-field="definition" lang="en" dir="auto">To avoid something.</span></div>'
        f'<div>Importance (1{EN_DASH}10):<br><span data-field="importance">8</span>'
        f'<span data-importance-comment lang="ru"> {EM_DASH} {IMPORTANCE_COMMENTS[8]}</span></div>'
        '<div>Translation (Russian):<br><span data-field="translation" lang="ru" dir="auto">уклоняться</span></div>'
        '<div>Formed from:<br><span data-field="formed_from" lang="en" dir="auto">From dodge + suffix -ing.</span></div>'
        '<div>Simple sentence:<br><span data-field="sentence" lang="en" dir="auto">He tried to dodge the question.</span></div>'
    )


def test_build_meaning_html_defaults_missing_fields():
    html = build_meaning_html({})
    assert '<div>Definition (English):<br><span data-field="definition" lang="en" dir="auto"></span></div>' in html
    assert '<span data-field="importance">5</span>' in html


def test_build_meaning_html_uses_selected_languages_and_escapes_text():
    html = build_meaning_html({"definition": "لغة <b>", "translation": "言語 & 言葉"}, "ar", "ja")
    assert 'Definition (Arabic):<br><span data-field="definition" lang="ar" dir="auto">لغة &lt;b&gt;</span>' in html
    assert 'Translation (Japanese):<br><span data-field="translation" lang="ja" dir="auto">言語 &amp; 言葉</span>' in html
    assert 'data-field="formed_from" lang="ar" dir="auto"' in html
    assert 'data-field="sentence" lang="ar" dir="auto"' in html
    assert 'data-importance-comment' not in html


def test_parse_llm_json_unwraps_code_fence():
    obj = parse_llm_json(
        'Sure!\n```json\n{"definition":"d","importance":6,"translation":"t",'
        '"formed_from":"f","sentence":"s"}\n```'
    )
    assert obj["definition"] == "d"
    assert obj["importance"] == 6


def test_parse_llm_json_clamps_and_stringifies():
    obj = parse_llm_json(
        '{"definition":"d","importance":"not-a-number","translation":"t",'
        '"formed_from":"f","sentence":"s"}'
    )
    assert obj["importance"] == 5
    obj = parse_llm_json(
        '{"definition":"d","importance":42,"translation":"t","formed_from":"f","sentence":"s"}'
    )
    assert obj["importance"] == 10


def test_parse_llm_json_rejects_missing_field():
    with pytest.raises(ValueError, match="missing field: sentence"):
        parse_llm_json('{"definition":"d","importance":5,"translation":"t","formed_from":"f"}')


def test_parse_llm_json_rejects_empty_and_garbage():
    with pytest.raises(ValueError, match="empty LLM response"):
        parse_llm_json("")
    with pytest.raises(ValueError, match="could not parse JSON"):
        parse_llm_json("{definitely not json}")


def test_build_meaning_html_clamps_importance_number():
    assert 'data-field="importance">10</span>' in build_meaning_html({"importance": 15})
    assert 'data-field="importance">1</span>' in build_meaning_html({"importance": -3})
