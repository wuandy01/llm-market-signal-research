# 儲存層規格（db.py）

## 資料表 documents

| 欄位 | SQL 型別 | 限制 | 說明 |
|---|---|---|---|
| id | INTEGER | PRIMARY KEY AUTOINCREMENT | |
| source | TEXT | NOT NULL | `"udn"` / `"yahoo"` / `"futu"` |
| source_id | TEXT | NOT NULL UNIQUE | 去重複鍵,通常是原文 url |
| title | TEXT | | |
| content | TEXT | | |
| url | TEXT | | |
| published_at | TEXT | | ISO 格式 `"YYYY-MM-DDTHH:MM:SS"`（UTC);可能為空字串 |
| fetched_at | TEXT | NOT NULL | 這筆資料被存入的時間,由 `upsert_document` 自動填入,呼叫端不會也不應該傳入 |

## get_connection() -> Connection

- 若 `data/` 目錄不存在會自動建立
- 每次呼叫都會執行一次 `CREATE TABLE IF NOT EXISTS`（冪等,可重複呼叫）

## upsert_document(conn, *, source, source_id, title, content, url, published_at) -> bool

- 去重複邏輯：靠 `source_id` 的 UNIQUE 約束。若已存在同樣 `source_id`,
  插入會觸發 `sqlite3.IntegrityError`,函式捕捉後回傳 `False`（**不覆蓋、
  不更新**既有資料,純粹跳過)
- 成功插入回傳 `True`,並自動 commit
- `fetched_at` 由函式內部產生（呼叫當下的 UTC 時間)

## query_since(conn, since_iso, source=None) -> list[tuple]

- 回傳欄位固定順序：`(source, title, content, url, published_at)`——
  注意沒有 `id` 也沒有 `fetched_at`
- 條件：`published_at >= since_iso`（字串比較,依賴 ISO 格式可字典序排序
  的特性)
- `source` 為 `None` 時查全部來源;有給值時只查該來源
- 結果依 `published_at` 由新到舊排序（DESC)
- `since_iso` 格式必須跟 `published_at` 一致（`"YYYY-MM-DDTHH:MM:SS"`),
  否則字串比較會不準確

## 已知限制

- `published_at` 為空字串的資料,用 `>= since_iso` 比較時會被排除在外
  （空字串在字典序中小於任何日期字串),等於「沒抓到發布時間的文章不會
  出現在 digest 裡」——目前這是可接受的行為,不是 bug
- 沒有 `update`/`delete` 操作,資料只會累積,不會被覆寫或清理——長期
  跑下去資料庫檔案只會變大,目前沒有保留期限（retention)機制
