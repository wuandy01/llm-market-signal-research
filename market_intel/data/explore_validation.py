import os
import sqlite3
import pandas as pd

# 用 __file__ 定位,不管你在哪個目錄下執行這支腳本都找得到——
# 跟 market_intel/config.py 的 DB_PATH 是同一招(BASE_DIR = 腳本自己所在目錄)
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "market_intel.db")
conn = sqlite3.connect(DB_PATH)

# 重點在這行：SQL 查詢結果直接變成 DataFrame,跟讀 CSV 手感一樣
samples = pd.read_sql_query(
    "SELECT * FROM validation_samples WHERE ollama_run_id = 3", conn
)
conn.close()

samples_faithfulness = samples.groupby("source")["judge_faithfulness"].value_counts(normalize=True)
samples_relevance = samples.groupby("source")["judge_relevance"].mean()
samples_format = samples.groupby("source")["judge_format_ok"].value_counts(normalize=True)

print(samples_faithfulness)
print(samples_relevance)
print(samples_format)
