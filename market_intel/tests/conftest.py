import os

import pytest

FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


@pytest.fixture
def load_fixture():
    """回傳一個函式,測試裡呼叫 load_fixture("xxx.html") 就能讀 fixtures/xxx.html 的內容。"""

    def _load(name: str) -> str:
        with open(os.path.join(FIXTURES_DIR, name), encoding="utf-8") as f:
            return f.read()

    return _load
