"""review_log.py 的測試。

只測不需要 DB/檔案系統的純函式(sample_score、format_log_line)——
find_low_score_samples/write_log/run_review_log 都會碰真的資料庫或檔案,
跟 test_validation.py 排除 call_judge/run_validation 是同樣的理由。
"""

from market_intel.review_log import format_log_line, sample_score


# --- sample_score ---


def test_sample_score_fail_is_zero_regardless_of_relevance():
    assert sample_score("Fail", 5) == 0
    assert sample_score("Fail", 1) == 0


def test_sample_score_pass_scales_relevance_to_100():
    assert sample_score("Pass", 1) == 20
    assert sample_score("Pass", 3) == 60
    assert sample_score("Pass", 4) == 80
    assert sample_score("Pass", 5) == 100


def test_sample_score_returns_none_when_either_field_unparseable():
    assert sample_score(None, 5) is None
    assert sample_score("Pass", None) is None
    assert sample_score(None, None) is None


# --- format_log_line ---


def test_format_log_line_includes_source_score_and_reasoning():
    line = format_log_line(
        {
            "source": "udn",
            "document_ref": "https://example.com/a",
            "model_output": "台積電營收創新高",
            "judge_reasoning": "摘要提到原文沒有的併購消息",
            "score": 0,
        }
    )
    assert "udn" in line
    assert "0分" in line
    assert "https://example.com/a" in line
    assert "台積電營收創新高" in line
    assert "摘要提到原文沒有的併購消息" in line


def test_format_log_line_handles_unparseable_score():
    line = format_log_line(
        {
            "source": "yahoo",
            "document_ref": "https://example.com/b",
            "model_output": "...",
            "judge_reasoning": "",
            "score": None,
        }
    )
    assert "解析失敗" in line
