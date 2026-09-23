# 富途牛牛（futu）規格

背景：`news.futunn.com` 列表頁跟文章頁都是前端渲染（Vue),原始 HTML 沒有
任何連結或內文,必須用無頭瀏覽器等 JS 執行完,再對渲染後的 HTML 解析。
這是三個來源裡最不穩定的一個,改版風險最高。

## parse_listing_html(html: str, limit: int = 20) -> list[dict]

輸入：`news.futunn.com/hk/main` 列表頁**渲染後**的完整 HTML（`page.content()` 取得,
不是原始 `curl` 拿到的那份 —— 原始 HTML 沒有連結)。
輸出：`[{"title": str, "url": str}, ...]`，最多 `limit` 筆,依出現順序。

行為：
- 標題容器：`h2.market-item__title`
- 連結：往上找最近的 `<a>` 祖先節點的 `href`；找不到則 `url` 為空字串
- 相對路徑 href 要補上 `https://news.futunn.com` 前綴

## parse_article_detail_html(html: str) -> dict

輸入：單篇文章頁**渲染後**的完整 HTML。
輸出：

| 欄位 | 型別 | 說明 |
|---|---|---|
| content | str | 正文段落以 `\n` join;找不到內文容器則為空字串 |
| published_at | str | `YYYY-MM-DDTHH:MM:SS`（UTC),來自 schema.org JSON-LD 的 `datePublished` |

行為：
- 內文容器：`div.trans_content`（"trans" = 簡轉繁的翻譯內容)
- 發布時間來源：`<script type="application/ld+json">` 裡 `NewsArticle` 物件的
  `datePublished`（ISO 8601 帶時區,需轉成 UTC)
- 找不到 JSON-LD 或解析失敗 → `published_at` 為空字串,由呼叫端決定要不要
  用抓取當下時間頂替

## 已知的不穩定因素（重構前踩過的坑)
1. 內文段落是非同步填入的,容器本身會先掛上 DOM 再填內容 —— **抓取時**
   （不是解析時)要等到容器裡真的有 `<p>` 才算就緒,否則會抓到空內文。
2. 共用同一個瀏覽器分頁連續 `goto()` 跳轉會有殘留狀態,導致每篇文章
   成功/失敗呈現詭異的規律交替。**每篇文章要開獨立分頁**。
   這兩點都在 `fetch_article_detail_html()`（抓取層)處理,不影響
   `parse_article_detail_html()`（純解析,不受這些問題影響)。
