# 市場情報爬蟲系統 規格總覽

## 目的

定期從多個財經資訊來源爬取內容，統一存進單一資料庫，再依時間區間組成
給 LLM 讀的摘要，用途是輔助判斷未來一週到一個月的市場趨勢。這是**批次
爬取**（手動或排程執行一次、抓一批資料），不是即時串流。

## 資料來源與現況

| 來源 | 狀態 | 內容完整度 |
|---|---|---|
| 經濟日報（udn） | 完成 | 全文 |
| Yahoo Finance | 完成 | 摘要（非全文，見 [udn.md](udn.md) 之外的 [yahoo.md](yahoo.md) 已知限制） |
| 富途牛牛（futu） | 完成，但三者中最不穩定 | 全文 |
| X（Twitter） | 未實作 | — |

## 架構：三層,每個來源模組都遵守同樣的介面約定

```
fetch_*(...)   網路 I/O 層,回傳原始 HTML/JSON,不做任何解析判斷
parse_*(...)   純函式層,輸入 HTML/JSON,輸出統一格式的 dict,不碰網路
fetch_articles(limit)  對外唯一入口,組合以上兩層,回傳 list[dict]
```

`fetch_articles()` 回傳的每個 dict,不論來源差異,一律包含以下欄位（統一介面,
是 db.py / digest.py 能夠不管來源差異、一視同仁處理的關鍵)：

| 欄位 | 型別 | 說明 |
|---|---|---|
| source | str | `"udn"` / `"yahoo"` / `"futu"` |
| source_id | str | 去重複用的唯一鍵（通常是 url） |
| title | str | 標題 |
| content | str | 正文或摘要,找不到則為空字串,**不可為 None** |
| url | str | 原文連結 |
| published_at | str | `"YYYY-MM-DDTHH:MM:SS"`（UTC),找不到則為空字串 |

個別來源的解析細節、已知的樣板差異與不穩定因素,各自獨立成 spec：
- [udn.md](udn.md)
- [yahoo.md](yahoo.md)
- [futu.md](futu.md)

儲存與輸出層：
- [db.md](db.md) — SQLite 儲存層
- [digest.md](digest.md) — LLM 摘要產生（給 Claude 手動分析用,格式不動)
- [analyze.md](analyze.md) — 六區塊完整分析規格,只組 prompt、不呼叫任何
  模型,交給使用者手動貼給 Claude 分析（不打 Ollama——本地 Ollama 的自動化
  完全走下面 `analyze_ollama.py`,兩者互不依賴)
- [analyze_ollama.md](analyze_ollama.md) — **Ollama 專用**輕量分析：兩階段
  （逐篇摘要→趨勢判斷),輸出只有一句話總覽+看多/看空/中性,並追蹤每次
  執行的記憶體/VRAM 峰值
- [run.md](run.md) — CLI 入口
- [validation.md](validation.md) — LLM 分析輸出驗證規格：抽樣評分法,
  用另一個模型當裁判評估輸出忠實度,目前只有方法論,尚未實作

## 非目標（Non-goals）

- 不是即時爬蟲,沒有排程機制（排程請用 cron/launchd 另外設定,不在本系統範圍內）
- 不做情緒分析、關鍵字標記、股票代碼自動辨識——digest 只做時間排序跟格式化,
  分析交給下游的 LLM
- 不處理登入/付費牆內容（UDN 的 VIP 文章能抓到標題但抓不到內文,屬正常現象,
  不是 bug）

## 錯誤處理原則

單一來源、單一文章失敗不應中斷整個 scrape 流程。`run.py` 的 `scrape_all()`
對每個來源獨立 try/except,失敗只印訊息、跳過,不影響其他來源繼續執行。
`parse_*` 純函式遇到解析不到的內容一律回傳空字串,不拋例外——例外只允許
發生在 `fetch_*` 網路層（連線失敗、逾時等)。

## 資料流程（一次 scrape 的完整路徑）

```
sources/*.fetch_articles()
    → list[dict]（統一格式)
    → db.upsert_document()（source_id 重複則跳過)
    → market_intel.db 的 documents 表

digest.build_digest(days, source)
    → db.query_since()
    → 組成 markdown
    → 印到 stdout / 導向檔案 / 直接當 LLM prompt 使用

analyze.prepare_analysis(days, source)  ——手動用,六區塊完整格式
    → digest.build_digest()（拿摘要文字)
    → analyze.build_prompt()（組固定格式的 prompt)
    → 到此結束,回傳 prompt 字串,不呼叫模型、不寫資料庫
    → （使用者手動）把 prompt 貼給 Claude,或用 `claude -p` 帶入檔案,見 run.md

analyze_ollama.run_ollama_analysis(days, source)  ——Ollama 日常用,輕量兩階段
    → db.query_since()（直接查文件,不經過 digest.py)
    → 逐篇 summarize_article()（N 次小 prompt,各自查一次記憶體用量)
    → build_trend_prompt()（組合所有摘要句)
    → call_ollama()（一次判斷,輸出只有總覽+傾向兩行)
    → db.insert_ollama_run()（存進 ollama_runs 表,含記憶體峰值)
```

## 待規劃項目（尚未寫 spec,不要直接動工)

- X（Twitter）資料來源整合
- Yahoo 全文擷取（目前只有摘要)
- digest 輸出依股票代碼/主題分組
- 排程自動化（cron/launchd 設定方式)
