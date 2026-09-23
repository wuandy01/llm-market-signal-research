def parse_quote(html: str) -> dict:
    """從 HTML 中解析出股價資訊，回傳例如：
    {"symbol": "2330.TW", "price": 1015.0, "change": -5.0, "time": "..."}
    """
    # TODO 1: 用 BeautifulSoup(html, "html.parser") 建立解析物件
    # TODO 2: 打開瀏覽器開發者工具，找到股價對應的 HTML tag/class
    # TODO 3: soup.find(...) 或 soup.select(...) 取出文字
    # TODO 4: 把文字轉成正確型別（str -> float），並組成 dict 回傳
    raise NotImplementedError
