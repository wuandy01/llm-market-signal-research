# LLM 摘要產生規格（digest.py）

## build_digest(days: int = 14, source: str | None = None) -> str

輸入：
- `days`：往回抓幾天的資料（以**現在**為基準,不是以資料庫最新一筆為基準）
- `source`：限定只看某個來源,`None` 表示全部來源都要

輸出：一份 markdown 純文字,格式固定如下：

```
# 過去 {days} 天市場資訊摘要（共 {N} 筆）

## [{source}] {title}
時間：{published_at}　來源：{url}
{content 前 1000 字}

## [{source}] {title}
...
```

行為細節：
- 資料依 `published_at` 新到舊排序（繼承自 `query_since`）
- `content` 為空字串時,不輸出內文那一行（避免空行堆疊)
- `content` 超過 1000 字時只取前 1000 字——這是為了控制餵給 LLM 的
  token 量,不是資料完整性問題（完整內文還在資料庫裡,只是 digest 沒放全)
- `N`（共幾筆)是實際查到的筆數,不是資料庫總筆數

## 已知限制

- 1000 字是寫死的常數,沒有依 LLM context window 大小動態調整;如果之後
  資料量變大導致 digest 太長,需要手動調整或加分頁機制
- 沒有按股票代碼/主題分組,純粹按時間排序——如果需要分組輸出,屬於
  未來要加的功能（先寫 spec 再動工,見 [system.md](system.md) 待規劃項目)
- 沒有去除重複主題（例如三個來源都報導同一則新聞),目前 digest 會
  原樣列出,由下游 LLM 自行判斷是否為同一事件
