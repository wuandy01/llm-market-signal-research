from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import requests

from . import config, db

# --- 逐篇摘要 ---

SUMMARY_PROMPT_TEMPLATE = """用一句話（不超過 40 字）摘要以下財經新聞的重點,只寫事實,
不要加任何評論或開場白,直接輸出摘要本身：

標題：{title}
內容：{content}
"""


def build_summary_prompt(title: str, content: str) -> str:
    # 內文截到 1500 字就夠模型抓重點,不用整篇塞進去——這一步刻意保持輸入很小
    return SUMMARY_PROMPT_TEMPLATE.format(title=title, content=content[:1500])


# --- 趨勢判斷（最終輸出，只有兩行）---

TREND_PROMPT_TEMPLATE = """你是市場分析師。根據以下過去 {days} 天的財經新聞摘要,判斷整體市場氛圍。

用繁體中文,只輸出以下兩行,不要加任何其他文字、不要解釋理由、不要在「傾向：」
後面加任何說明或標點：

範例輸出（格式必須完全比照,不要多加字,「傾向」後面就只有兩個字)：
總覽：AI基建資本支出攀升,黃金因避險需求走高,台股呈現分化格局
傾向：中性

新聞摘要：
---
{summaries}
---

再次提醒：只能輸出「總覽：」跟「傾向：」這兩行,「傾向：」後面必須恰好是
「看多」「看空」「中性」三個詞其中一個,不能有其他文字。
"""


def build_trend_prompt(summaries: list[str], days: int = 14) -> str:
    summaries_text = "\n".join(f"- {s}" for s in summaries if s)
    return TREND_PROMPT_TEMPLATE.format(days=days, summaries=summaries_text)


MAX_OVERVIEW_CHARS = 60
MAX_SENTIMENT_CHARS = 20


def _clip(text: str, max_chars: int) -> str:
    """實測 qwen3.5:9b 常常不理會 prompt 裡的字數限制,單靠文字指示不可靠,
    這裡在解析階段強制裁切,確保存進資料庫的東西一定是短的。"""
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip("，,、；;：:") + "…"


def parse_trend_response(text: str) -> dict:
    """解析『總覽：xxx / 傾向：xxx』兩行輸出,解析不到就回傳空字串,不拋例外。
    兩個欄位都會裁切到合理長度（見 _clip),不管模型有沒有乖乖照字數指示。"""
    overview = ""
    sentiment = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("總覽："):
            overview = line[len("總覽：") :].strip()
        elif line.startswith("傾向："):
            sentiment = line[len("傾向：") :].strip()
    return {
        "overview": _clip(overview, MAX_OVERVIEW_CHARS),
        "sentiment": _clip(sentiment, MAX_SENTIMENT_CHARS),
    }


# --- Ollama 呼叫層（含記憶體追蹤）---

NUM_PREDICT_SUMMARY = 100
NUM_CTX_SUMMARY = 2048

NUM_PREDICT_TREND = 200
CTX_STEPS = (2048, 4096, 8192, 16384, 32768)
CHARS_PER_TOKEN = 1.8

# 實測 qwen3.5:9b 在預設 temperature(Ollama 沒指定時通常是 0.8)下,常常不遵守
# prompt 裡的格式限制、摘要偶爾夾帶原文沒有的細節。這兩個任務(逐篇摘要、
# 趨勢判斷)都要求「死板照格式、只憑原文講事實」,不需要創造力,壓低
# temperature 換取穩定度是標準做法。裁判模型(validation.call_judge,底層
# 共用這個函式)一樣是「照量尺評分」的死板任務,同樣受惠,故訂在這裡讓兩邊
# 共用,不是只給被驗證模型用。
TEMPERATURE = 0.2


def estimate_num_ctx(prompt: str, num_predict: int) -> int:
    """跟 analyze.py 同樣的邏輯：依實際 prompt 長度找剛好夠用的 context 級距。"""
    needed_tokens = int(len(prompt) / CHARS_PER_TOKEN) + num_predict + 256
    for step in CTX_STEPS:
        if needed_tokens <= step:
            return step
    return CTX_STEPS[-1]


