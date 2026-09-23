from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    source_id TEXT NOT NULL UNIQUE,
    title TEXT,
    content TEXT,
    url TEXT,
    published_at TEXT,
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    days_window INTEGER NOT NULL,
    model TEXT NOT NULL,
    document_count INTEGER NOT NULL,
    output_text TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ollama_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    days_window INTEGER NOT NULL,
    model TEXT NOT NULL,
    document_count INTEGER NOT NULL,
    overview TEXT,
    sentiment TEXT,
    raw_response TEXT,
    duration_seconds REAL,
    peak_memory_bytes INTEGER,
    peak_vram_bytes INTEGER
);

-- 驗證模組（抽樣評分法,見 specs/validation.md）用的兩張表

CREATE TABLE IF NOT EXISTS article_summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ollama_run_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    title TEXT,
    content TEXT,
    url TEXT,
    summary TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS validation_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ollama_run_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    document_ref TEXT,
    model_output TEXT,
    judge_model TEXT NOT NULL,
    judge_faithfulness TEXT,
    judge_relevance INTEGER,
    judge_format_ok TEXT,
    judge_reasoning TEXT,
    raw_response TEXT,
    created_at TEXT NOT NULL
);
"""


def get_connection() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.executescript(SCHEMA)
    return conn


def upsert_document(
    conn: sqlite3.Connection,
    *,
    source: str,
    source_id: str,
    title: str,
    content: str,
    url: str,
    published_at: str,
) -> bool:
    """插入一筆資料；source_id 已存在就跳過。回傳是否為新插入。"""
    try:
        conn.execute(
            "INSERT INTO documents (source, source_id, title, content, url, published_at, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (source, source_id, title, content, url, published_at, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False


def query_since(conn: sqlite3.Connection, since_iso: str, source: str | None = None):
    if source:
        cur = conn.execute(
            "SELECT source, title, content, url, published_at FROM documents "
            "WHERE published_at >= ? AND source = ? ORDER BY published_at DESC",
            (since_iso, source),
        )
    else:
        cur = conn.execute(
            "SELECT source, title, content, url, published_at FROM documents "
            "WHERE published_at >= ? ORDER BY published_at DESC",
            (since_iso,),
        )
    return cur.fetchall()


def insert_analysis(
    conn: sqlite3.Connection,
    *,
    days_window: int,
    model: str,
    document_count: int,
    output_text: str,
) -> int:
    cur = conn.execute(
        "INSERT INTO analyses (created_at, days_window, model, document_count, output_text) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
            days_window,
            model,
            document_count,
            output_text,
        ),
    )
    conn.commit()
    return cur.lastrowid


def list_analyses(conn: sqlite3.Connection, limit: int = 10):
    cur = conn.execute(
        "SELECT id, created_at, days_window, model, document_count FROM analyses "
        "ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    return cur.fetchall()


def get_analysis(conn: sqlite3.Connection, analysis_id: int):
    cur = conn.execute(
        "SELECT id, created_at, days_window, model, document_count, output_text "
        "FROM analyses WHERE id = ?",
        (analysis_id,),
    )
    return cur.fetchone()


def insert_ollama_run(
    conn: sqlite3.Connection,
    *,
    days_window: int,
    model: str,
    document_count: int,
    overview: str,
    sentiment: str,
    raw_response: str,
    duration_seconds: float,
    peak_memory_bytes: int,
    peak_vram_bytes: int,
) -> int:
    cur = conn.execute(
        "INSERT INTO ollama_runs "
        "(created_at, days_window, model, document_count, overview, sentiment, "
        "raw_response, duration_seconds, peak_memory_bytes, peak_vram_bytes) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
            days_window,
            model,
            document_count,
            overview,
            sentiment,
            raw_response,
            duration_seconds,
            peak_memory_bytes,
            peak_vram_bytes,
        ),
    )
    conn.commit()
    return cur.lastrowid


def list_ollama_runs(conn: sqlite3.Connection, limit: int = 10):
    cur = conn.execute(
        "SELECT id, created_at, days_window, document_count, overview, sentiment, "
        "duration_seconds, peak_memory_bytes, peak_vram_bytes "
        "FROM ollama_runs ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    return cur.fetchall()


# --- 驗證模組（抽樣評分法,見 specs/validation.md）---
#
# 別忘了：要讓 article_summaries 真的被寫入,analyze_ollama.run_ollama_analysis()
# 的逐篇摘要迴圈裡也要加一行呼叫 insert_article_summary()——這個改動要你自己
# 去 analyze_ollama.py 加,這裡不代你動那個檔案。


def insert_article_summary(
    conn: sqlite3.Connection,
    *,
    ollama_run_id: int,
    source: str,
    title: str,
    content: str,
    url: str,
    summary: str,
) -> int:
    """存一筆逐篇摘要,對應到某次 ollama_run。"""
    cur = conn.execute(
        "INSERT INTO article_summaries "
        "(ollama_run_id, source, title, content, url, summary, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            ollama_run_id,
            source,
            title,
            content,
            url,
            summary,
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
        ),
    )
    conn.commit()
    return cur.lastrowid


def list_article_summaries_for_run(conn: sqlite3.Connection, ollama_run_id: int):
    """撈出某次 run 存下的所有逐篇摘要——validation.py 抽樣要用這個當母體。"""
    cur = conn.execute(
        "SELECT id, source, title, content, url, summary FROM article_summaries "
        "WHERE ollama_run_id = ? ORDER BY id",
        (ollama_run_id,),
    )
    return cur.fetchall()


def insert_validation_sample(
    conn: sqlite3.Connection,
    *,
    ollama_run_id: int,
    source: str,
    document_ref: str,
    model_output: str,
    judge_model: str,
    judge_faithfulness: str,
    judge_relevance: int,
    judge_format_ok: str,
    judge_reasoning: str,
    raw_response: str,
) -> int:
    """存一筆裁判評分結果。

    raw_response 是裁判的完整原始輸出——即使解析（parse_judge_response)
    成功,還是把原始文字存下來,不是只存解析後的欄位。這是踩過
    `judge_relevance` 偶爾解析成 None 的坑之後補的：解析失敗當下很難重現
    （裁判模型本身有隨機性,同樣輸入重跑不一定會再犯同樣的格式偏差),
    有原始文字才能事後查到底是「裁判沒輸出那一行」還是「輸出了但格式跑掉」。
    """
    cur = conn.execute(
        "INSERT INTO validation_samples "
        "(ollama_run_id, source, document_ref, model_output, judge_model, "
        "judge_faithfulness, judge_relevance, judge_format_ok, judge_reasoning, "
        "raw_response, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            ollama_run_id,
            source,
            document_ref,
            model_output,
            judge_model,
            judge_faithfulness,
            judge_relevance,
            judge_format_ok,
            judge_reasoning,
            raw_response,
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
        ),
    )
    conn.commit()
    return cur.lastrowid


def list_validation_samples(conn: sqlite3.Connection, ollama_run_id: int):
    """撈出某次 run 的所有驗證評分結果,給 validation.py 的統計彙總層用。"""
    cur = conn.execute(
        "SELECT source, document_ref, model_output, judge_model, judge_faithfulness, "
        "judge_relevance, judge_format_ok, judge_reasoning FROM validation_samples "
        "WHERE ollama_run_id = ? ORDER BY id",
        (ollama_run_id,),
    )
    return cur.fetchall()
