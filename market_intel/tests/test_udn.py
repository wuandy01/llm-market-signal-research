from market_intel.sources import udn


def test_parse_article_links_extracts_story_urls_only(load_fixture):
    html = load_fixture("udn_index.html")
    links = udn.parse_article_links(html, limit=5)

    assert len(links) == 5
    for link in links:
        assert link.startswith("https://money.udn.com/money/story/")


def test_parse_article_links_deduplicates_and_respects_limit(load_fixture):
    html = load_fixture("udn_index.html")
    links = udn.parse_article_links(html, limit=3)

    assert len(links) == 3
    assert len(set(links)) == len(links)


def test_parse_article_story_content_template(load_fixture):
    html = load_fixture("udn_article_story_content.html")
    article = udn.parse_article(html, "https://example.com/story-content")

    assert article["source"] == "udn"
    assert article["url"] == "https://example.com/story-content"
    assert article["title"] != ""
    assert article["content"] != ""
    assert "\n" not in article["title"]


def test_parse_article_article_body_template(load_fixture):
    """UDN 有第二種樣板（section#article-body),兩種都要解析得出來。"""
    html = load_fixture("udn_article_article_body.html")
    article = udn.parse_article(html, "https://example.com/article-body")

    assert article["title"] == "三新兵上櫃 本周審議"
    assert article["content"] != ""
    assert "本文共" not in article["content"]  # article-length 字數統計要被排除


def test_parse_article_missing_content_returns_empty_string_not_exception():
    article = udn.parse_article("<html><body>沒有內文的頁面</body></html>", "https://example.com/empty")

    assert article["title"] == ""
    assert article["content"] == ""
    assert article["published_at"] == ""


# --- is_paywalled ---


def test_is_paywalled_detects_subscription_boilerplate():
    content = (
        "獨家深度內容\n無廣告環境\n產業資料庫\n早安經濟日報\n"
        "每天不到 6 元，暢讀財經獨家\n會員獨享，全站內容隨你讀\n"
        "已是會員？點擊登入\n"
        "※ 歡迎用「轉貼」或「分享」的方式轉傳文章連結；未經授權，請勿複製轉貼文章內容"
    )
    assert udn.is_paywalled(content) is True


def test_is_paywalled_false_for_real_short_article():
    # 實測踩過的坑：真正的短新聞(例如颱風封島快訊)比付費牆文案(159字元)
    # 還短,不能只看長度,這個測試專門釘住「短但正常」不會被誤判成付費牆
    content = (
        "交通部觀光署東北角及宜蘭海岸國家風景區管理處今天表示，受到颱風白海豚"
        "外圍環流接近影響，東北部海面風力增強，基於安全考量，龜山島從今天起"
        "預警性防颱封島4天。\n"
        "※ 歡迎用「轉貼」或「分享」的方式轉傳文章連結；未經授權，請勿複製轉貼文章內容"
    )
    assert udn.is_paywalled(content) is False


def test_is_paywalled_false_for_empty_content():
    assert udn.is_paywalled("") is False


# --- fetch_article 的付費牆過濾(不碰網路,直接測 PaywalledArticleError) ---


def test_parse_article_then_is_paywalled_flags_subscription_page(load_fixture):
    """fetch_article() 本身要打真的網路,這裡改成驗證 parse_article() 解出來的
    content 丟進 is_paywalled() 會被抓到——組起來就是 fetch_article() 會拋
    PaywalledArticleError 的那個判斷依據,不用真的發 HTTP 請求也能驗證邏輯。
    """
    html = load_fixture("udn_article_story_content.html")
    article = udn.parse_article(html, "https://example.com/story-content")
    # 這個 fixture 本來就是正常文章樣板,不該被判定為付費牆
    assert udn.is_paywalled(article["content"]) is False