def get_ollama_memory_usage() -> dict:
    """查 Ollama 目前載入模型的記憶體用量（GET /api/ps)。查不到就回傳 0,不拋例外。"""
    try:
        resp = requests.get(f"{config.OLLAMA_HOST}/api/ps", timeout=10)
        resp.raise_for_status()
        models = resp.json().get("models", [])
        if not models:
            return {"size_bytes": 0, "size_vram_bytes": 0}
        m = models[0]
        return {"size_bytes": m.get("size", 0), "size_vram_bytes": m.get("size_vram", 0)}
    except Exception:
        return {"size_bytes": 0, "size_vram_bytes": 0}


def call_ollama(prompt: str, num_predict: int, num_ctx: int, model: str | None = None, timeout: int = 120) -> str:
    resp = requests.post(
        f"{config.OLLAMA_HOST}/api/generate",
        json={
            "model": model or config.OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "options": {"num_predict": num_predict, "num_ctx": num_ctx, "temperature": TEMPERATURE},
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()["response"]


# --- 整合流程 ---


def summarize_article(title: str, content: str) -> str:
    if not content:
        return title  # 沒內文（例如部分 futu 資料)就用標題頂著,總比整篇跳過好
    prompt = build_summary_prompt(title, content)
    return call_ollama(prompt, NUM_PREDICT_SUMMARY, NUM_CTX_SUMMARY).strip()


def run_ollama_analysis(days: int = 14, source: str | None = None) -> dict:
    """兩階段流程：
    1. 資料庫裡每一篇新聞先各自摘要成一句話（輸入小,context 固定用 2048 就夠)
    2. 把所有一句話摘要組成一份小很多的文字,丟給模型做最終趨勢判斷
    每一步都會查一次 Ollama 目前記憶體用量,取整個流程的峰值記錄下來。
    """
    conn = db.get_connection()
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    rows = db.query_since(conn, since, source=source)

    start = time.monotonic()
    peak_memory = 0
    peak_vram = 0

    def _track_peak() -> None:
        nonlocal peak_memory, peak_vram
        usage = get_ollama_memory_usage()
        peak_memory = max(peak_memory, usage["size_bytes"])
        peak_vram = max(peak_vram, usage["size_vram_bytes"])

    summaries: list[str] = []
    article_records: list[dict] = []  # 給 insert_article_summary 用(見 db.py)
    for src, title, content, url, _published_at in rows:
        try:
            summary = summarize_article(title, content)
        except Exception:
            summary = title  # 單篇摘要失敗就退回用標題,不中斷整個流程
        summaries.append(summary)
        article_records.append(
            {"source": src, "title": title, "content": content, "url": url, "summary": summary}
        )
        _track_peak()

    trend_prompt = build_trend_prompt(summaries, days=days)
    ctx = estimate_num_ctx(trend_prompt, NUM_PREDICT_TREND)
    raw_response = call_ollama(trend_prompt, NUM_PREDICT_TREND, ctx)
    _track_peak()

    parsed = parse_trend_response(raw_response)
    duration = time.monotonic() - start

    run_id = db.insert_ollama_run(
        conn,
        days_window=days,
        model=config.OLLAMA_MODEL,
        document_count=len(rows),
        overview=parsed["overview"],
        sentiment=parsed["sentiment"],
        raw_response=raw_response,
        duration_seconds=duration,
        peak_memory_bytes=peak_memory,
        peak_vram_bytes=peak_vram,
    )

    for record in article_records:
        try:
            db.insert_article_summary(conn, ollama_run_id=run_id, **record)
        except Exception:
            pass  # 單筆逐篇摘要寫入失敗不影響這次 run 已經算出的結果,跳過就好

    conn.close()

    return {
        "id": run_id,
        "overview": parsed["overview"],
        "sentiment": parsed["sentiment"],
        "document_count": len(rows),
        "duration_seconds": duration,
        "peak_memory_bytes": peak_memory,
        "peak_vram_bytes": peak_vram,
        "raw_response": raw_response,
    }
