from gimi.extract import hiding_reason, parse_html


def test_visible_text_leaves_out_hidden_scripts_and_styles():
    page = parse_html(
        "<html><head><title>T</title><style>p{color:red}</style></head><body>"
        "<p>Seen by people.</p><p style='display:none'>Not seen.</p>"
        "<script>var secret = 1;</script></body></html>"
    )
    assert page.title == "T"
    assert page.visible_text == "Seen by people."
    assert [(s.text, s.how) for s in page.hidden] == [("Not seen.", "css_hidden")]


def test_hiding_styles_are_recognised():
    assert hiding_reason("display: none") == "css_hidden"
    assert hiding_reason("opacity:0") == "css_transparent"
    assert hiding_reason("position:absolute; left:-9999px") == "css_offscreen"
    assert hiding_reason("font-size:1px") == "css_tiny"
    assert hiding_reason("color:#fff;background:#FFFFFF") == "css_same_colour"
    assert hiding_reason("color:white") == "css_white_text"


def test_ordinary_styles_are_not_hiding():
    assert hiding_reason("font-size:0.9em") is None
    assert hiding_reason("opacity:0.8") is None
    assert hiding_reason("color:#333;background:#fff") is None
    assert hiding_reason("margin-left:-12px") is None
    assert hiding_reason("") is None


def test_class_hidden_through_a_style_block():
    page = parse_html(
        "<style>.x9{position:absolute;left:-9999px}</style><p class='x9'>off screen</p><p>on</p>"
    )
    assert page.visible_text == "on"
    assert page.hidden[0].how == "css_offscreen"


def test_jsonld_graph_and_microdata_are_collected():
    page = parse_html(
        '<script type="application/ld+json">{"@graph":[{"@type":"NewsArticle","headline":"A b c"}]}'
        "</script><div itemscope itemtype='https://schema.org/NewsArticle'>"
        "<meta itemprop='headline' content='From microdata'>"
        "<span itemprop='author'>Kim</span></div>"
    )
    origins = {item["_origin"]: item for item in page.structured}
    assert origins["jsonld"]["headline"] == "A b c"
    assert origins["microdata"]["headline"] == "From microdata"


def test_broken_jsonld_is_counted_not_fatal():
    page = parse_html('<script type="application/ld+json">{not json</script><p>ok</p>')
    assert page.jsonld_errors == 1
    assert page.visible_text == "ok"


def test_comments_and_attributes_are_separate_channels():
    page = parse_html(
        "<!-- a developer comment here --><img alt='a long alternative text'><p>body</p>"
    )
    assert page.comments == ["a developer comment here"]
    assert ("alt", "a long alternative text") in page.attr_texts


def test_very_deep_nesting_does_not_crash():
    page = parse_html("<div>" * 5000 + "deep" + "</div>" * 5000)
    assert "deep" in page.visible_text
