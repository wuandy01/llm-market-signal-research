from . import config
from .fetch import fetch_page
from .parse import parse_quote
from .storage import save_quote


def run_once(symbols: list[str] = config.DEFAULT_SYMBOLS) -> None:
    """對每個 symbol 跑一次完整流程：fetch -> parse -> save。"""
    # TODO: 迴圈跑過 symbols，呼叫上面三個函式，記得加 try/except 避免單一 symbol 出錯就整個中斷
    raise NotImplementedError


def run_loop(interval_seconds: int) -> None:
    """每隔 interval_seconds 秒重複呼叫 run_once（先用 time.sleep 實作最簡單版本）。"""
    # TODO: while True + time.sleep(interval_seconds)，之後可以換成 APScheduler
    raise NotImplementedError
