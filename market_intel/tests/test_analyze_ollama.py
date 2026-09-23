from market_intel.analyze_ollama import (
    build_summary_prompt,
    build_trend_prompt,
    estimate_num_ctx,
    parse_trend_response,
)


def test_build_summary_prompt_includes_title_and_content():
    prompt = build_summary_prompt("台積電法說會", "營收優於預期,AI伺服器需求強勁。")
    assert "台積電法說會" in prompt
    assert "營收優於預期" in prompt


def test_build_summary_prompt_truncates_long_content():
    long_content = "A" * 2000 + "END_MARKER"
    prompt = build_summary_prompt("標題", long_content)
    # 內文只截前 1500 字,結尾的 END_MARKER 不會出現在 prompt 裡
    assert "END_MARKER" not in prompt


def test_build_trend_prompt_includes_all_summaries():
    prompt = build_trend_prompt(["台積電營收創高", "聯準會暗示降息"], days=7)
    assert "台積電營收創高" in prompt
    assert "聯準會暗示降息" in prompt
    assert "7" in prompt


def test_build_trend_prompt_skips_empty_summaries():
    prompt = build_trend_prompt(["有效摘要", "", None], days=7)
    assert "有效摘要" in prompt


def test_build_trend_prompt_requires_fixed_two_line_format():
    prompt = build_trend_prompt(["測試"], days=14)
    assert "總覽：" in prompt
    assert "傾向：" in prompt
    assert "看多" in prompt and "看空" in prompt and "中性" in prompt


def test_parse_trend_response_extracts_overview_and_sentiment():
    text = "總覽：市場氛圍偏多，資金流入科技股\n傾向：看多"
    result = parse_trend_response(text)
    assert result["overview"] == "市場氛圍偏多，資金流入科技股"
    assert result["sentiment"] == "看多"


def test_parse_trend_response_missing_lines_returns_empty_strings():
    result = parse_trend_response("模型亂講了一些不相關的話")
    assert result["overview"] == ""
    assert result["sentiment"] == ""


def test_parse_trend_response_clips_overrun_overview():
    """qwen3.5:9b 實測常常不理會字數限制,寫一大段——不管模型有沒有守規矩,
    解析出來的 overview 一定要被裁到 60 字以內。"""
    long_overview = "市場氛圍" * 30  # 120 字,遠超過 60 字上限
    text = f"總覽：{long_overview}\n傾向：中性"
    result = parse_trend_response(text)
    assert len(result["overview"]) <= 61  # 60 字 + 省略號
    assert result["overview"].endswith("…")


def test_parse_trend_response_clips_overrun_sentiment():
    long_sentiment = "短期偏多但需留意通膨數據與地緣政治風險帶來的反轉可能性"
    text = f"總覽：測試\n傾向：{long_sentiment}"
    result = parse_trend_response(text)
    assert len(result["sentiment"]) <= 21  # 20 字 + 省略號


def test_parse_trend_response_handles_extra_whitespace():
    text = "  總覽：  波動加大   \n  傾向：  中性  "
    result = parse_trend_response(text)
    assert result["overview"] == "波動加大"
    assert result["sentiment"] == "中性"


def test_estimate_num_ctx_small_prompt_uses_smallest_step():
    ctx = estimate_num_ctx("短短的 prompt", num_predict=100)
    assert ctx == 2048


def test_estimate_num_ctx_large_prompt_scales_up():
    huge_prompt = "字" * 50000
    ctx = estimate_num_ctx(huge_prompt, num_predict=200)
    assert ctx > 2048
