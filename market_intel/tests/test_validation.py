"""validation.py 的測試。

只測不需要網路/DB 的純函式(抽樣、prompt 組裝、回應解析、準確率計算)——
呼叫真的 Ollama 的部分(call_judge、unload_model、run_validation)沒辦法
用單元測試涵蓋,手動跑、人工核對即可,這點跟 analyze.md 對「呼叫 Claude」
不寫單元測試是同樣的道理。
"""

from collections import Counter

from market_intel.validation import (
    RELEVANCE_PASS_THRESHOLD,
    build_judge_prompt,
    compute_accuracy,
    parse_judge_response,
    sample_is_accurate,
    stratified_sample,
)


# --- stratified_sample ---


def test_stratified_sample_respects_40_percent_per_source():
    documents = (
        [{"source": "udn", "id": i} for i in range(20)]
        + [{"source": "yahoo", "id": i} for i in range(30)]
        + [{"source": "futu", "id": i} for i in range(16)]
    )
    sample = stratified_sample(documents)
    counts = Counter(d["source"] for d in sample)
    # 40% 抽樣,無條件進位/捨去都算對,只要落在正負 1 篇之內
    assert abs(counts["udn"] - 8) <= 1
    assert abs(counts["yahoo"] - 12) <= 1
    assert abs(counts["futu"] - 6.4) <= 1


def test_stratified_sample_handles_source_with_zero_documents_in_this_run():
    # futu 這次 run 剛好沒抓到任何文件——分組後是空 list,不該讓
    # random.sample() 噴例外
    documents = [{"source": "udn", "id": i} for i in range(10)] + []
    sample = stratified_sample(documents)
    assert all(d["source"] == "udn" for d in sample)
    assert len(sample) == 4


# --- build_judge_prompt ---


def test_build_judge_prompt_includes_source_and_output_but_not_model_name():
    prompt = build_judge_prompt("台積電法說會全文...", "台積電營收創新高")
    assert "台積電法說會全文" in prompt
    assert "台積電營收創新高" in prompt
    # 不能透露這是哪個模型產生的,避免裁判先入為主
    assert "qwen" not in prompt.lower()
    assert "忠實度" in prompt and "涵蓋重點" in prompt and "格式遵循" in prompt


# --- parse_judge_response ---


def test_parse_judge_response_extracts_all_fields():
    text = "忠實度：Pass\n涵蓋重點：4\n格式遵循：Pass\n理由：摘要忠實反映原文重點"
    result = parse_judge_response(text)
    assert result["faithfulness"] == "Pass"
    assert result["relevance"] == 4
    assert result["format_ok"] == "Pass"
    assert result["reasoning"] == "摘要忠實反映原文重點"


def test_parse_judge_response_missing_fields_returns_none():
    result = parse_judge_response("模型亂講了一些不相關的話")
    assert result["faithfulness"] is None
    assert result["relevance"] is None
    assert result["format_ok"] is None


def test_parse_judge_response_relevance_tolerates_extra_characters():
    # 實測踩過的坑：裁判偶爾會多寫「分」「/5」之類的字元,不是純數字字串。
    # 正則抓法要能容忍這些變體,不是嚴格要求整行剛好是一個數字。
    assert parse_judge_response("涵蓋重點：4分")["relevance"] == 4
    assert parse_judge_response("涵蓋重點：4/5")["relevance"] == 4
    assert parse_judge_response("涵蓋重點： 4 （尚可）")["relevance"] == 4


def test_parse_judge_response_relevance_out_of_range_returns_none():
    # 0 或 6 都不在 1-5 範圍內,正則抓不到就是 None,不會誤抓成別的數字
    assert parse_judge_response("涵蓋重點：0")["relevance"] is None
    assert parse_judge_response("涵蓋重點：沒有分數")["relevance"] is None


# --- sample_is_accurate / compute_accuracy ---


def test_sample_is_accurate_requires_both_pass_and_relevance_above_threshold():
    assert sample_is_accurate({"faithfulness": "Pass", "relevance": 5}) is True
    assert sample_is_accurate({"faithfulness": "Pass", "relevance": RELEVANCE_PASS_THRESHOLD}) is True
    assert sample_is_accurate({"faithfulness": "Pass", "relevance": RELEVANCE_PASS_THRESHOLD - 1}) is False
    assert sample_is_accurate({"faithfulness": "Fail", "relevance": 5}) is False


def test_sample_is_accurate_returns_none_when_either_field_unparseable():
    assert sample_is_accurate({"faithfulness": None, "relevance": 5}) is None
    assert sample_is_accurate({"faithfulness": "Pass", "relevance": None}) is None


def test_compute_accuracy_counts_only_usable_samples():
    scores = [
        {"faithfulness": "Pass", "relevance": 5},  # 準確
        {"faithfulness": "Pass", "relevance": 2},  # 不準確(涵蓋重點不及格)
        {"faithfulness": "Fail", "relevance": 5},  # 不準確(忠實度 Fail)
        {"faithfulness": "Pass", "relevance": None},  # 排除(涵蓋重點解析失敗)
    ]
    result = compute_accuracy(scores)
    assert result["n"] == 3  # 排除掉 1 筆解析失敗的
    assert result["excluded"] == 1
    assert result["accuracy"] == 1 / 3


def test_compute_accuracy_all_excluded_returns_none_accuracy():
    scores = [{"faithfulness": None, "relevance": None}]
    result = compute_accuracy(scores)
    assert result["accuracy"] is None
    assert result["n"] == 0
    assert result["excluded"] == 1
