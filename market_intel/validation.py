"""LLM 分析輸出驗證模組（抽樣評分法）。

方法論規格見 specs/validation.md。四層結構,對應規格的方法論章節：
    stratified_sample()          第 1 節：單次 run 內,依 source 分層抽 40%
    unload_model()                第 2 節：卸載被驗證模型,再載入裁判
    build_judge_prompt() 等三個   第 3、4 節：裁判 prompt、呼叫、解析
    sample_is_accurate() 等       第 5 節：忠實度+涵蓋重點合併成單一準確率
    run_validation()              對外唯一入口,串起以上所有層

**前提**：`analyze_ollama.run_ollama_analysis()` 要先把每篇摘要存進
`article_summaries`（已完成,見該檔案),這個模組才有東西可以抽樣。
"""

from __future__ import annotations

import random
import re
from collections import defaultdict

import requests

from . import analyze_ollama, config, db

# ---------------------------------------------------------------------------
# 1. 抽樣層：依 source 分層,單次 run 內固定抽 40%
# ---------------------------------------------------------------------------

SAMPLE_FRACTION = 0.4


def stratified_sample(documents: list[dict], seed: int | None = None) -> list[dict]:
    """依 source 分層抽樣,每層各抽 SAMPLE_FRACTION 比例。

    每個 source 各自的樣本數 = round(篇數 * SAMPLE_FRACTION)。傳入 seed 可以
    讓抽樣結果可重現(寫測試、對答案時用);不傳就用系統亂數,每次抽的不一樣。
    用區域的 random.Random(seed) 而不是動全域的 random.seed(),避免這個
    函式偷偷影響到程式其他地方用到的亂數狀態。
    """
    rng = random.Random(seed)
    groups: dict[str, list[dict]] = defaultdict(list)
    for doc in documents:
        groups[doc["source"]].append(doc)

    sample: list[dict] = []
    for group in groups.values():
        k = round(len(group) * SAMPLE_FRACTION)
        sample.extend(rng.sample(group, k))
    return sample


# ---------------------------------------------------------------------------
# 2. 模型切換：卸載被驗證模型 → 載入裁判模型
# ---------------------------------------------------------------------------


def unload_model(model: str) -> bool:
    """卸載指定模型,釋放 Ollama 記憶體。回傳是否確認卸載成功。

    對 /api/generate 送 keep_alive: 0 觸發卸載,不需要真的產生文字內容
    (prompt 給空字串)。卸載後查一次記憶體用量,size_bytes 沒有降下來就
    回傳 False——不假裝卸載一定成功。
    """
    try:
        requests.post(
            f"{config.OLLAMA_HOST}/api/generate",
            json={"model": model, "prompt": "", "keep_alive": 0},
            timeout=10,
        )
    except Exception:
        # 卸載本身失敗(例如 Ollama 沒在跑)不該讓整個驗證流程掛掉,交給
        # 呼叫端(run_validation)決定要不要繼續。
        return False

    usage = analyze_ollama.get_ollama_memory_usage()
    return usage["size_bytes"] == 0


# ---------------------------------------------------------------------------
# 3. 裁判：組 prompt、呼叫、解析
# ---------------------------------------------------------------------------

JUDGE_PROMPT_TEMPLATE = """你是內容品質稽核員,不知道以下「待驗證的摘要」是哪個模型產生的。
請比對「原文」與「待驗證的摘要」,依三個維度評分,再用繁體中文簡短說明理由。

原文：
---
{source_text}
---

待驗證的摘要：
---
{model_output}
---

評分標準：
- 忠實度：摘要有沒有講「原文」沒有的事(幻覺)?只回答 Pass 或 Fail
- 涵蓋重點：摘要有沒有抓到原文最重要的事實?用 1 到 5 分評分(5 分最好)
- 格式遵循：摘要是否簡短扼要、只寫事實沒有加評論?只回答 Pass 或 Fail

只輸出以下四行,不要加任何其他文字：
忠實度：(Pass 或 Fail)
涵蓋重點：(1-5)
格式遵循：(Pass 或 Fail)
理由：(一句話說明給分原因)

再次提醒：只能輸出上面四行,「忠實度」與「格式遵循」後面必須恰好是
「Pass」或「Fail」其中一個,「涵蓋重點」後面必須是 1 到 5 之間的整數,
不要加單位或其他文字（例如不要寫「4分」,只寫「4」)。
"""


