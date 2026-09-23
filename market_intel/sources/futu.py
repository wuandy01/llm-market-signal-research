import json
from datetime import datetime, timezone

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

from .. import config


def parse_listing_html(html: str, limit: int = 20) -> list[dict]:
    """從已渲染（JS 執行完)的列表頁 HTML 抓標題+連結。"""
    soup = BeautifulSoup(html, "html.parser")

    items: list[dict] = []
    for h2 in soup.select("h2.market-item__title")[:limit]:
        title = h2.get_text(strip=True)
        a = h2.find_parent("a")
        href = a.get("href") if a else None
        if href and not href.startswith("http"):
            href = "https://news.futunn.com" + href
        items.append({"title": title, "url": href or ""})
    return items


def parse_article_detail_html(html: str) -> dict:
    """從已渲染的文章頁 HTML 抓正文（div.trans_content)與發布時間（schema.org JSON-LD)。"""
    soup = BeautifulSoup(html, "html.parser")

    body = soup.select_one("div.trans_content")
    paragraphs = [p.get_text(strip=True) for p in body.find_all("p")] if body else []
    content = "\n".join(p for p in paragraphs if p)

    published_at = ""
    ld_script = soup.select_one('script[type="application/ld+json"]')
    if ld_script and ld_script.string:
        try:
            data = json.loads(ld_script.string)
            raw_date = data.get("datePublished", "")
            if raw_date:
                dt = datetime.fromisoformat(raw_date)
                published_at = dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        except Exception:
            published_at = ""

    return {"content": content, "published_at": published_at}


def fetch_listing_html(browser) -> str:
    page = browser.new_page(user_agent=config.USER_AGENT)
    try:
        page.goto(config.FUTU_NEWS_URL, wait_until="domcontentloaded", timeout=30000)
        try:
            page.wait_for_selector("h2.market-item__title", timeout=15000)
        except Exception:
            pass
        return page.content()
    finally:
        page.close()


def fetch_article_detail_html(browser, url: str) -> str:
    """每篇文章開獨立分頁抓（共用同一分頁連續跳轉會有殘留狀態,導致抓取時好時壞)。"""
    page = browser.new_page(user_agent=config.USER_AGENT)
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        # 內文非同步填入,時間點不穩定,用輪詢重試取代單一等待
        for _ in range(4):
            page.wait_for_timeout(1500)
            body = page.query_selector("div.trans_content")
            if body and body.query_selector("p"):
                break
        return page.content()
    finally:
        page.close()


def fetch_articles(limit: int = 20) -> list[dict]:
    """開無頭瀏覽器載入富途新聞列表頁抓標題/連結,再逐篇進去抓全文與發布時間。

    最不確定的來源：列表頁跟文章頁都是前端渲染,原始 HTML 沒有連結或內文,
    要等 JS 執行完再抓 DOM。如果 parse_listing_html / parse_article_detail_html
    抓不到東西,表示富途改版了,要重新打開瀏覽器開發者工具確認目前的 class name
    （列表：h2.market-item__title,內文：div.trans_content)。
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        listing_html = fetch_listing_html(browser)
        items = parse_listing_html(listing_html, limit=limit)

        articles = []
        for item in items:
            detail = {"content": "", "published_at": ""}
            if item["url"]:
                try:
                    detail_html = fetch_article_detail_html(browser, item["url"])
                    detail = parse_article_detail_html(detail_html)
                except Exception:
                    pass
            articles.append(
                {
                    "source": "futu",
                    "source_id": item["url"] or item["title"],
                    "title": item["title"],
                    "content": detail["content"],
                    "url": item["url"],
                    "published_at": detail["published_at"]
                    or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
                }
            )

        browser.close()

    return articles
