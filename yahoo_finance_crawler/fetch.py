from . import config


def fetch_page(symbol: str) -> str:
    """抓取指定股票代碼的 Yahoo Finance 頁面，回傳 HTML 字串。"""
    # TODO 1: 用 config.YAHOO_FINANCE_URL.format(symbol=symbol) 組出網址
    # TODO 2: 用 requests.get() 發送請求，記得帶 headers={"User-Agent": config.USER_AGENT}
    # TODO 3: 檢查 response.status_code，非 200 要怎麼處理？
    # TODO 4: 回傳 response.text
    raise NotImplementedError
