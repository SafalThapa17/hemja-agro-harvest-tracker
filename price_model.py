"""
price_model.py — Kalimati price forecasts and sell/hold recommendations.

For each product and horizon (7, 14, 21, 28 days) a gradient-boosted model
predicts the 10/25/50/75/90th percentiles of the price change, so the page can
show a likely range instead of one number. One model per horizon and
percentile is shared by all four products (more data to learn from).

The sell/hold rule compares selling today with holding h days, after weight
loss in storage, holding cost per kg per day and interest on the stock value.

Command line
  python price_model.py train       # fit on all data, save models
  python price_model.py evaluate    # year-by-year backtest, save metrics
  python price_model.py forecast    # print today's recommendations
"""

import json
import sys
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import joblib
import nepali_datetime
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

import market_data

MODEL_DIR = Path(__file__).parent / "models" / "price"
HORIZONS = [7, 14, 21, 28]
QUANTILES = [0.10, 0.25, 0.50, 0.75, 0.90]
MAX_FILL_DAYS = 7          # carry a price forward over short market closures
STALE_DAYS = 10            # no forecast if the latest price is older than this

SERIES = {
    "potato_red":   {"label": "Potato Red",            "names": ["Potato Red", "आलु रातो(लाम्चो)"]},
    "potato_white": {"label": "Potato White",          "names": ["Potato White", "आलु सेतो"]},
    "apple_fuji":   {"label": "Apple (Fuji)",          "names": ["Apple(Fuji)", "स्याउ(फूजी)"]},
    # Kalimati stopped listing Jholey in July 2026; Mustang (from Sept 2026) trades at the
    # same level, so it continues the series. Jumla is a premium grade and is left out.
    "apple_local":  {"label": "Apple (Local)", "names": ["Apple(Jholey)", "स्याउ(झोले)", "स्याउ(मुस्ताङ्ग)"],
                     "note": "Jholey until July 2026, Mustang after (Kalimati renamed the listing)"},
}
SERIES_CODES = {k: i for i, k in enumerate(SERIES)}

# Defaults; each can be changed on the page (stored in the settings table).
DEFAULT_COSTS = {
    "potato_red":   {"loss_pct_week": 0.45, "hold_cost_day": 0.01, "interest_pct_year": 12.0, "min_gain": 1.0},
    "potato_white": {"loss_pct_week": 0.45, "hold_cost_day": 0.01, "interest_pct_year": 12.0, "min_gain": 1.0},
    "apple_fuji":   {"loss_pct_week": 0.50, "hold_cost_day": 0.01, "interest_pct_year": 12.0, "min_gain": 5.0},
    "apple_local":  {"loss_pct_week": 0.50, "hold_cost_day": 0.01, "interest_pct_year": 12.0, "min_gain": 5.0},
}
COST_FIELDS = list(DEFAULT_COSTS["potato_red"])
MIN_CONFIDENCE = 0.60      # hold only if P(holding beats selling now) >= this

FEATURES = ["series", "bs_month", "doy_sin", "doy_cos",
            "ret_1", "ret_7", "ret_14", "ret_28", "ret_56",
            "dev_ma7", "dev_ma28", "dev_ma91", "dev_ma365", "vol_28", "season_h"]
CATEGORICAL = ["series", "bs_month"]


# ── Data ──────────────────────────────────────────────────────────────────────

@lru_cache(maxsize=8192)
def _bs_month(d: date) -> int:
    return nepali_datetime.date.from_datetime_date(d).month


def load_series(key):
    """Daily price series with short gaps filled; columns price, observed."""
    names = SERIES[key]["names"]
    conn = market_data.get_conn()
    market_data.init_tables(conn)
    q = f"SELECT price_date, name, avg_price FROM kalimati_raw WHERE name IN ({','.join('?' * len(names))})"
    df = pd.read_sql_query(q, conn, params=names)
    conn.close()
    if df.empty:
        return pd.DataFrame(columns=["price", "observed"])
    df["rank"] = df["name"].map({n: i for i, n in enumerate(names)})
    df = df.sort_values(["price_date", "rank"]).drop_duplicates("price_date")
    s = df.set_index(pd.to_datetime(df["price_date"]))["avg_price"].astype(float)
    s = s[s > 0]
    full = pd.DataFrame(index=pd.date_range(s.index.min(), s.index.max(), freq="D"))
    full["observed"] = s.reindex(full.index).notna()
    full["price"] = s.reindex(full.index).ffill(limit=MAX_FILL_DAYS)
    return full


