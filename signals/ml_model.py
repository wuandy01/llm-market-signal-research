"""Quantitative signal model: LightGBM + XGBoost ensemble for directional prediction.

Ported from the private portfolio-management app into a standalone, dependency-light
module. Behaviour is unchanged from the original; the only edits were removing the
Streamlit coupling (`st.cache_data`, `import streamlit`) and renaming one misleading
output key (see KNOWN ISSUES #1).

Runs entirely on public Yahoo Finance data. Contains no position or account data.

Interface
---------
    result = run_backtest(ticker="2330.TW", period="5y", horizon_days=3)

Returns a dict. `result["ok"]` is False with an `error` message on any failure path.

Leakage controls already in place
---------------------------------
1. Chronological train/test split (`iloc[:split]`), never a random split.
2. `TimeSeriesSplit` for all cross-validation.
3. Rows whose forward window has not yet completed are dropped before training
   (`usable_idx = x_all.index[:-horizon_days]`).
4. Feature selection is fitted on the training set only.
5. Backtest positions use `signal.shift(1)` — a signal generated on day T is only
   traded from day T+1.

KNOWN ISSUES — read before quoting any metric from this module
---------------------------------------------------------------
1. `win_rate` in the original returned `(y_pred == y_test).mean()`, which is
   classification accuracy, not a trading win rate — it was numerically identical
   to `test_acc`. The key is renamed `directional_accuracy` here. If a resume or
   report cites a "hit rate" sourced from this field, it is describing directional
   accuracy on the held-out split, not the share of profitable trades. State it
   that way, and state the ticker and period alongside it.

2. No transaction costs. `strategy_return = daily_actual_return * position` deducts
   nothing. Because `position` can flip daily, turnover may be high and realistic
   costs could materially reduce or eliminate the measured edge. The backtesting
   engine in the Trend Investment project already models costs; this one does not,
   so the two are not directly comparable until that is reconciled.

3. Overlapping targets. With `horizon_days > 1`, consecutive rows share overlapping
   forward windows, so samples are not independent and cross-validation scores are
   optimistically biased. This is a standard issue in financial ML and is a
   limitation to disclose rather than necessarily fix.

4. The 0.5 probability threshold for taking a position is arbitrary and untuned.

5. When `tune=True`, `cross_val_score` re-scores a model that was already tuned on
   the same training data, so `cv_mean` is an optimistic estimate in that path.

6. Single-ticker, single-run. Any headline number is one ticker over one period and
   should not be presented as a general result without a multi-ticker evaluation.
"""

from __future__ import annotations

import pandas as pd
import yfinance as yf
from lightgbm import LGBMClassifier
from sklearn.ensemble import VotingClassifier
from sklearn.metrics import accuracy_score, auc, confusion_matrix, roc_curve
from sklearn.model_selection import RandomizedSearchCV, TimeSeriesSplit, cross_val_score
from xgboost import XGBClassifier

FEATURE_COLS = [
    "Bias_5", "Bias_20", "RSI", "Volume_Bias",
    "Momentum_5_pct", "Momentum_20_pct", "Momentum_60_pct",
    "MACD", "Volatility", "weeks_52_high_ratio", "weeks_52_low_ratio",
    "SPY_Return", "SPY_Volatility", "QQQ_Return", "QQQ_Volatility",
]

_MARKET_CONTEXT_CACHE: dict[str, tuple[pd.Series, pd.Series]] = {}


def _single_close_volume(df):
    close = df["Close"]
    volume = df["Volume"]
    if hasattr(close, "columns"):
        close = close.iloc[:, 0]
    if hasattr(volume, "columns"):
        volume = volume.iloc[:, 0]
    return close, volume


def _fetch_market_context(period: str):
    """SPY / QQQ closes, used to give the model broad-market context.

    Cached per period in-process. The original used Streamlit's 1-hour TTL cache;
    a plain dict is used here so the module has no UI framework dependency.
    """
    if period in _MARKET_CONTEXT_CACHE:
        return _MARKET_CONTEXT_CACHE[period]

    spy = yf.download("SPY", period=period, progress=False, auto_adjust=False)
    qqq = yf.download("QQQ", period=period, progress=False, auto_adjust=False)
    spy_close, _ = _single_close_volume(spy)
    qqq_close, _ = _single_close_volume(qqq)

    _MARKET_CONTEXT_CACHE[period] = (spy_close, qqq_close)
    return spy_close, qqq_close