def build_judge_prompt(source_text: str, model_output: str) -> str:
    return JUDGE_PROMPT_TEMPLATE.format(source_text=source_text, model_output=model_output)


NUM_PREDICT_JUDGE = 200

# 實測踩過的坑：一開始用 int(value) 硬解析「涵蓋重點：」後面的內容,偶爾會
# 解析成 None——嘗試重現時（同樣的輸入重跑好幾次)發現裁判模型本身有隨機性,
# 沒辦法穩定重現同一種格式偏差,合理懷疑裁判有時會多寫單位或符號（例如
# 「4分」「4/5」)。改用正則抓「值裡面第一個 1-5 之間的數字」,不要求剛好是
# 純數字字串,容忍度更高。仍然解析不到才回傳 None,不是完全不驗證格式。
RELEVANCE_DIGIT_PATTERN = re.compile(r"[1-5]")


def call_judge(prompt: str) -> str:
    """呼叫裁判模型(config.OLLAMA_JUDGE_MODEL),回傳原始文字回應。

    直接重用 analyze_ollama.call_ollama(),只是把 model 換成裁判模型。
    呼叫這個函式之前,unload_model() 必須先確認成功——裁判模型不該跟被
    驗證模型同時佔用記憶體(見第 2 節)。

    num_ctx 原本寫死 4096,但 build_judge_prompt() 塞進去的原文是完整內文
    (不像 summarize_article 會裁到 1500 字),長文章可能直接超過 4096——
    改用 estimate_num_ctx() 依實際 prompt 長度動態抓夠用的級距,跟趨勢判斷
    那步(run_ollama_analysis)同一套邏輯,不再各自為政。
    """
    num_ctx = analyze_ollama.estimate_num_ctx(prompt, NUM_PREDICT_JUDGE)
    return analyze_ollama.call_ollama(
        prompt, NUM_PREDICT_JUDGE, num_ctx, model=config.OLLAMA_JUDGE_MODEL
    )


def parse_judge_response(text: str) -> dict:
    """解析裁判輸出的四行文字,回傳結構化評分。

    解析不到的欄位一律回傳 None(理由欄位給空字串),不拋例外——延續
    analyze_ollama.parse_trend_response() 的原則：模型沒有照格式輸出時,
    程式不該整個中斷,由使用者自己判斷這筆能不能用。

    「涵蓋重點」用正則抓第一個 1-5 的數字（見 RELEVANCE_DIGIT_PATTERN 上面
    的說明),不是嚴格要求整行剛好是一個數字。
    """
    faithfulness = None
    relevance = None
    format_ok = None
    reasoning = ""

    for line in text.splitlines():
        line = line.strip()
        if line.startswith("忠實度："):
            value = line[len("忠實度：") :].strip()
            faithfulness = value if value in ("Pass", "Fail") else None
        elif line.startswith("涵蓋重點："):
            value = line[len("涵蓋重點：") :].strip()
            match = RELEVANCE_DIGIT_PATTERN.search(value)
            relevance = int(match.group()) if match else None
        elif line.startswith("格式遵循："):
            value = line[len("格式遵循：") :].strip()
            format_ok = value if value in ("Pass", "Fail") else None
        elif line.startswith("理由："):
            reasoning = line[len("理由：") :].strip()

    return {
        "faithfulness": faithfulness,
        "relevance": relevance,
        "format_ok": format_ok,
        "reasoning": reasoning,
    }


# ---------------------------------------------------------------------------
# 4. 準確率：忠實度 + 涵蓋重點合併成單一比例
# ---------------------------------------------------------------------------

