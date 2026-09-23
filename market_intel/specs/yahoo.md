# Yahoo Finance 規格

背景：`tw.stock.yahoo.com/news` 是前端 SPA,原始 HTML 沒有任何新聞內容,
必須攔截它背後打的內部 API（`_td-stock/api/resource`,POST 回傳 JSON)。

## parse_stream_response(data: dict) -> list[dict]

輸入：該內部 API 回傳的原始 JSON（結構：`{"g0": {"data": {"stream_items": [...]}}}`）。
輸出：article dict list，固定欄位：

| 欄位 | 型別 | 說明 |
|---|---|---|
| source | str | 固定為 `"yahoo"` |
| source_id | str | 該則新聞的 url,沒有的話用 id |
| title | str | 新聞標題 |
| content | str | 新聞摘要（`summary` 欄位),不是全文 |
| url | str | 新聞連結 |
| published_at | str | 由 `pubtime`（epoch 毫秒)轉換成 `YYYY-MM-DDTHH:MM:SS`（UTC) |

行為：
- `stream_items` 裡 `type` 不是 `"article"` 的項目（例如 `"ad"` 廣告)要跳過。
- 找不到 `pubtime` 時 `published_at` 為空字串,不拋例外。
- `data` 裡可能有多個 group（目前觀察到的 key 是 `g0`),要全部遍歷。

## 已知限制
只有摘要（約 100~200 字),沒有全文。要看全文必須另外對每則新聞的 url
做一次頁面請求,目前未實作（yahoo 全文頁面尚未確認是否為 SPA)。
