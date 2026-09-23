# LLM 趨勢分析規格（analyze.py）

## 目的

把 `digest.py` 產生的過去 N 天新聞摘要,組成固定格式的 prompt,交給使用者
**手動貼給 Claude** 做市場趨勢判斷（六個區塊完整格式,見下)。

這個模組**不呼叫任何模型、不寫入資料庫**,純粹是 prompt 產生器——本地
Ollama 的自動化分析走另一支獨立模組 `analyze_ollama.py`（`ollama-analyze`
指令,見 [analyze_ollama.md](analyze_ollama.md)),兩條路互不依賴、各自維護
自己的 Ollama 呼叫邏輯。`analyze.py` 沒有串接任何 LLM API,不需要 `ollama
serve`,也不需要任何 API key——怎麼實際把 prompt 拿去問 Claude,見
[run.md](run.md) 的 `analyze` 指令說明。

## build_prompt(digest_text: str, days: int = 14) -> str

輸入：`digest.build_digest()` 產生的 markdown 摘要文字、天數。
輸出：完整的 prompt 字串,純函式,不呼叫任何網路/模型。

輸出格式固定六個區塊（不多不少)：
1. 總體市場氛圍
2. 關鍵主題
3. 值得關注的個股/產業
4. 風險與不確定性
5. 趨勢傾向參考（僅供參考,非投資建議)——偏多/中性/偏空 + 參考態度 +
   時間框架（未來 3-5 個交易日)+ 一句話理由,並**強制要求**模型附上
   「不構成專業投資建議」的聲明。這是刻意選擇「偏多/偏空」而不是
   「買入/賣出」這種命令式字眼——本質上只是新聞情緒的粗略判斷,不是
   嚴謹的量化模型,用偏多/偏空更貼近它實際能做到的事。
6. 一句話結論

固定格式的理由：每次分析輸出結構一致,方便日後跨時間點比對（例如
「上週判斷偏多,這週判斷轉為中性」),而不是每次自由發揮、格式不一致。

實測踩過的坑：14 天份新聞 digest 通常有五、六萬字元,直接把格式要求放在
prompt 開頭,模型常常完全不理會、自己發明一套分類方式（因為開頭的指示被
後面一大段新聞內容「稀釋」掉了)。因此 `build_prompt` 會把六個標題**在
prompt 結尾再重複一次**,緊接在新聞資料後面、生成開始之前,大幅提高格式
遵守率。

## prepare_analysis(days: int = 14, source: str | None = None) -> dict

行為順序：
1. `digest.build_digest(days, source)` 拿摘要文字
2. `db.query_since()` 算出這次分析涵蓋的新聞筆數（`document_count`）
3. `build_prompt()` 組 prompt
4. 回傳 `{"prompt": str, "document_count": int}`——**到此為止,不再往下**。
   沒有呼叫模型、沒有寫資料庫,剩下的「把 prompt 拿去問 Claude、看回覆」
   全部是使用者手動完成的步驟

跟舊版 `run_analysis()` 的差異：舊版第 4、5 步是「打本地 Ollama API 取得
結果」+「存進 `analyses` 表」,兩者都拿掉了——本地 Ollama 的自動化分析
已經完全交給 `analyze_ollama.py`,這裡不重複做,也避免兩套 Ollama 呼叫邏輯
各自維護、容易兜不起來。

不寫單元測試涵蓋這個函式對「呼叫 Claude」這件事本身——因為根本沒有呼叫,
純粹是 `build_digest()` + `build_prompt()` 兩個已測試函式的組合,呼叫端
(`run.py`)手動驗證輸出格式即可。

## analyses 表 schema（定義在 db.py,目前沒有寫入路徑）

| 欄位 | 型別 | 說明 |
|---|---|---|
| id | INTEGER | 主鍵 |
| created_at | TEXT | 分析執行時間（UTC ISO） |
| days_window | INTEGER | 這次分析涵蓋的天數 |
| model | TEXT | 使用的模型名稱 |
| document_count | INTEGER | 這次分析涵蓋的新聞筆數 |
| output_text | TEXT | LLM 輸出的完整分析文字（含 markdown 標題) |

`db.insert_analysis()` / `list_analyses()` / `get_analysis()` 都還在,
`run.py` 的 `analyses` 指令也還能查——但目前沒有任何程式碼會自動寫入這張表
（改動前是 `run_analysis()` 在寫,現在 `prepare_analysis()` 不寫了)。
把 Claude 回覆存起來的目前做法是存成檔案（`data/analyses/` 底下,檔名帶
`_claude` 之類的後綴區分模型來源),不經過這張表——見已知限制。

## 已知限制

- Claude 回覆的內容是否符合 `build_prompt` 要求的六區塊格式,完全取決於
  Claude 是否照指示輸出,程式不驗證、不重試——這本來就是設計上不自動化
  的部分,人工核對即可
- `analyses` 表目前沒有寫入路徑（見上）,`analyses` 指令能查到的只會是
  改動前遺留的舊資料,不會再新增。如果之後想讓 Claude 的分析結果也能
  被 `analyses` 指令查到,需要另外做一個「把回覆貼回來存進資料庫」的
  指令,目前還沒做,先用存檔案的方式頂著
- 每次都是獨立對話,不記得上次分析結果,無法做「延續上次判斷」這種
  多輪對話
- 「趨勢傾向參考」是根據新聞情緒的粗略判斷,不是量化模型,也沒有接
  任何實際價格資料做驗證——不應該當作真正的投資依據,這也是為什麼
  prompt 強制要求附上免責聲明