# 涵蓋重點是 1-5 分,幾分以上才算「有抓到重點」是主觀取捨——3 分（1-5 的
# 中間值)當作及格線,不是從任何統計方法反推出來的,之後覺得太鬆/太嚴可以
# 直接調這個常數。
RELEVANCE_PASS_THRESHOLD = 3


def sample_is_accurate(score: dict) -> bool | None:
    """一筆樣本要同時滿足『忠實度 Pass』且『涵蓋重點 >= RELEVANCE_PASS_THRESHOLD』
    才算準確。忠實度或涵蓋重點任一個解析失敗（None)就回傳 None,不能算,
    呼叫端要自己排除,不能當成 False（那會錯誤地把「裁判沒講清楚」算進
    「模型做錯了」)。
    """
    faithfulness = score.get("faithfulness")
    relevance = score.get("relevance")
    if faithfulness is None or relevance is None:
        return None
    return faithfulness == "Pass" and relevance >= RELEVANCE_PASS_THRESHOLD


def compute_accuracy(scores: list[dict]) -> dict:
    """算一批樣本的準確率（見 sample_is_accurate 的合併定義)。

    解析失敗的樣本（sample_is_accurate 回傳 None)會被排除,不計入分母,
    `excluded` 回報排除了幾筆——不能靜悄悄丟掉這個資訊,不然使用者不知道
    這個準確率是不是建立在「裁判自己格式都跑掉」的少數樣本上。
    全部樣本都解析失敗時 accuracy 回傳 None,不假裝算得出一個數字。
    """
    flags = [sample_is_accurate(s) for s in scores]
    usable = [f for f in flags if f is not None]
    excluded = len(flags) - len(usable)
    accuracy = sum(usable) / len(usable) if usable else None
    return {"accuracy": accuracy, "n": len(usable), "excluded": excluded}


# ---------------------------------------------------------------------------
# 對外入口
# ---------------------------------------------------------------------------


def run_validation(ollama_run_id: int) -> dict:
    """對指定的 ollama_run 做一次抽樣評分驗證,回傳整體準確率與各來源分項。

    行為順序：
      1. 撈出這次 run 存下的逐篇摘要
      2. 依 source 分層抽 40%
      3. 卸載被驗證模型,確認成功才繼續(否則中止,不跟裁判模型搶記憶體)
      4. 對每筆樣本呼叫裁判、解析、連同原始回應存進 validation_samples
      5. 依 source 分別算準確率,再算全部樣本合併的整體準確率
    """
    conn = db.get_connection()
    rows = db.list_article_summaries_for_run(conn, ollama_run_id)
    documents = [
        {"id": r[0], "source": r[1], "title": r[2], "content": r[3], "url": r[4], "summary": r[5]}
        for r in rows
    ]

    sample = stratified_sample(documents)

    if not unload_model(config.OLLAMA_MODEL):
        conn.close()
        raise RuntimeError(
            f"卸載 {config.OLLAMA_MODEL} 失敗或記憶體沒有真的釋放,"
            "中止這次驗證"
        )

    scores_by_source: dict[str, list[dict]] = defaultdict(list)
    all_scores: list[dict] = []
    for doc in sample:
        source_text = doc["content"] or doc["title"]  # 沒內文就退回用標題,跟 summarize_article 一致
        prompt = build_judge_prompt(source_text, doc["summary"])
        raw_response = call_judge(prompt)
        parsed = parse_judge_response(raw_response)

        db.insert_validation_sample(
            conn,
            ollama_run_id=ollama_run_id,
            source=doc["source"],
            document_ref=doc["url"],
            model_output=doc["summary"],
            judge_model=config.OLLAMA_JUDGE_MODEL,
            judge_faithfulness=parsed["faithfulness"],
            judge_relevance=parsed["relevance"],
            judge_format_ok=parsed["format_ok"],
            judge_reasoning=parsed["reasoning"],
            raw_response=raw_response,
        )
        scores_by_source[doc["source"]].append(parsed)
        all_scores.append(parsed)

    conn.close()

    return {
        "overall": compute_accuracy(all_scores),
        "by_source": {source: compute_accuracy(scores) for source, scores in scores_by_source.items()},
    }
