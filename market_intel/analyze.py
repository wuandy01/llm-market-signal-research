from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import db
from .digest import build_digest

PROMPT_TEMPLATE = """你是一位專業的市場分析師。根據以下過去 {days} 天的財經新聞資料，判斷市場趨勢，
並用繁體中文以下列固定格式輸出分析（六個區塊都要有,不要增加其他區塊)。
整份輸出總長度不要超過 500 字,每個區塊只寫重點,不要展開解釋、不要重複同樣的內容：

## 總體市場氛圍
（樂觀/中性/悲觀,並說明理由,最多 2 句)

## 關鍵主題
（列出 3-5 個本期新聞反覆出現的主題,每項最多一行)

## 值得關注的個股/產業
（列出新聞中提到、值得留意的個股或產業,每項附最多一句話說明原因)

## 風險與不確定性
（列出可能影響趨勢判斷的風險因子,每項最多一行)

## 趨勢傾向參考（僅供參考,非投資建議)
（1. 傾向：偏多/中性/偏空 2. 對應參考態度：可考慮加碼關注/持有觀望/可考慮保守應對
3. 時間框架：未來 3-5 個交易日 4. 一句話理由。這只是根據新聞情緒做的粗略判斷,
不是嚴謹的量化模型,也不構成專業投資建議,務必附上這句聲明)

## 一句話結論
（對未來一週到一個月的趨勢,給一句精簡結論)

不要在結尾額外說明字數統計或格式是否符合規定,直接輸出六個區塊本身即可。

以下是新聞資料：
---
{digest}
---

再次提醒：無論上面新聞資料有多少則、內容多發散,你的輸出必須而且只能是
以下六個「##」標題區塊,不要自己發明其他標題或分類方式：
## 總體市場氛圍
## 關鍵主題
## 值得關注的個股/產業
## 風險與不確定性
## 趨勢傾向參考（僅供參考,非投資建議)
## 一句話結論
"""


def build_prompt(digest_text: str, days: int = 14) -> str:
    return PROMPT_TEMPLATE.format(days=days, digest=digest_text)


def prepare_analysis(days: int = 14, source: str | None = None) -> dict:
    """組出可以直接複製貼給 Claude 的完整 prompt,純粹組字串,**不呼叫任何模型、
    不寫入資料庫**。

    這個模組只負責組 prompt——自動打 API 的兩條路都在別的地方：本地 Ollama
    走 `analyze_ollama.py`（`ollama-analyze` 指令）;Claude 沒有 API 整合,
    設計上就是要讓使用者自己把這裡產生的 prompt 貼進 Claude 對話手動分析,
    看 [run.md](../specs/run.md) 的 `analyze` 指令說明有兩種具體下法。
    """
    digest_text = build_digest(days=days, source=source)

    conn = db.get_connection()
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    document_count = len(db.query_since(conn, since, source=source))
    conn.close()

    prompt = build_prompt(digest_text, days=days)
    return {"prompt": prompt, "document_count": document_count}
