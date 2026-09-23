# 經濟日報（udn）規格

## parse_article_links(html: str, limit: int = 20) -> list[str]

輸入：`money.udn.com/money/index` 首頁的完整 HTML。
輸出：文章網址列表（`https://money.udn.com/money/story/{channel}/{id}` 格式),依出現順序、去重複、最多 `limit` 筆。

行為：
- 忽略不符合 `/money/story/{數字}/{數字}` 格式的連結（廣告、分類頁等）。
- 同一篇文章在頁面出現多次只算一次。

## parse_article(html: str, url: str) -> dict

輸入：單篇文章頁的完整 HTML,以及該文章的網址。
輸出：dict，固定欄位：

| 欄位 | 型別 | 說明 |
|---|---|---|
| source | str | 固定為 `"udn"` |
| source_id | str | 等於傳入的 url |
| title | str | 文章標題,找不到則為空字串 |
| content | str | 正文段落以 `\n` join,找不到內文容器則為空字串 |
| url | str | 等於傳入的 url |
| published_at | str | `YYYY-MM-DDTHH:MM:SS` 格式;若原始時間格式無法解析,退回原始字串 |

已知情境（UDN 不同版面用不同樣板)：
1. 一般新聞版型：內文容器是 `div.story__content`
2. 證券/店頭市場版型：內文容器是 `section#article-body`
3. 內文段落中若有 `class="article-length"`（字數統計)要排除,不算正文
4. 找不到標題/內文容器 → 回傳空字串,不拋例外
