# Ollama 專用輕量分析規格（analyze_ollama.py）

## 目的

`analyze.py`（六區塊格式)是給 Claude 手動分析用的完整版規格,不是給 Ollama 用的
——Ollama 這種本機小模型撐不住那種規模的 prompt（見 `analyze.md` 已知限制)。
這支檔案是**專門為 Ollama 設計**的簡化版分析流程,兩個核心差異：

1. **輸出極簡**：只有「一句話總覽」+「看多/看空/中性」兩行,不是六區塊
2. **兩階段流程**：先把每篇新聞各自壓成一句話摘要,再用這些摘要（比原始
   digest 小非常多)做最終判斷——不是把整份 digest 直接塞給模型

`digest.py` 完全不受影響,繼續給 Claude 手動分析用。

## 為什麼要兩階段（不是直接沿用 digest.py 的完整摘要)

`analyze.py` 踩過的坑：14 天份 digest 常常有五、六萬字元,要撐得下這種規模,
`num_ctx` 得開到 32768,實測佔用 7GB 記憶體。兩階段流程把「大 prompt」拆成
「很多次小 prompt」：

- 逐篇摘要：每次輸入只有一篇新聞（截到 1500 字),context 固定用 2048 就夠,
  單次記憶體佔用小很多
- 最終判斷：輸入是全部摘要句子組成的短文字（66 篇新聞大約只有 3000-4000
  字元,比原始 digest 少了十幾倍),`num_ctx` 通常落在 4096 或 8192 就夠

代價是次數變多（N 篇新聞 = N+1 次 Ollama 呼叫),總時間可能比單次大 prompt
更長,但每一次呼叫的記憶體峰值大幅降低,對 16GB 記憶體的機器比較友善。

## build_summary_prompt(title: str, content: str) -> str

純函式。輸入標題與內文（內文截到 1500 字),輸出叫模型「用一句話（不超過
40 字)摘要重點,只寫事實不要評論」的 prompt。

## build_trend_prompt(summaries: list[str], days: int = 14) -> str

純函式。輸入一串已經摘要好的句子、天數,輸出要求模型只回傳固定兩行格式的
prompt：

```
總覽：（一句話市場總覽,不超過 50 字)
傾向：（看多 或 看空 或 中性,三選一)
```

跟 `analyze.py` 一樣的教訓：格式要求會在結尾重複一次,避免被前面的內容稀釋。

## parse_trend_response(text: str) -> dict

純函式。解析模型輸出的「總覽：xxx / 傾向：xxx」兩行,回傳
`{"overview": str, "sentiment": str}`。解析不到對應行就回傳空字串,不拋例外
——模型沒有乖乖照格式輸出時,程式不應該中斷,由使用者自己判斷這筆結果能不能用。

## get_ollama_memory_usage() -> dict

呼叫 Ollama 的 `GET /api/ps`（回傳目前載入模型的清單與各自的 `size`/
`size_vram`),取第一個（通常也只有一個)模型的用量,回傳
`{"size_bytes": int, "size_vram_bytes": int}`。查詢失敗（例如 Ollama 沒在跑)
回傳全 0,不拋例外——記憶體追蹤本身失敗不該讓整個分析流程掛掉。

在 Apple Silicon 的統一記憶體架構下,`size` 跟 `size_vram` 通常數值相同,
因為 GPU 跟一般記憶體共用同一個池子。

## run_ollama_analysis(days: int = 14, source: str | None = None) -> dict

行為順序：
1. `db.query_since()` 取出時間區間內的所有文件（source, title, content, url, published_at)
2. 逐篇呼叫 `summarize_article()`（內部呼叫 Ollama),每篇成功或失敗後都呼叫
   `get_ollama_memory_usage()` 更新記憶體峰值紀錄——單篇摘要失敗不中斷整個
   流程,退回用標題頂替該篇摘要
3. 把所有摘要組成 `build_trend_prompt()`,呼叫 Ollama 做最終判斷,同樣更新
   一次記憶體峰值
4. `parse_trend_response()` 解析結果
5. `db.insert_ollama_run()` 存進資料庫
6. 回傳 `{"id", "overview", "sentiment", "document_count", "duration_seconds",
   "peak_memory_bytes", "peak_vram_bytes", "raw_response"}`

## ollama_runs 表 schema（定義在 db.py）

| 欄位 | 型別 | 說明 |
|---|---|---|
| id | INTEGER | 主鍵 |
| created_at | TEXT | 執行時間（UTC ISO） |
| days_window | INTEGER | 涵蓋天數 |
| model | TEXT | 使用的模型名稱 |
| document_count | INTEGER | 涵蓋的新聞筆數 |
| overview | TEXT | 一句話市場總覽 |
| sentiment | TEXT | 看多/看空/中性 |
| raw_response | TEXT | 模型最終判斷那一步的完整原始輸出,`overview`/`sentiment` 都是從這裡解析出來的——格式跑掉時可以回頭查這欄除錯 |
| duration_seconds | REAL | 整個流程（逐篇摘要+最終判斷)總耗時 |
| peak_memory_bytes | INTEGER | 整個流程中 Ollama 記憶體用量峰值 |
| peak_vram_bytes | INTEGER | 整個流程中 Ollama VRAM 用量峰值 |

## 已知限制

- 逐篇摘要是序列執行（一篇一篇來,不是平行),新聞筆數多時總耗時會拉長；
  沒有做平行化,因為同一時間對同一個 Ollama 模型送多個請求不一定能真的
  平行處理,還可能互相排隊
- `summarize_article()` 對沒有內文的文件（例如某些 futu 資料只有標題)
  直接用標題頂替,不會特別標註「這篇沒有真的被摘要過」
- `sentiment` 欄位不驗證是否真的是「看多/看空/中性」三選一之一——如果
  模型亂填,程式照樣存進資料庫,由使用者自己判斷
