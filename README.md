# LLM Market Signal Research

Does LLM-extracted news sentiment provide a better read on market regime than a price-based trend filter?

This repository is the research apparatus for that question: a multi-source financial news crawler, a local-LLM analysis pipeline that converts articles into a structured market-sentiment signal, an output-quality validation module, and a pre-registered evaluation design.

> **Status: data collection phase.** The pipeline runs end to end, but only a handful of valid signal observations have been accumulated so far — far short of what a statistically meaningful result requires. The research design, evaluation criteria, and failure conditions are all specified in advance ([`specs/signals.md`](specs/signals.md)); results will follow once enough history exists. Run `python scripts/export_signals.py inventory` for the current count.

---

## The research question

The system has three signal sources. Two of them (a momentum screen and a gradient-boosting model on technical features) are derived from price data. The LLM sentiment signal is the only one that reads text.

That makes the interesting comparison narrow and testable:

| Arm | Composition | Role |
|---|---|---|
| A | Buy and hold | Floor |
| B | Momentum screen, equal weight | Does the screen add anything? |
| C | Screen + ML conviction weighting | Does the model add anything? |
| **D** | Screen + ML + **MA200 trend filter** | **Incumbent** |
| **E** | Screen + ML + **LLM exposure weighting** | **Challenger** |

**D vs E is the actual question.** The LLM signal and a 200-day moving average play the same role — judging the broad environment and scaling total exposure. So the LLM's comparison group should not be "nothing," it should be the price-based filter already doing that job.

The testable hypothesis is that news reacts before price trends break. If E cannot beat a 200-day moving average, the signal has no value, and that is a clean result worth reporting.

## Architecture

Every source module obeys the same three-layer contract, which is what lets the database and digest layers treat all sources identically regardless of their differences:

```
fetch_*(...)            Network I/O only. Returns raw HTML/JSON. Makes no parsing decisions.
parse_*(...)            Pure functions. HTML/JSON in, uniform dict out. Never touches the network.
fetch_articles(limit)   The single public entry point, composing the two layers above.
```

Keeping `parse_*` pure and network-free is what makes the sources testable — each has a unit test driven by captured fixtures rather than live requests.

```
ingestion        yahoo_finance_crawler/, market_intel/sources/   udn · Yahoo Finance · Futu
        ↓
storage          market_intel/db.py                              SQLite, deduplicated on source_id
        ↓
llm analysis     market_intel/analyze_ollama.py                  per-article summary → 14-day trend call
        ↓
validation       market_intel/validation.py, review_log.py       sampled LLM-as-judge scoring
        ↓
export           scripts/export_signals.py                       numeric-only CSV (see Data policy)
        ↓
evaluation       specs/signals.md                                IC diagnostics, five-arm comparison
```

### Design decisions worth calling out

**Constraints are enforced at the parse layer, not in the prompt.** The trend prompt asks for exactly two lines and one of three sentiment labels. In practice `qwen3.5:9b` ignores both constraints often enough that prompt-level instruction cannot be relied on, so length is clipped and the sentiment label is whitelist-validated after the fact. Anything outside `{看多, 看空, 中性}` is treated as invalid rather than silently coerced.

**Article bodies are truncated to 1,500 characters before summarization.** That is enough for the model to identify the point of a financial news item, and keeping the input small is a deliberate cost and latency trade-off rather than an oversight.

**Output quality is sampled and scored by a separate judge model.** `validation.py` draws samples and grades faithfulness, relevance, and format compliance using a different model (`qwen2.5:14b-instruct`) from the one that produced the output; `review_log.py` is the third of three decoupled programs in that workflow.

**The signal is market-level, not per-stock.** The trend prompt judges overall market sentiment, so it can scale total exposure but cannot select between individual stocks. The evaluation is designed around that: LLM information coefficient is measured against index forward returns, not individual stock returns.

## Data policy

The database stores full article text from copyrighted sources, and LLM-generated summaries are derivative of that text. **Neither is committed.** The repository contains only numeric signals — date, sentiment score, confidence, document count — which is sufficient to reproduce the information-coefficient analysis and backtest without redistributing anyone's content.

```
needs Ollama · slow · non-deterministic
  crawler → LLM analysis → exports/llm_signals.csv
                                  ↓  ← committed boundary
no Ollama · fast · fully reproducible
  llm_signals.csv → IC analysis → backtest → report
```

`scripts/export_signals.py` produces that file. The database, digests, analyses, and logs are all gitignored.

The same reasoning applies to test fixtures. The parser tests are driven by captured pages from live news sites, which are themselves copyrighted, so `market_intel/tests/fixtures/` is excluded as well. The tests run locally against those captures; rewriting them as synthetic HTML that exercises the same DOM structure without carrying real article text is a pending task.

## Setup

Requires Python 3.10+ and a running [Ollama](https://ollama.com) instance.

```bash
pip install -r requirements.txt
pip install -r market_intel/requirements.txt

ollama pull qwen3.5:9b          # analysis model
ollama pull qwen2.5:14b-instruct # judge model for validation

python main.py                                   # run the crawler once
python -m market_intel.run                       # run the analysis pipeline
python scripts/export_signals.py inventory       # how much data exists
python scripts/export_signals.py export          # write exports/llm_signals.csv
```

Or via Docker, which brings up Ollama alongside the app:

```bash
docker compose up
```

Tests:

```bash
pytest
```

## Limitations

- **Sample size is the binding constraint.** The usable backtest window is bounded by news history, not price history. Until enough daily observations accumulate, confidence intervals on any result will be too wide to support a conclusion.
- **LLM output is not fully deterministic.** Results vary between runs and across model versions. The model version is recorded with every signal.
- **Momentum exposure is applied more than once.** The screen, the technical strategies, and the ML features are all derived from the same price data, so the marginal contribution of the ML layer is expected to be small.
- **The feature set contains no independent information source.** All engineered features are price- or volume-derived. Fundamentals were considered and deferred because Yahoo Finance serves current values rather than point-in-time data, which would introduce look-ahead bias into any historical backtest.
- **Information coefficients are conditional** on having passed the momentum screen, and should not be generalized to the broader universe.
- **X/Twitter ingestion is not implemented.** Only the official API is acceptable here, and meaningful read volume requires a paid tier.

## Repository layout

```
yahoo_finance_crawler/   Standalone Yahoo crawler (fetch/parse/storage/scheduler)
market_intel/
  sources/               Per-source fetch + parse modules (udn, yahoo, futu)
  db.py                  SQLite schema and queries
  analyze_ollama.py      Summarization and market-trend prompting
  validation.py          Sampled LLM-as-judge quality scoring
  review_log.py          Validation review workflow
  run.py                 Pipeline orchestration
  specs/                 Per-module specifications (written before implementation)
signals/
  ml_model.py            LightGBM + XGBoost directional model (public data only)
scripts/
  export_signals.py      Data inventory and numeric signal export
specs/signals.md         Signal interface contract and evaluation design
exports/                 Committed numeric signals
```

Specifications are written in Traditional Chinese; the interface contracts and evaluation design in [`specs/signals.md`](specs/signals.md) are the best entry point for understanding how the pieces fit together.

---

*Research and educational project. Nothing here constitutes investment advice.*