def _build_features(ticker: str, period: str, horizon_days: int):
    """Download prices, compute technical features, and label whether price rises
    `horizon_days` ahead.

    The final `horizon_days` rows have a target that has not resolved yet; they are
    excluded from training downstream, not here.
    """
    df_tol = yf.download(ticker, period=period, progress=False, auto_adjust=False)
    if df_tol.empty:
        return None
    close, volume = _single_close_volume(df_tol)

    spy_close, qqq_close = _fetch_market_context(period)
    spy_ret = spy_close.pct_change(fill_method=None)
    qqq_ret = qqq_close.pct_change(fill_method=None)

    volatility = close.rolling(20).std()
    weeks_52_high = close.rolling(260).max()
    weeks_52_low = close.rolling(260).min()

    ma5 = close.rolling(5).mean()
    ma20 = close.rolling(20).mean()
    volume_ma20 = volume.rolling(20).mean()

    delta = close.diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()

    ema12 = close.ewm(span=12).mean()
    ema26 = close.ewm(span=26).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=9).mean()

    target = (close.shift(-horizon_days) > close).astype(int)

    return pd.DataFrame({
        "Close": close,
        "Bias_5": (close - ma5) / ma5,
        "Bias_20": (close - ma20) / ma20,
        "RSI": 100 - (100 / (1 + gain / loss)),
        "Volume_Bias": (volume - volume_ma20) / volume_ma20,
        "Momentum_5_pct": close.pct_change(5, fill_method=None),
        "Momentum_20_pct": close.pct_change(20, fill_method=None),
        "Momentum_60_pct": close.pct_change(60, fill_method=None),
        "MACD": dif - dea,
        "Volatility": volatility,
        "weeks_52_high_ratio": (close - weeks_52_high) / weeks_52_high,
        "weeks_52_low_ratio": (close - weeks_52_low) / weeks_52_low,
        "SPY_Return": spy_ret,
        "SPY_Volatility": spy_ret.rolling(20).std(),
        "QQQ_Return": qqq_ret,
        "QQQ_Volatility": qqq_ret.rolling(20).std(),
        "Target": target,
    })


def _auto_tune_ensemble(X, y):
    lgb_model = LGBMClassifier(random_state=42, verbose=-1)
    xgb_model = XGBClassifier(eval_metric="logloss", random_state=42)
    ensemble = VotingClassifier(
        estimators=[("lgb", lgb_model), ("xgb", xgb_model)], voting="soft"
    )

    param_distributions = {
        "lgb__n_estimators": [30, 50, 80],
        "lgb__max_depth": [2, 3],
        "lgb__learning_rate": [0.01, 0.05],
        "lgb__min_child_samples": [20, 50],
        "xgb__n_estimators": [30, 50, 80],
        "xgb__max_depth": [2, 3],
        "xgb__learning_rate": [0.01, 0.05],
        "xgb__subsample": [0.5, 0.7],
        "xgb__colsample_bytree": [0.5, 0.7],
    }
    tscv = TimeSeriesSplit(n_splits=4)
    search = RandomizedSearchCV(
        estimator=ensemble,
        param_distributions=param_distributions,
        n_iter=10,
        scoring="accuracy",
        cv=tscv,
        random_state=42,
        n_jobs=-1,
    )
    search.fit(X, y)
    return search.best_estimator_