def build_frame(key, horizon):
    """One row per day: features known that day plus the target h days later."""
    df = load_series(key)
    if df.empty:
        return df
    lp = np.log(df["price"])
    out = pd.DataFrame(index=df.index)
    out["series"] = SERIES_CODES[key]
    out["bs_month"] = [_bs_month(d.date()) for d in df.index]
    doy = df.index.day_of_year.values
    out["doy_sin"], out["doy_cos"] = np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)
    for k in (1, 7, 14, 28, 56):
        out[f"ret_{k}"] = lp - lp.shift(k)
    for w in (7, 28, 91, 365):
        out[f"dev_ma{w}"] = lp - np.log(df["price"].rolling(w, min_periods=max(3, w // 3)).mean())
    out["vol_28"] = lp.diff().rolling(28, min_periods=10).std()
    # What happened over the same h days in each of the last 3 years.
    past = [lp.shift(365 * y - horizon) - lp.shift(365 * y) for y in (1, 2, 3)]
    out["season_h"] = pd.concat(past, axis=1).mean(axis=1)
    out["price"] = df["price"]
    out["observed"] = df["observed"]
    out["target"] = lp.shift(-horizon) - lp
    out["target_observed"] = df["observed"].shift(-horizon).fillna(False).astype(bool)
    out["future_price"] = df["price"].shift(-horizon)
    return out


def training_frame(horizon):
    frames = [build_frame(k, horizon) for k in SERIES]
    frames = [f.assign(key=k) for f, k in zip(frames, SERIES) if not f.empty]
    return pd.concat(frames)


# ── Models ────────────────────────────────────────────────────────────────────

def _new_model(q):
    return HistGradientBoostingRegressor(
        loss="quantile", quantile=q, learning_rate=0.05, max_iter=300,
        max_leaf_nodes=15, min_samples_leaf=40, l2_regularization=1.0,
        categorical_features=[FEATURES.index(c) for c in CATEGORICAL], random_state=0,
    )


def _trainable(df):
    m = df["observed"] & df["target_observed"] & df["target"].notna() & df["price"].notna()
    return df[m]


def fit_models(df):
    X, y = df[FEATURES], df["target"]
    return {q: _new_model(q).fit(X, y) for q in QUANTILES}


def predict_quantiles(models, X):
    """Array (n, len(QUANTILES)) of predicted log price changes, sorted per row."""
    preds = np.column_stack([models[q].predict(X[FEATURES]) for q in QUANTILES])
    return np.sort(preds, axis=1)


# ── Calibration ───────────────────────────────────────────────────────────────
# Fitted on out-of-sample backtest predictions only. Two corrections per
# product and horizon:
#   w    : how much of the predicted median move to trust (0 = "no change")
#   e80/e50 : how far to widen the 10-90 / 25-75 ranges so they actually
#             contain 80% / 50% of past outcomes (conformal adjustment)
QCOLS = [f"q{int(q * 100)}" for q in QUANTILES]
MIN_CAL_ROWS = 700        # about two years of daily out-of-sample predictions


CONFORMAL_WINDOW = 730    # widen ranges using the most recent ~2 years of errors


def _season(g):
    return np.nan_to_num(np.asarray(g, dtype=float))


def _fit_cal(g):
    """Middle forecast := a * model median + b * past-years move, with a, b
    chosen to minimise past absolute error; then conformal range widening."""
    if len(g) < MIN_CAL_ROWS:
        return None
    g = g.sort_index()
    y = g["target"].to_numpy()
    q = g[QCOLS].to_numpy()
    s = _season(g["season_h"])
    grid = np.linspace(0, 1, 11)
    err, a, b = min((np.abs(y - (a * q[:, 2] + b * s)).mean(), a, b) for a in grid for b in grid)
    q = q + ((a * q[:, 2] + b * s) - q[:, 2])[:, None]
    yr, qr = y[-CONFORMAL_WINDOW:], q[-CONFORMAL_WINDOW:]
    e80 = float(np.quantile(np.maximum(qr[:, 0] - yr, yr - qr[:, 4]), 0.8))
    e50 = float(np.quantile(np.maximum(qr[:, 1] - yr, yr - qr[:, 3]), 0.5))
    return {"a": float(a), "b": float(b), "e80": e80, "e50": e50, "n": int(len(g))}


def fit_calibration(raw):
    """raw: backtest rows for one horizon. Returns {key: cal, '_all': cal}."""
    cal = {k: _fit_cal(g) for k, g in raw.groupby("key")}
    cal["_all"] = _fit_cal(raw)
    return cal


def apply_calibration(qs, key, cal, season):
    c = (cal or {}).get(key) or (cal or {}).get("_all")
    qs = np.array(qs, dtype=float, ndmin=2)
    if not c:
        return qs
    med = c["a"] * qs[:, 2] + c["b"] * _season(season)
    qs = qs + (med - qs[:, 2])[:, None]
    qs[:, 0] -= c["e80"]
    qs[:, 4] += c["e80"]
    qs[:, 1] -= c["e50"]
    qs[:, 3] += c["e50"]
    return np.sort(qs, axis=1)


def load_calibration():
    f = MODEL_DIR / "calibration.json"
    if not f.exists():
        return {}
    return {int(h): v for h, v in json.loads(f.read_text()).items()}


def train_all():
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    info = {"trained_at": datetime.now().isoformat(timespec="seconds"), "horizons": {}}
    for h in HORIZONS:
        df = _trainable(training_frame(h))
        models = fit_models(df)
        joblib.dump(models, MODEL_DIR / f"q_h{h}.joblib")
        info["horizons"][h] = {"rows": int(len(df)), "data_end": str(df.index.max().date())}
    (MODEL_DIR / "train_info.json").write_text(json.dumps(info, indent=2))
    return info


@lru_cache(maxsize=1)
def _load_models(stamp):
    return {h: joblib.load(MODEL_DIR / f"q_h{h}.joblib") for h in HORIZONS}


def load_models():
    f = MODEL_DIR / "train_info.json"
    if not f.exists():
        return None
    return _load_models(f.stat().st_mtime)


# ── Decision rule ─────────────────────────────────────────────────────────────

def _hold_terms(p0, h, c):
    keep = 1 - c["loss_pct_week"] / 100 * h / 7
    cost = c["hold_cost_day"] * h + p0 * c["interest_pct_year"] / 100 * h / 365
    return keep, cost


def evaluate_hold(p0, qs, h, c):
    """Median net gain per kg of holding h days, and P(holding beats selling now)."""
    keep, cost = _hold_terms(p0, h, c)
    gains = p0 * np.exp(qs) * keep - cost - p0           # gain at each predicted percentile
    breakeven = np.log((p0 + cost) / (p0 * keep))        # price change needed to break even
    p_beat = 1 - float(np.interp(breakeven, qs, QUANTILES, left=0.0, right=1.0))
    p_beat = min(max(p_beat, 0.0), 1.0)
    return float(gains[QUANTILES.index(0.5)]), p_beat


def recommend(p0, qs_by_h, c):
    options = []
    for h, qs in qs_by_h.items():
        gain, p_beat = evaluate_hold(p0, qs, h, c)
        options.append({"h": h, "gain": gain, "p_beat": p_beat})
    best = max(options, key=lambda o: o["gain"])
    if best["gain"] >= c["min_gain"] and best["p_beat"] >= MIN_CONFIDENCE:
        action = "hold"
    elif best["gain"] > 0:
        action = "lean_sell"
    else:
        action = "sell"
    return action, best, options


# ── Live forecast ─────────────────────────────────────────────────────────────

def trusted_horizons(key):
    """Horizons where the backtest showed the model beating "price stays the same".
    Hold advice is only given at these horizons."""
    m = load_metrics()
    if not m:
        return []
    return [r["h"] for r in m["forecast"] if r["key"] == key and r["mae_model"] < r["mae_no_change"]]


def get_costs(settings):
    out = {}
    for k, d in DEFAULT_COSTS.items():
        out[k] = {}
        for f, v in d.items():
            try:
                out[k][f] = float(settings.get(f"price_{k}_{f}", v))
            except (TypeError, ValueError):
                out[k][f] = v
    return out


def past_years_opinion(key, hist, last_day, p0, c, years=3):
    """Second opinion: what holding from this calendar date earned in each of
    the last 3 years. Same rule as "Follow past years" in the backtest: hold
    at the horizon with the best average move if that clears the minimum gain."""
    price = hist["price"]
    per_h = []
    for h in HORIZONS:
        moves = []
        for y in range(1, years + 1):
            d0 = last_day - pd.Timedelta(days=365 * y)
            d1 = d0 + pd.Timedelta(days=h)
            if d0 in price.index and d1 in price.index and pd.notna(price[d0]) and pd.notna(price[d1]):
                moves.append({"year": int(d0.year), "move": float(np.log(price[d1] / price[d0]))})
        if not moves:
            continue
        keep, cost = _hold_terms(p0, h, c)
        gain_of = lambda m: p0 * np.exp(m) * keep - cost - p0
        avg = float(np.mean([m["move"] for m in moves]))
        per_h.append({
            "h": h, "gain": float(gain_of(avg)), "years": len(moves),
            "paid": int(sum(gain_of(m["move"]) > 0 for m in moves)),
            "moves_pct": [{"year": m["year"], "pct": round((np.exp(m["move"]) - 1) * 100, 1)} for m in moves],
        })
    if not per_h:
        return None
    best = max(per_h, key=lambda o: o["gain"])
    action = "hold" if best["gain"] >= c["min_gain"] else "sell"
    m = load_metrics() or {}
    tested = next((d["avg_gain_per_week"] for d in m.get("decision", []) if d["key"] == key), None)
    return {"action": action, "best": best, "options": per_h, "tested": tested}


def room_advice(room, r, trusted_qs, c):
    """Combine the price advice with the room's measured condition."""
    import storage_monitor
    status = room["assessment"]["status"]
    out = {"id": room["id"], "name": room["name"], "quantity_kg": room["quantity_kg"],
           "status": status, "value": room["quantity_kg"] * r["price"],
           "messages": room["assessment"]["messages"]}
    if status == "act":
        out.update(advice="inspect_sell",
                   reason="Sensors show a quality problem. Inspect now and sell the affected stock first, "
                          "whatever the price forecast says.")
        return out
    if not trusted_qs:
        out.update(advice="no_signal", reason="No reliable price signal; condition is "
                   + ("fine." if status == "good" else "worth watching, so don't plan a long hold."))
        return out
    c = dict(c)
    if status == "watch":
        c["loss_pct_week"] += storage_monitor.WATCH_EXTRA_LOSS_PCT_WEEK
    action, best, _ = recommend(r["price"], trusted_qs, c)
    out.update(advice=action, best=best)
    if status == "watch":
        out["reason"] = (f"Readings need watching, so we assume {storage_monitor.WATCH_EXTRA_LOSS_PCT_WEEK}% "
                         "extra weight loss per week when deciding.")
    return out


_PUBLIC_CACHE = {}


def forecast_all(settings, rooms_by_series=None):
    models = load_models()
    calibration = load_calibration()
    costs = get_costs(settings)
    results = []
    for key, meta in SERIES.items():
        r = {"key": key, "label": meta["label"], "note": meta.get("note"), "costs": costs[key]}
        hist = load_series(key)
        if hist.empty:
            r["status"] = "no_data"
            results.append(r)
            continue
        obs = hist[hist["observed"]]
        last_day = obs.index.max()
        r["last_date"] = str(last_day.date())
        r["price"] = float(obs["price"].iloc[-1])
        tail = obs[obs.index >= last_day - pd.Timedelta(days=180)]
        r["history"] = {"dates": [str(d.date()) for d in tail.index], "prices": [round(float(p), 2) for p in tail["price"]]}
        from db_path import price_snapshot_date
        snap = price_snapshot_date()
        r["price_snapshot"] = str(snap) if snap else None
        age = (pd.Timestamp(snap or date.today()) - last_day).days
        r["age_days"] = age
        if models is None:
            r["status"] = "no_model"
        elif age > STALE_DAYS:
            r["status"] = "stale"
        else:
            qs_by_h = {}
            for h in HORIZONS:
                ck = (key, h, str(last_day))
                if snap and ck in _PUBLIC_CACHE:     # public demo: prices never change between resets
                    raw, season_h = _PUBLIC_CACHE[ck]
                else:
                    row = build_frame(key, h).loc[[last_day]]
                    raw, season_h = predict_quantiles(models[h], row), row["season_h"]
                    if snap:
                        _PUBLIC_CACHE[ck] = (raw, season_h)
                qs_by_h[h] = apply_calibration(raw, key, calibration.get(h), season_h)[0]
            trusted = trusted_horizons(key)
            action, best, options = recommend(r["price"], {h: qs_by_h[h] for h in trusted} or qs_by_h, costs[key])
            if not trusted:
                action = "no_signal"
            else:
                trusted_opts = {o["h"]: o for o in options}
                options = [trusted_opts.get(h) or {"h": h, **dict(zip(("gain", "p_beat"), evaluate_hold(r["price"], qs_by_h[h], h, costs[key])))}
                           for h in HORIZONS]
            for o in options:
                o["trusted"] = o["h"] in trusted
            r.update(status="ok", action=action, best=best, options=options)
            r["past"] = past_years_opinion(key, hist, last_day, r["price"], costs[key])
            r["rooms"] = [room_advice(room, r, {h: qs_by_h[h] for h in trusted}, costs[key])
                          for room in (rooms_by_series or {}).get(key, [])]
            r["bands"] = {
                str(h): [round(r["price"] * float(np.exp(q)), 2) for q in qs_by_h[h]] for h in HORIZONS
            }
        results.append(r)
    return results


# ── Backtest ──────────────────────────────────────────────────────────────────

def evaluate(first_raw_year=2018, first_report_year=2020):
    """Walk forward one year at a time: train only on data whose outcome was
    known before the test year starts, then predict that year. Calibration for
    year Y is fitted on the out-of-sample predictions of years before Y."""
    reported, calibration = [], {}
    last_year = date.today().year
    for h in HORIZONS:
        df = _trainable(training_frame(h))
        raw_parts = []
        for year in range(first_raw_year, last_year + 1):
            start = pd.Timestamp(f"{year}-01-01")
            train = df[df.index + pd.Timedelta(days=h) < start]
            test = df[(df.index >= start) & (df.index < pd.Timestamp(f"{year + 1}-01-01"))]
            if test.empty or len(train) < 1000:
                continue
            part = test[["key", "price", "future_price", "target", "season_h"]].copy()
            part[QCOLS] = predict_quantiles(fit_models(train), test)
            part["h"], part["test_year"] = h, year
            if year >= first_report_year:
                prior = pd.concat(raw_parts) if raw_parts else None
                cal = fit_calibration(prior) if prior is not None else {}
                cal_part = part.copy()
                for key, idx in cal_part.groupby("key").groups.items():
                    cal_part.loc[idx, QCOLS] = apply_calibration(cal_part.loc[idx, QCOLS].to_numpy(), key, cal,
                                                                  cal_part.loc[idx, "season_h"])
                reported.append(cal_part)
            raw_parts.append(part)
            print(f"h={h:2d} {year}: train {len(train):6d}  test {len(test):5d}", flush=True)
        calibration[h] = fit_calibration(pd.concat(raw_parts))
    P = pd.concat(reported)
    P.index.name = "date"
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    P.to_csv(MODEL_DIR / "backtest_predictions.csv")
    (MODEL_DIR / "calibration.json").write_text(json.dumps(calibration, indent=2))
    metrics = summarize_backtest(P)
    metrics["evaluated_at"] = datetime.now().isoformat(timespec="seconds")
    (MODEL_DIR / "backtest_metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False))
    return metrics


def summarize_backtest(P):
    out = {"forecast": [], "decision": []}
    P = P.copy()
    P["pred_price"] = P["price"] * np.exp(P["q50"])
    P["season_price"] = P["price"] * np.exp(P["season_h"].fillna(0))
    for (key, h), g in P.groupby(["key", "h"]):
        actual = g["future_price"]
        big = (g["target"].abs() > 0.05) & (g["q50"].abs() > 0.005)
        out["forecast"].append({
            "key": key, "label": SERIES[key]["label"], "h": int(h), "n": int(len(g)),
            "period": f"{g.index.min().date()} to {g.index.max().date()}",
            "mae_model": round(float((g["pred_price"] - actual).abs().mean()), 2),
            "mae_no_change": round(float((g["price"] - actual).abs().mean()), 2),
            "mae_last_years": round(float((g["season_price"] - actual).abs().mean()), 2),
            "mape_model": round(float(((g["pred_price"] - actual).abs() / actual).mean() * 100), 1),
            "direction_big_moves": round(float((np.sign(g.loc[big, "q50"]) == np.sign(g.loc[big, "target"])).mean() * 100), 1) if big.any() else None,
            "coverage_80": round(float(((g["target"] >= g["q10"]) & (g["target"] <= g["q90"])).mean() * 100), 1),
        })

    # Sell/hold decision once a week (Sundays) with default costs, all horizons together.
    qcols = [f"q{int(q * 100)}" for q in QUANTILES]
    for key in SERIES:
        c = DEFAULT_COSTS[key]
        S = P[P["key"] == key]
        days = sorted(d for d in set(S.index) if d.dayofweek == 6)
        rows = []
        for d in days:
            day = S.loc[[d]]
            if day["h"].nunique() < len(HORIZONS):
                continue
            day = day.set_index("h")
            p0 = float(day["price"].iloc[0])
            qs_by_h = {h: day.loc[h, qcols].to_numpy(dtype=float) for h in HORIZONS}
            action, best, _ = recommend(p0, qs_by_h, c)

            def realized(h):
                keep, cost = _hold_terms(p0, h, c)
                return float(day.loc[h, "future_price"]) * keep - cost - p0

            def seasonal_choice():
                g = {h: p0 * np.exp(float(day.loc[h, "season_h"])) * _hold_terms(p0, h, c)[0]
                        - _hold_terms(p0, h, c)[1] - p0
                     for h in HORIZONS if pd.notna(day.loc[h, "season_h"])}
                if not g:
                    return 0.0
                h = max(g, key=g.get)
                return realized(h) if g[h] >= c["min_gain"] else 0.0

            rows.append({
                "date": d, "action": action, "best_h": best["h"],
                "model": realized(best["h"]) if action == "hold" else 0.0,
                "always_hold_28": realized(28),
                "last_years_rule": seasonal_choice(),
                "perfect": max([0.0] + [realized(h) for h in HORIZONS]),
            })
        if not rows:
            continue
        R = pd.DataFrame(rows)
        holds = R[R["action"] == "hold"]
        out["decision"].append({
            "key": key, "label": SERIES[key]["label"], "weeks": int(len(R)),
            "period": f"{R['date'].min().date()} to {R['date'].max().date()}",
            "hold_weeks": int(len(holds)),
            "hold_win_rate": round(float((holds["model"] > 0).mean() * 100), 1) if len(holds) else None,
            "avg_gain_when_hold": round(float(holds["model"].mean()), 2) if len(holds) else None,
            "avg_gain_per_week": {
                "model": round(float(R["model"].mean()), 2),
                "always_hold_28": round(float(R["always_hold_28"].mean()), 2),
                "last_years_rule": round(float(R["last_years_rule"].mean()), 2),
                "perfect_hindsight": round(float(R["perfect"].mean()), 2),
            },
        })
    return out


def load_metrics():
    f = MODEL_DIR / "backtest_metrics.json"
    return json.loads(f.read_text()) if f.exists() else None


def train_info():
    f = MODEL_DIR / "train_info.json"
    return json.loads(f.read_text()) if f.exists() else None


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "forecast"
    if cmd == "train":
        print(json.dumps(train_all(), indent=2))
    elif cmd == "evaluate":
        print(json.dumps(evaluate(), indent=2, ensure_ascii=False))
    else:
        import database
        for r in forecast_all(database.get_all_settings()):
            print(r["label"], r.get("status"), r.get("price"), r.get("last_date"), r.get("action"), r.get("best"))
