import csv
import os

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")


def save_quote(data: dict) -> None:
    """把一筆解析結果存下來（先用 CSV，之後可以換成 SQLite）。"""
    # TODO 1: 確認 DATA_DIR 存在，不存在就建立
    # TODO 2: 決定檔名規則，例如 data/{symbol}.csv
    # TODO 3: 用 csv.DictWriter 把 data 這筆資料 append 進去
    #         （注意：第一次寫入要寫 header，之後只 append 資料列）
    raise NotImplementedError
