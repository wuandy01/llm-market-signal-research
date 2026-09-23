import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "market_intel.db")

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
REQUEST_TIMEOUT_SECONDS = 10

UDN_INDEX_URL = "https://money.udn.com/money/index"

YAHOO_NEWS_URL = "https://tw.stock.yahoo.com/news"
YAHOO_API_PATTERN = "_td-stock/api/resource"

FUTU_NEWS_URL = "https://news.futunn.com/hk/main"

# 沒設環境變數就照舊用 localhost(原生在 Mac 上跑的情況);在 docker-compose
# 裡跑的話,會被 OLLAMA_HOST=http://ollama:11434 蓋掉,見 docker-compose.yml
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = "qwen3.5:9b"
OLLAMA_JUDGE_MODEL = "qwen2.5:14b-instruct"  # 驗證模組專用裁判模型,見 specs/validation.md
