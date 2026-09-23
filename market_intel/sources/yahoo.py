from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

from .. import config


def parse_stream_response(data: dict) -> list[dict]:
    """把 Yahoo 內部 API 回傳的 JSON 轉成統一格式的 article dict list。"""
    articles: list[dict] = []
    for group in data.values():
        if not isinstance(group, dict):
            continue
        items = group.get("data", {}).get("stream_items", [])
        for item in items:
            if item.get("type") != "article":
                continue
            pubtime_ms = item.get("pubtime")
            published_at = (
                datetime.fromtimestamp(pubtime_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
                if pubtime_ms
                else ""
            )
            url = item.get("url", "")
            articles.append(
                {
                    "source": "yahoo",
                    "source_id": url or item.get("id", ""),
                    "title": item.get("title", ""),
                    "content": item.get("summary", ""),
                    "url": url,
                    "published_at": published_at,
                }
            )
    return articles


def fetch_stream_data() -> dict:
    """開一個無頭瀏覽器載入 Yahoo 財經新聞頁,攔截它背後打的新聞 API,回傳原始 JSON。
    （這頁是前端渲染的 SPA,直接用 requests 抓 HTML 拿不到任何新聞內容。）
    """
    captured: dict = {}

    def handle_response(response):
        if config.YAHOO_API_PATTERN not in response.url or response.request.method != "POST":
            return
        try:
            data = response.json()
        except Exception:
            return
        if any(isinstance(g, dict) and g.get("data", {}).get("stream_items") for g in data.values()):
            captured["data"] = data

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(user_agent=config.USER_AGENT)
        page.on("response", handle_response)
        page.goto(config.YAHOO_NEWS_URL, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(8000)
        browser.close()

    return captured.get("data", {})


def fetch_articles(limit: int = 20) -> list[dict]:
    data = fetch_stream_data()
    return parse_stream_response(data)[:limit]
