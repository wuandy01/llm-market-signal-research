from market_intel.analyze import build_prompt

REQUIRED_SECTIONS = [
    "總體市場氛圍",
    "關鍵主題",
    "值得關注的個股/產業",
    "風險與不確定性",
    "趨勢傾向參考",
    "一句話結論",
]


def test_build_prompt_includes_digest_text():
    prompt = build_prompt("這是一段測試新聞摘要,提到台積電跟聯準會。", days=14)
    assert "這是一段測試新聞摘要,提到台積電跟聯準會。" in prompt


def test_build_prompt_includes_all_required_sections():
    prompt = build_prompt("測試內容", days=14)
    for section in REQUIRED_SECTIONS:
        assert section in prompt


def test_build_prompt_includes_days_window():
    prompt = build_prompt("測試內容", days=7)
    assert "7" in prompt


def test_build_prompt_handles_empty_digest():
    prompt = build_prompt("", days=14)
    for section in REQUIRED_SECTIONS:
        assert section in prompt


def test_build_prompt_requires_non_advice_disclaimer():
    """趨勢傾向參考容易被誤解成投資建議,prompt 必須要求模型附上聲明。"""
    prompt = build_prompt("測試內容", days=14)
    assert "不構成專業投資建議" in prompt
