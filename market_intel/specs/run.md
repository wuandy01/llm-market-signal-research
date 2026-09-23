# CLI 入口規格（run.py）

## 指令：scrape

```bash
python -m market_intel.run scrape [--limit N]
```

| 參數 | 預設值 | 說明 |
|---|---|---|
| --limit | 20 | 每個來源最多抓幾篇（三個來源共用同一個值,不能個別設定) |

行為：
1. 依序呼叫 udn / yahoo / futu 三個來源的 `fetch_articles()`（udn 是
   `fetch_article_links()` + 逐篇 `fetch_article()` 兩步),都傳入同一個 `limit`
2. 每筆結果呼叫 `db.upsert_document()` 存入,已存在的 `source_id` 會被跳過
3. 印出「新增 N 筆資料」,`N` 是這次執行實際新插入（非重複）的筆數
4. 任一來源失敗（例外)只印出 `[來源] 失敗: {錯誤訊息}`,不會中斷其他
   來源的爬取——這是刻意設計,不是遺漏 try/except

`--limit` 跟 scrape 頻率是互補關係：跑得越不頻繁,`limit` 應該設越高,
避免兩次執行間發布的文章超過 limit 而被漏掉（見 db.md 已知限制)。

## 指令：digest

```bash
python -m market_intel.run digest [--days N] [--source SOURCE] [--output [PATH]]
```

| 參數 | 預設值 | 說明 |
|---|---|---|
| --days | 14 | 往回抓幾天 |
| --source | None（全部) | `udn` / `yahoo` / `futu` 其中之一 |
| --output | None（印到 stdout) | 不接值→自動存到 `data/digests/digest_{時間}_{days}d_{source}.md`;接路徑→存到指定位置 |

行為：呼叫 `build_digest()`；沒給 `--output` 就印到 stdout,給了就寫檔並印出存檔路徑,兩者互斥（給了 `--output` 就不印全文到 stdout)。

## 指令：analyze

```bash
python -m market_intel.run analyze [--days N] [--source SOURCE] [--output [PATH]]
```

| 參數 | 預設值 | 說明 |
|---|---|---|
| --days | 14 | 往回抓幾天,傳給 `digest.build_digest()` |
| --source | None（全部) | 同 digest 指令 |
| --output | None（只印到 stdout) | 不接值→自動存到 `data/analyses/prompt_{時間}_{days}d_{source}.md`;接路徑→存到指定位置 |

行為：呼叫 `analyze.prepare_analysis()`,組出六區塊完整格式的 prompt（含新聞
摘要),印在畫面上（給了 `--output` 就額外存檔)。**這個指令不會呼叫任何模型、
不需要 `ollama serve`、也不寫入資料庫**——它只負責把 prompt 組好,實際分析
要靠使用者自己拿這段 prompt 去問 Claude。跟 Ollama 完全無關的自動化分析在
`ollama-analyze` 指令（見下)。

### 怎麼實際把 prompt 拿去問 Claude

拿到 `analyze` 印出來的 prompt 之後,有兩種下法：

- **互動式**（適合順便來回討論、追問細節)：把印出來的內容整段複製,貼進
  跟 Claude 的對話——可以是這個 Claude Code 對話本身,也可以是 claude.ai。
- **非互動式**（適合固定重複跑、寫進腳本比較不同時間點的判斷)：先用
  `--output` 存成檔案,再用 Claude Code CLI 的 `-p`（單次執行模式)把整個
  檔案內容當 prompt 帶進去：

  ```bash
  python -m market_intel.run analyze --days 7 --output
  claude -p "$(cat data/analyses/prompt_20260811_1200_7d_all.md)" \
    > data/analyses/analysis_20260811_1200_7d_all_claude.md
  ```

拿到 Claude 的回覆後,建議存成檔案（檔名帶 `_claude` 後綴,跟 `ollama-analyze`
的結果區分開來),方便之後互相比較。目前沒有指令能把 Claude 的回覆寫回
`analyses` 表,存檔案是目前的作法（細節見 [analyze.md](analyze.md) 已知限制)。

## 指令：analyses

```bash
python -m market_intel.run analyses [--limit N] [--show ID]
```

