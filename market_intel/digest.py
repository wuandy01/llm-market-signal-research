from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import db


def build_digest(days: int = 14, source: str | None = None) -> str:
    """把過去 N 天的資料組成一份給 LLM 讀的 markdown 摘要。"""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")

    conn = db.get_connection()
    rows = db.query_since(conn, since, source=source)
    conn.close()

    lines = [f"# 過去 {days} 天市場資訊摘要（共 {len(rows)} 筆）\n"]
    for source_name, title, content, url, published_at in rows:
        lines.append(f"## [{source_name}] {title}")
        lines.append(f"時間：{published_at}　來源：{url}")
        if content:
            lines.append(content[:1000])
        lines.append("")
    return "\n".join(lines)
