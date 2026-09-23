from market_intel.sources import futu


def test_parse_listing_html_extracts_title_and_url(load_fixture):
    html = load_fixture("futu_listing.html")
    items = futu.parse_listing_html(html, limit=5)

    assert len(items) == 5
    for item in items:
        assert item["title"] != ""
        assert item["url"].startswith("https://news.futunn.com/hk/post/")


def test_parse_listing_html_respects_limit(load_fixture):
    html = load_fixture("futu_listing.html")
    items = futu.parse_listing_html(html, limit=2)

    assert len(items) == 2


def test_parse_listing_html_no_matching_elements_returns_empty_list():
    assert futu.parse_listing_html("<html><body>沒有新聞的頁面</body></html>") == []


def test_parse_article_detail_html_extracts_content_and_date(load_fixture):
    html = load_fixture("futu_article.html")
    detail = futu.parse_article_detail_html(html)

    assert detail["content"] != ""
    assert len(detail["content"]) > 100
    assert detail["published_at"] != ""
    assert "T" in detail["published_at"]


def test_parse_article_detail_html_missing_content_returns_empty_strings():
    detail = futu.parse_article_detail_html("<html><body>沒有內文的頁面</body></html>")

    assert detail["content"] == ""
    assert detail["published_at"] == ""