| 參數 | 預設值 | 說明 |
|---|---|---|
| --limit | 10 | 不加 `--show` 時,列出最近幾筆（只顯示 id、時間、模型、天數、筆數) |
| --show | None | 印出指定 id 那一筆的完整分析文字;有給這個參數就忽略 `--limit` |

用途：查看 `analyses` 表裡的歷史紀錄,不用另外裝 SQLite 工具或自己下 SQL。
**目前沒有指令會自動寫入這張表**——`analyze` 指令改成純手動流程後就不再
寫資料庫了（見上),這裡能查到的只會是改動前遺留的舊資料。

## 指令：ollama-analyze

```bash
python -m market_intel.run ollama-analyze [--days N] [--source SOURCE] [--output [PATH]]
```

| 參數 | 預設值 | 說明 |
|---|---|---|
| --days | 14 | 往回抓幾天 |
| --source | None（全部) | 同 digest 指令 |
| --output | None（只印到 stdout) | 不接值→自動存到 `data/analyses/ollama_{時間}_{days}d_{source}.md`;接路徑→存到指定位置 |

行為：呼叫 `analyze_ollama.run_ollama_analysis()`，印出「分析完成（第 N 筆,
涵蓋 M 筆新聞,耗時 X 秒)」+ 記憶體/VRAM 峰值,再印出「總覽」「傾向」兩行。
跟 `analyze` 指令一樣需要本地先跑 `ollama serve`,連線失敗會拋出例外中斷。
給了 `--output` 才會額外存檔（檔案內容包含總覽、傾向、模型名稱、耗時、
記憶體峰值),不給就只印在畫面上,跟 `digest`／`analyze` 兩個指令的
`--output` 行為一致。

這是**日常建議使用**的 Ollama 分析指令（跟 `analyze` 不同,`analyze` 是給
Claude 手動分析參考的六區塊完整格式)。

## 指令：ollama-runs

```bash
python -m market_intel.run ollama-runs [--limit N]
```

| 參數 | 預設值 | 說明 |
|---|---|---|
| --limit | 10 | 列出最近幾筆 |

用途：查看 `ollama-analyze` 的歷史紀錄，包含每次執行的耗時與記憶體峰值,
方便觀察記憶體用量有沒有隨資料量增加而膨脹。

## 指令：validate

```bash
python -m market_intel.run validate --id N
```

| 參數 | 預設值 | 說明 |
|---|---|---|
| --id | 必填,無預設 | 要驗證哪一筆 `ollama_runs` 的 id（`ollama-analyze` 印出來的那個 id) |

行為：呼叫 `validation.run_validation(ollama_run_id)`,對該次 `ollama-analyze`
產出的逐篇摘要做抽樣評分（依 source 分層抽 40%,見 [validation.md](validation.md)）,
印出抽樣篇數、忠實度（無幻覺比例)± 誤差邊際（95% 信心水準)。

跟 `ollama-analyze` 是兩個完全獨立、不會互相觸發的指令——`ollama-analyze`
跑完不會自動接著跑 `validate`,要自己看印出來的 id 再手動下第二個指令。
刻意不自動串接：驗證前要先卸載被驗證模型（`qwen3.5:9b`)、確認記憶體釋放,
才能載入裁判模型（`qwen2.5:14b-instruct`),這個模型切換有實質成本,不該
每次分析都強制多付這筆代價。

這個指令目前只印「忠實度」這個維度的彙總——`涵蓋重點`（1-5 分)、
`格式遵循` 兩個維度的評分一樣有存進 `validation_samples` 表,但還沒有
彙總/印出來,想看要另外用 `db.list_validation_samples()` 或直接查資料庫
（見 `data/explore_validation.py` 的 pandas 寫法示範)。

## 已知限制

- 沒有排程機制,`scrape` 要靠使用者手動執行或自行接上 cron/launchd
- `analyze` 指令只組 prompt、不自動送去給 Claude,也不會把 Claude 的回覆
  存回 `analyses` 表——這是刻意的（見上「怎麼實際把 prompt 拿去問 Claude」),
  不是漏做,但代表 `analyses` 指令目前查不到任何新產生的 Claude 分析結果
- `validate` 指令只彙總「忠實度」一個維度,`涵蓋重點`/`格式遵循` 兩個維度
  目前沒有對應的 CLI 彙總輸出（見上)
