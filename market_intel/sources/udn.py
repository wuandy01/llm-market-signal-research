import re
from datetime import datetime

import requests
from bs4 import BeautifulSoup

from .. import config

LIST_LINK_RE = re.compile(r"^/money/story/\d+/\d+$")

# UDN 部分「獨家/付費限定」文章,網址格式跟一般文章完全相同(LIST_LINK_RE
# 沒辦法從連結判斷),但頁面上 .story__content/.article-body 選到的不是
# 真正內文,是這段固定的訂閱推銷文案。
#
# 實測踩過的坑：一開始想用內容長度判斷,但這段文案剛好是 159 字元,而
# 資料庫裡也有真正的短新聞(例如颱風封島快訊)只有 117~124 字元,長度比
# 付費牆文案還短——用長度門檻會連真文章一起濾掉。改用比對文案裡
# 「已是會員？點擊登入」這句不可能出現在真新聞內文裡的登入按鈕文字。
PAYWALL_MARKER = "已是會員？點擊登入"


def fetch_index_html() -> str:
    resp = requests.get(
        config.UDN_INDEX_URL,
        headers={"User-Agent": config.USER_AGENT},
        timeout=config.REQUEST_TIMEOUT_SECONDS,
    )
    resp.raise_for_status()
    return resp.text


def parse_article_links(html: str, limit: int = 20) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")

    links: list[str] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].split("?")[0]
        if LIST_LINK_RE.match(href) and href not in seen:
            seen.add(href)
            links.append("https://money.udn.com" + href)
        if len(links) >= limit:
            break
    return links


def fetch_article_links(limit: int = 20) -> list[str]:
    html = fetch_index_html()
    return parse_article_links(html, limit=limit)


def fetch_article_html(url: str) -> str:
    resp = requests.get(
        url,
        headers={"User-Agent": config.USER_AGENT},
        timeout=config.REQUEST_TIMEOUT_SECONDS,
    )
    resp.raise_for_status()
    return resp.text


def parse_article(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")

    title_tag = soup.select_one("#story_art_title, h1.article-head__title")
    time_tag = soup.select_one("time.article-body__time")
    # UDN 不同版面用不同樣板：有的是 div.story__content,有的是 section#article-body
    body_tag = soup.select_one(".story__content, .article-body")

    published_at = ""
    if time_tag:
        raw_time = time_tag.get_text(strip=True)
        try:
            published_at = datetime.strptime(raw_time, "%Y/%m/%d %H:%M:%S").strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            published_at = raw_time

    paragraphs = (
        [
            p.get_text(strip=True)
            for p in body_tag.find_all("p")
            if "article-length" not in p.get("class", [])
        ]
        if body_tag
        else []
    )

    return {
        "source": "udn",
        "source_id": url,
        "title": title_tag.get_text(strip=True) if title_tag else "",
        "content": "\n".join(paragraphs),
        "url": url,
        "published_at": published_at,
    }


class PaywalledArticleError(Exception):
    """疑似付費牆/訂閱頁面,選到的不是真正的新聞內文。"""


def is_paywalled(content: str) -> bool:
    """content 裡有沒有混雜 UDN 付費牆的訂閱推銷文案,見 PAYWALL_MARKER 說明。"""
    return PAYWALL_MARKER in content


def fetch_article(url: str) -> dict:
    html = fetch_article_html(url)
    article = parse_article(html, url)
    if is_paywalled(article["content"]):
        raise PaywalledArticleError(f"疑似付費牆頁面,略過：{url}")
    return article
