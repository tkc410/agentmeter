from agentmeter.similarity import arg_tokens, error_class, result_hash, similarity


def test_rephrasings_normalize_to_the_same_call():
    base = {"query": "acme x100 widget price"}
    for q in ["Acme X100 widget price 2026", "acme x100 widgets pricing", "price of the acme x100 widget",
              "ACME X100 widget prices latest"]:
        assert similarity(base, {"query": q}) >= 0.9, q


def test_different_calls_are_not_similar():
    assert similarity({"query": "acme x100 widget overview"}, {"query": "acme x100 widget price"}) < 0.9
    assert similarity({"url": "https://x.example/page-1"}, {"url": "https://x.example/page-2"}) < 0.9
    assert similarity({"query": "widget shipping cost trends"}, {"query": "widget raw material prices"}) < 0.5


def test_non_string_args_become_key_value_tokens():
    assert "limit=10" in arg_tokens({"q": "x", "limit": 10})


def test_error_class_masks_request_ids():
    a = error_class("HTTP 503 Service Unavailable (request id 9c0a01f3a9)")
    b = error_class("HTTP 503 Service Unavailable (request id 1d2e02f3a9)")
    assert a == b and error_class("HTTP 404 Not Found") != a


def test_result_hash_ignores_case_and_whitespace():
    assert result_hash("Hello   World") == result_hash("hello world")
    assert result_hash("hello") != result_hash("hello!")
