"""把 LLM 訊號從資料庫匯出成可安全提交的數值 CSV。

為什麼需要這支程式
------------------
資料庫裡存了經濟日報 / Yahoo / 富途的文章全文(`documents.content`)以及
LLM 產生的摘要(`article_summaries.summary`)。前者有著作權,後者是衍生內容,
兩者都不應該提交進 public repo。

但如果什麼資料都不提交,別人(以及未來的你)就無法重現 IC 計算與回測分析,
repo 的可信度會下降。

解法是把昂貴且非決定性的那一步(LLM 分析)的**結果**快取下來,
只匯出「日期 + 數值」,不含任何文字內容:

    需要 Ollama、慢、每次結果會變
      爬蟲 → LLM 分析 → exports/llm_signals.csv
                                ↓
    不需要 Ollama、快、完全可重現
      llm_signals.csv → IC 計算 → 回測 → 報告

用法
----
    python scripts/export_signals.py inventory   # 盤點目前有多少資料
    python scripts/export_signals.py export      # 匯出數值訊號
"""

from __future__ import annotations

import csv
import os
import sqlite3
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "market_intel", "data", "market_intel.db")
EXPORT_DIR = os.path.join(BASE_DIR, "exports")
EXPORT_PATH = os.path.join(EXPORT_DIR, "llm_signals.csv")

# 規格允許的三個值以外一律視為無效,見 specs/signals.md。
# analyze_ollama.py 的 prompt 有要求只能輸出這三個詞,但實測模型會偏離
# (例如「中立偏多」),所以這裡做白名單驗證,不信任 prompt 層的約束。
SENTIMENT_SCORE = {
    "看多": 1.0,
    "中性": 0.0,
    "看空": -1.0,
}


def _connect() -> sqlite3.Connection:
    if not os.path.exists(DB_PATH):
        sys.exit(f"找不到資料庫:{DB_PATH}")
    return sqlite3.connect(DB_PATH)


def inventory() -> None:
    """盤點資料量——決定研究是否可行的第一步。"""
    conn = _connect()

    doc_count = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    fetch_days = conn.execute(
        "SELECT COUNT(DISTINCT substr(fetched_at, 1, 10)) FROM documents"
    ).fetchone()[0]
    pub_min, pub_max = conn.execute(
        "SELECT MIN(published_at), MAX(published_at) FROM documents"
    ).fetchone()

    runs = conn.execute(
        "SELECT created_at, days_window, document_count, sentiment "
        "FROM ollama_runs ORDER BY created_at"
    ).fetchall()

    valid_runs = [r for r in runs if r[3] in SENTIMENT_SCORE and r[2] > 0]
    run_days = {r[0][:10] for r in valid_runs}

    print("=" * 56)
    print("資料盤點")
    print("=" * 56)
    print(f"文章總數          : {doc_count}")
    print(f"不重複抓取日      : {fetch_days}")
    print(f"文章發布時間範圍  : {pub_min} ~ {pub_max}")
    print()
    print(f"LLM 執行次數      : {len(runs)}")
    print(f"  其中有效        : {len(valid_runs)}  (情緒值合規且 document_count > 0)")
    print(f"  不重複日期      : {len(run_days)}")
    print()

    if runs:
        print("逐筆明細:")
        for created_at, window, n_docs, sentiment in runs:
            flags = []
            if sentiment not in SENTIMENT_SCORE:
                flags.append(f"情緒值不合規:{sentiment!r}")
            if n_docs == 0:
                flags.append("無文章")
            mark = "  ⚠ " + "; ".join(flags) if flags else ""
            print(f"  {created_at[:16]}  window={window:>2}d  docs={n_docs:>3}  {sentiment}{mark}")
    print()

    n = len(run_days)
    print("-" * 56)
    if n < 30:
        print(f"結論:有效訊號日僅 {n} 天,遠不足以計算有統計意義的 IC。")
        print("     下一步是讓爬蟲與 LLM 分析每日排程執行以累積資料,")
        print("     而不是開始寫回測。")
    elif n < 60:
        print(f"結論:有效訊號日 {n} 天,可以先算 IC 看方向,但信賴區間會很寬,")
        print("     還不足以支撐 A/B/C/D 四組比較的結論。")
    else:
        print(f"結論:有效訊號日 {n} 天,可以開始計算 IC 並進行四組比較,")
        print("     報告中務必附上信賴區間與有效交易日數。")
    print("-" * 56)

    conn.close()


def export() -> None:
    """匯出數值訊號。不含 overview、摘要、文章內容等任何自由文字。"""
    conn = _connect()

    rows = conn.execute(
        "SELECT id, created_at, days_window, model, document_count, "
        "sentiment, duration_seconds FROM ollama_runs ORDER BY created_at"
    ).fetchall()

    os.makedirs(EXPORT_DIR, exist_ok=True)

    written = 0
    skipped = []
    with open(EXPORT_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "run_id", "date", "days_window", "model",
            "document_count", "sentiment_label", "sentiment_score",
            "duration_seconds",
        ])
        for run_id, created_at, window, model, n_docs, sentiment, duration in rows:
            if sentiment not in SENTIMENT_SCORE:
                skipped.append((created_at[:16], f"情緒值不合規:{sentiment!r}"))
                continue
            if n_docs == 0:
                skipped.append((created_at[:16], "無文章,訊號無意義"))
                continue
            writer.writerow([
                run_id, created_at[:10], window, model,
                n_docs, sentiment, SENTIMENT_SCORE[sentiment],
                round(duration, 2) if duration is not None else "",
            ])
            written += 1

    print(f"已匯出 {written} 筆 → {os.path.relpath(EXPORT_PATH, BASE_DIR)}")
    if skipped:
        print(f"略過 {len(skipped)} 筆:")
        for when, why in skipped:
            print(f"  {when}  {why}")
    print()
    print("此檔只含日期與數值,不含任何文章內容或 LLM 生成文字,可安全提交。")

    conn.close()


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "inventory"
    if command == "inventory":
        inventory()
    elif command == "export":
        export()
    else:
        sys.exit(f"未知指令:{command}(可用:inventory / export)")
