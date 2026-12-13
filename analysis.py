"""기록 + 날씨 결합, 추세 판단, 머신러닝 예측."""
from datetime import timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import KFold, cross_val_score

import weather

FEATURES = {
    "temp_mean": "평균 기온(°C)",
    "humidity": "평균 습도(%)",
    "temp_range": "일교차(°C)",
    "temp_change": "전날 대비 기온 변화(°C)",
    "precipitation": "강수량(mm)",
}
MIN_RECORDS = 14


def with_weather(records: pd.DataFrame, region: str) -> pd.DataFrame:
    """증상 기록에 날씨 파생 변수를 붙인다. 비어 있는 날씨는 API로 채운다."""
    df = records.copy()
    if df.empty:
        return df
    start = df["record_date"].min().date() - timedelta(days=1)
    end = df["record_date"].max().date()
    w = weather.get_weather(region, start, end)
    if not w.empty:
        w = w.sort_values("date")
        w["temp_change"] = w["temp_mean"].diff()
        w = w.rename(columns={c: f"w_{c}" for c in w.columns if c != "date"})
        df = df.merge(w, left_on="record_date", right_on="date", how="left").drop(columns="date")
        for c in ["temp_mean", "temp_max", "temp_min", "humidity", "precipitation"]:
            df[c] = df[c].fillna(df[f"w_{c}"])
        df["temp_change"] = df["w_temp_change"]
        df = df.drop(columns=[c for c in df.columns if c.startswith("w_")])
    else:
        df["temp_change"] = np.nan
    df["temp_range"] = df["temp_max"] - df["temp_min"]
    return df


def symptom_score(df: pd.DataFrame) -> pd.Series:
    """가려움(1~5) + 증상 개수(피남·물집·진물·갈라짐)를 합친 0~9점 종합 점수."""
    flags = df[["bleeding", "blisters", "oozing", "cracking"]].fillna(False).astype(int).sum(axis=1)
    return df["itch"] + flags


def trend_status(records: pd.DataFrame) -> dict:
    """최근 7일과 그 이전 7일을 비교해 악화 여부를 판단."""
    r = records.dropna(subset=["itch"]).copy()
    if r.empty:
        return {"level": "none", "msg": "아직 증상 기록이 없어요."}
    last = r["record_date"].max()
    recent = r[r["record_date"] > last - pd.Timedelta(days=7)]
    before = r[(r["record_date"] <= last - pd.Timedelta(days=7)) & (r["record_date"] > last - pd.Timedelta(days=14))]
    reasons = []
    worse = False
    if len(before) >= 3 and len(recent) >= 3:
        diff = recent["itch"].mean() - before["itch"].mean()
        if diff >= 0.7:
            worse = True
            reasons.append(f"최근 7일 평균 가려움이 이전 7일보다 {diff:.1f}점 높아요")
    else:
        diff = None
    bleed = recent["bleeding"].fillna(False).sum()
    if bleed >= 3:
        worse = True
        reasons.append(f"최근 7일 중 {int(bleed)}일 피가 났어요")
    tail = r.tail(3)["change"].dropna()
    if len(tail) == 3 and (tail == 1).all():
        worse = True
        reasons.append("3일 연속 '어제보다 심해짐'으로 기록했어요")
    if worse:
        return {"level": "worse", "msg": " · ".join(reasons), "diff": diff}
    if diff is not None and diff <= -0.7:
        return {"level": "better", "msg": f"최근 7일 평균 가려움이 이전보다 {abs(diff):.1f}점 낮아졌어요", "diff": diff}
    return {"level": "stable", "msg": "최근 증상이 비슷한 수준으로 유지되고 있어요", "diff": diff}


def correlations(df: pd.DataFrame) -> pd.DataFrame:
    d = df.dropna(subset=["itch"])
    rows = []
    for col, label in FEATURES.items():
        x = d[[col, "itch"]].dropna()
        if len(x) >= 5 and x[col].std() > 0:
            rows.append({"변수": label, "상관계수": round(x[col].corr(x["itch"]), 2), "데이터 수": len(x)})
    return pd.DataFrame(rows)


def train_models(df: pd.DataFrame) -> dict | None:
    """선형회귀와 랜덤포레스트를 교차검증으로 비교하고, 더 나은 모델을 전체 데이터로 학습."""
    d = df.dropna(subset=["itch"] + list(FEATURES)).copy()
    if len(d) < MIN_RECORDS:
        return None
    X, y = d[list(FEATURES)], d["itch"].astype(float)
    k = min(5, len(d) // 4)
    cv = KFold(n_splits=max(k, 2), shuffle=True, random_state=42)
    candidates = {
        "선형회귀": LinearRegression(),
        "랜덤포레스트": RandomForestRegressor(n_estimators=200, max_depth=4, random_state=42),
    }
    scores = {}
    for name, m in candidates.items():
        scores[name] = float(np.mean(cross_val_score(m, X, y, cv=cv, scoring="r2")))
    best = max(scores, key=scores.get)
    model = candidates[best].fit(X, y)
    if best == "선형회귀":
        imp = pd.DataFrame({"변수": [FEATURES[c] for c in FEATURES], "영향": model.coef_})
    else:
        imp = pd.DataFrame({"변수": [FEATURES[c] for c in FEATURES], "영향": model.feature_importances_})
    return {
        "model": model, "best": best, "scores": scores, "n": len(d),
        "importance": imp, "mean": float(y.mean()), "std": float(y.std() or 1.0),
    }


def predict_forecast(result: dict, fc: pd.DataFrame, last_temp: float | None) -> pd.DataFrame:
    """예보 날씨로 앞으로 며칠의 가려움을 예측하고 위험도를 붙인다."""
    f = fc.copy().sort_values("date")
    prev = f["temp_mean"].shift(1)
    if last_temp is not None and len(f):
        prev.iloc[0] = last_temp
    f["temp_change"] = (f["temp_mean"] - prev).fillna(0)
    f["temp_range"] = f["temp_max"] - f["temp_min"]
    f["예측 가려움"] = np.clip(result["model"].predict(f[list(FEATURES)]), 1, 5).round(1)
    hi = result["mean"] + 0.5 * result["std"]
    lo = result["mean"] - 0.5 * result["std"]
    f["위험도"] = np.where(f["예측 가려움"] >= hi, "높음", np.where(f["예측 가려움"] <= lo, "낮음", "보통"))
    return f