def run_backtest(
    ticker: str,
    period: str = "5y",
    horizon_days: int = 3,
    top_k: int = 8,
    tune: bool = False,
) -> dict:
    """Train a LightGBM + XGBoost soft-voting ensemble to predict whether price rises
    `horizon_days` ahead, then backtest the resulting signal against buy-and-hold.

    See KNOWN ISSUES in the module docstring before quoting any returned metric.
    """
    try:
        df = _build_features(ticker, period, horizon_days)
    except Exception as e:
        return {"ok": False, "error": f"Failed to fetch data: {e}"}

    if df is None or df.empty:
        return {"ok": False, "error": f"No data for '{ticker}' — check the ticker symbol"}

    x_all = df[FEATURE_COLS].dropna()
    if len(x_all) < 200:
        return {"ok": False, "error": "Not enough history; lengthen the period or pick a more liquid ticker"}

    live_row = x_all.iloc[[-1]]
    # Drop the tail rows whose forward window has not completed — their label is unknown.
    usable_idx = x_all.index[:-horizon_days]
    X = x_all.loc[usable_idx]
    y = df["Target"].loc[usable_idx]
    close_usable = df["Close"].loc[usable_idx]

    if len(X) < 150:
        return {"ok": False, "error": "Not enough usable rows after excluding the forward window"}

    # Chronological split — never random, because the data is a time series.
    split = int(len(X) * 0.7)
    X_train, X_test = X.iloc[:split], X.iloc[split:]
    y_train, y_test = y.iloc[:split], y.iloc[split:]
    close_test = close_usable.iloc[split:]

    if y_train.nunique() < 2 or y_test.nunique() < 2:
        return {"ok": False, "error": "Only one class present in train or test window"}

    # 1) Rank feature importance on the TRAINING SET ONLY, so the test split
    #    never influences which features are selected.
    selector = LGBMClassifier(
        n_estimators=100, learning_rate=0.05, max_depth=4, random_state=42, verbose=-1
    )
    selector.fit(X_train, y_train)
    feat_imp = pd.Series(selector.feature_importances_, index=X.columns).sort_values(
        ascending=False
    )
    top_features = feat_imp.head(top_k).index.tolist()

    X_top = X[top_features]
    X_train_top, X_test_top = X_top.iloc[:split], X_top.iloc[split:]
    live_top = live_row[top_features]

    # 2) Soft-voting ensemble, optionally hyperparameter-tuned.
    if tune:
        model = _auto_tune_ensemble(X_train_top, y_train)
    else:
        lgb_base = LGBMClassifier(
            n_estimators=100, learning_rate=0.05, max_depth=2, random_state=42, verbose=-1
        )
        xgb_base = XGBClassifier(
            n_estimators=100, learning_rate=0.05, max_depth=3,
            subsample=0.7, colsample_bytree=0.7, eval_metric="logloss", random_state=42,
        )
        model = VotingClassifier(
            estimators=[("lgb", lgb_base), ("xgb", xgb_base)], voting="soft"
        )
        model.fit(X_train_top, y_train)

    n_splits = min(10, max(3, len(X_train_top) // 60))
    tscv = TimeSeriesSplit(n_splits=n_splits)
    cv_scores = cross_val_score(model, X_train_top, y_train, scoring="accuracy", cv=tscv)

    # Out-of-sample predictions. NOTE: these must be computed BEFORE the refit below,
    # otherwise the backtest would be evaluating a model that has seen the test set.
    y_pred = model.predict(X_test_top)
    y_pred_prob = model.predict_proba(X_test_top)[:, 1]
    train_acc = model.score(X_train_top, y_train)
    test_acc = accuracy_score(y_test, y_pred)
    cm = confusion_matrix(y_test, y_pred)
    fpr, tpr, _ = roc_curve(y_test, y_pred_prob)
    roc_auc = auc(fpr, tpr)

    # 3) Refit on all usable data to produce the current live prediction only.
    model.fit(X_top, y)
    live_prob = model.predict_proba(live_top)[0]

    # 4) Backtest: yesterday's signal decides today's position, so the strategy
    #    never trades on information it could not have had.
    daily_actual_return = close_test.pct_change(fill_method=None).fillna(0)
    signal = pd.Series(y_pred_prob, index=X_test_top.index)
    position = (signal.shift(1) > 0.5).fillna(False).astype(int)
    strategy_return = daily_actual_return * position  # NOTE: no transaction costs — see KNOWN ISSUES #2

    strategy_equity = (1 + strategy_return).cumprod()
    buyhold_equity = (1 + daily_actual_return).cumprod()
    running_max = strategy_equity.cummax()
    drawdown = (strategy_equity - running_max) / running_max

    return {
        "ok": True,
        "ticker": ticker,
        "period": period,
        "horizon_days": horizon_days,
        "top_k": top_k,
        "feat_imp": feat_imp,
        "top_features": top_features,
        "cv_mean": float(cv_scores.mean()),
        "cv_std": float(cv_scores.std()),
        "train_acc": float(train_acc),
        "test_acc": float(test_acc),
        # Renamed from `win_rate`: this is classification accuracy on the held-out
        # split, NOT the share of profitable trades. See KNOWN ISSUES #1.
        "directional_accuracy": float((y_pred == y_test).mean()),
        "confusion_matrix": cm,
        "fpr": fpr,
        "tpr": tpr,
        "roc_auc": float(roc_auc),
        "live_prob_up": float(live_prob[1]),
        "strategy_equity": strategy_equity,
        "buyhold_equity": buyhold_equity,
        "total_strategy_return": float(strategy_equity.iloc[-1] - 1),
        "total_buyhold_return": float(buyhold_equity.iloc[-1] - 1),
        "max_drawdown": float(drawdown.min()),
        "test_start": X_test_top.index.min(),
        "test_end": X_test_top.index.max(),
    }


if __name__ == "__main__":
    import sys

    symbol = sys.argv[1] if len(sys.argv) > 1 else "2330.TW"
    r = run_backtest(symbol)
    if not r["ok"]:
        print(r["error"])
        sys.exit(1)

    print(f"{r['ticker']}  {r['period']}  horizon={r['horizon_days']}d")
    print(f"  test window        : {r['test_start'].date()} → {r['test_end'].date()}")
    print(f"  directional acc.   : {r['directional_accuracy']:.3f}")
    print(f"  AUC                : {r['roc_auc']:.3f}")
    print(f"  CV acc (mean±std)  : {r['cv_mean']:.3f} ± {r['cv_std']:.3f}")
    print(f"  strategy return    : {r['total_strategy_return']:+.2%}  (no costs)")
    print(f"  buy & hold return  : {r['total_buyhold_return']:+.2%}")
    print(f"  max drawdown       : {r['max_drawdown']:.2%}")
    print(f"  top features       : {', '.join(r['top_features'])}")
