"""驗證結果覆核模組（三支解耦程式的第 3 支）。

跟前兩支的分工：
    1. 消化市場、輸出   → analyze_ollama.run_ollama_analysis()（已完成）
    2. 評分 → 存入資料表 → validation.run_validation()（已完成)
    3. 撈資料表 → 低分給 log → 就是這支檔案

這支只做「讀」跟「篩」,不重新呼叫任何模型,也不寫回資料庫——單純把
validation_samples 裡分數不好看的樣本挑出來,寫成人看得懂的 log,方便
之後人工抽查（呼應 specs/validation.md「已知限制」提到的：LLM-as-judge
本身也可能錯,需要定期人工抽查,不能全自動就不管）。

評分公式（0~100 分,直接沿用 validation.sample_is_accurate() 的判斷邏輯,
只是把 True/False 換成連續分數,不是另外發明一套標準）：
    忠實度 Fail          → 0 分
    忠實度 Pass          → 涵蓋重點(1~5) × 20 分
    任一欄解析失敗(None)  → None,排除,不硬算成 0 分

跟 RELEVANCE_PASS_THRESHOLD 是同一種「主觀取捨,先訂一個看起來合理的值,
之後覺得太鬆/太嚴再調」的做法,不是統計方法反推出來的。
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime

from . import config, db

# 低於這個分數就寫進 log——跟 RELEVANCE_PASS_THRESHOLD 一樣是主觀取捨,
# 之後覺得太鬆/太嚴可以直接調這個常數。
SCORE_LOG_THRESHOLD = 80

LOG_DIR = os.path.join(config.BASE_DIR, "data", "logs")


def sample_score(faithfulness: str | None, relevance: int | None) -> int | None:
    """把單筆裁判評分換算成 0~100 分,見檔案最上面的公式說明。

    faithfulness 或 relevance 任一個是 None,回傳 None——不能當成 0 分去
    硬算,「裁判沒講清楚」跟「模型真的做錯了」是不同的事,這個原則跟
    validation.sample_is_accurate() 一致,不要每個模組各自定義一套。
    """
    if faithfulness is None or relevance is None:
        return None
    if faithfulness == "Pass":
        return relevance * 20
    return 0


def find_low_score_samples(
    conn: sqlite3.Connection, ollama_run_id: int, threshold: int = SCORE_LOG_THRESHOLD
) -> list[dict]:
    """撈出指定 run 裡,分數低於 threshold 的樣本(含解析失敗的 None,一併
    列入——分數算不出來本身就值得人工看一眼,不該被悄悄跳過)。

    conn 由呼叫端(run_review_log)開好傳進來,這裡不自己開連線——
    比照 db.py 其他函式的慣例(list_validation_samples 等都吃 conn),
    也避免像骨架版那樣,呼叫端開了 conn 卻沒有真的傳下來的死碼。
    """
    rows = db.list_validation_samples(conn, ollama_run_id)

    flagged: list[dict] = []
    for row in rows:
        source, document_ref, model_output, judge_model, judge_faithfulness, judge_relevance, judge_format_ok, judge_reasoning = row
        score = sample_score(judge_faithfulness, judge_relevance)
        if score is None or score < threshold:
            flagged.append(
                {
                    "source": source,
                    "document_ref": document_ref,
                    "model_output": model_output,
                    "judge_reasoning": judge_reasoning,
                    "score": score,
                }
            )
    return flagged


def format_log_line(sample: dict) -> str:
    """把一筆待記錄的樣本格式化成一行 log 文字。"""
    score_text = "解析失敗" if sample["score"] is None else f"{sample['score']}分"
    return (
        f"[{sample['source']}] {score_text}\t"
        f"url={sample['document_ref']}\t"
        f"摘要：{sample['model_output']}\t"
        f"理由：{sample['judge_reasoning']}"
    )


def write_log(samples: list[dict], ollama_run_id: int) -> str:
    """把 samples 寫成一個 log 檔,回傳檔案路徑。

    比照 run.py 的 DIGESTS_DIR/ANALYSES_DIR 存法：檔名帶 run id 跟時間戳,
    存在 LOG_DIR 底下,目錄不存在就先建。
    """
    os.makedirs(LOG_DIR, exist_ok=True)
    date_str = datetime.now().strftime("%Y%m%d_%H%M")
    path = os.path.join(LOG_DIR, f"review_{ollama_run_id}_{date_str}.log")

    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# ollama_run_id={ollama_run_id} 覆核結果，共 {len(samples)} 筆低分/解析失敗\n\n")
        for sample in samples:
            f.write(format_log_line(sample) + "\n")

    return path


def run_review_log(ollama_run_id: int, threshold: int = SCORE_LOG_THRESHOLD) -> dict:
    """對外入口：串起上面三個函式,回傳摘要資訊。"""
    conn = db.get_connection()
    low_score_samples = find_low_score_samples(conn, ollama_run_id, threshold=threshold)
    conn.close()

    if not low_score_samples:
        return {"ollama_run_id": ollama_run_id, "flagged": 0, "log_path": None}

    log_path = write_log(low_score_samples, ollama_run_id)
    return {"ollama_run_id": ollama_run_id, "flagged": len(low_score_samples), "log_path": log_path}
