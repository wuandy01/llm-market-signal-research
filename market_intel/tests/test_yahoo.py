import json

from market_intel.sources import yahoo


def _articles_from_fixture(load_fixture):
    data = json.loads(load_fixture("yahoo_stream_response.json"))
    return yahoo.parse_stream_response(data), data


def test_parse_stream_response_returns_articles_with_required_fields(load_fixture):
    articles, _ = _articles_from_fixture(load_fixture)

    assert len(articles) > 0
    for article in articles:
        assert article["source"] == "yahoo"
        assert article["title"] != ""
        assert article["source_id"] != ""


def test_parse_stream_response_skips_non_article_items(load_fixture):
    articles, data = _articles_from_fixture(load_fixture)

    raw_items = data["g0"]["data"]["stream_items"]
    raw_article_count = sum(1 for item in raw_items if item.get("type") == "article")

    assert len(articles) == raw_article_count


def test_parse_stream_response_converts_pubtime_to_iso(load_fixture):
    articles, _ = _articles_from_fixture(load_fixture)

    for article in articles:
        # 格式必須是 YYYY-MM-DDTHH:MM:SS,不能是原始的 epoch 毫秒
        assert article["published_at"] == "" or "T" in article["published_at"]


def test_parse_stream_response_handles_empty_data():
    assert yahoo.parse_stream_response({}) == []
