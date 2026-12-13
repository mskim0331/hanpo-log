"""Open-Meteo 날씨 API (API 키 불필요).

- 과거 날씨: archive-api (약 5일 지연)
- 최근 + 예보: forecast API (past_days 최대 92일, 예보 최대 16일)
시간별 값을 받아 하루 단위(평균/최고/최저 기온, 평균 습도, 강수량)로 직접 집계한다.
"""
from datetime import date, timedelta

import pandas as pd
import requests
import streamlit as st

# 시·도 대표 좌표 (날씨 조회 기준)
REGIONS = {
    "서울": (37.5665, 126.9780), "부산": (35.1796, 129.0756), "대구": (35.8714, 128.6014),
    "인천": (37.4563, 126.7052), "광주": (35.1595, 126.8526), "대전": (36.3504, 127.3845),
    "울산": (35.5384, 129.3114), "세종": (36.4800, 127.2890), "경기": (37.2636, 127.0286),
    "강원": (37.8813, 127.7298), "충북": (36.6424, 127.4890), "충남": (36.6014, 126.6608),
    "전북": (35.8242, 127.1480), "전남": (34.9906, 126.4817), "경북": (36.5684, 128.7294),
    "경남": (35.2280, 128.6811), "제주": (33.4996, 126.5312),
}

HOURLY = "temperature_2m,relative_humidity_2m,precipitation"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"


def _to_daily(js: dict) -> pd.DataFrame:
    h = pd.DataFrame(js["hourly"])
    h["time"] = pd.to_datetime(h["time"])
    h["date"] = h["time"].dt.normalize()
    d = h.groupby("date").agg(
        temp_mean=("temperature_2m", "mean"),
        temp_max=("temperature_2m", "max"),
        temp_min=("temperature_2m", "min"),
        humidity=("relative_humidity_2m", "mean"),
        precipitation=("precipitation", "sum"),
    ).round(1)
    # 하루 24시간 중 값이 거의 없는 날은 제외
    counts = h.groupby("date")["temperature_2m"].count()
    return d[counts >= 12].reset_index()


@st.cache_data(ttl=60 * 60 * 6, show_spinner=False)
def _archive(lat, lon, start: str, end: str) -> pd.DataFrame:
    r = requests.get(ARCHIVE_URL, params={
        "latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
        "hourly": HOURLY, "timezone": "Asia/Seoul",
    }, timeout=20)
    r.raise_for_status()
    return _to_daily(r.json())


@st.cache_data(ttl=60 * 60, show_spinner=False)
def _forecast(lat, lon, past_days: int, forecast_days: int) -> pd.DataFrame:
    r = requests.get(FORECAST_URL, params={
        "latitude": lat, "longitude": lon, "hourly": HOURLY, "timezone": "Asia/Seoul",
        "past_days": past_days, "forecast_days": forecast_days,
    }, timeout=20)
    r.raise_for_status()
    return _to_daily(r.json())


def get_weather(region: str, start: date, end: date) -> pd.DataFrame:
    """start~end 사이 일별 날씨. 실패하면 빈 DataFrame."""
    lat, lon = REGIONS.get(region, REGIONS["서울"])
    today = date.today()
    frames = []
    try:
        split = today - timedelta(days=60)
        if start < split:
            frames.append(_archive(lat, lon, str(start), str(min(end, split - timedelta(days=1)))))
        if end >= split:
            frames.append(_forecast(lat, lon, 61, 1))
    except Exception:
        pass
    if not frames:
        return pd.DataFrame(columns=["date", "temp_mean", "temp_max", "temp_min", "humidity", "precipitation"])
    df = pd.concat(frames).drop_duplicates("date", keep="last")
    mask = (df["date"] >= pd.Timestamp(start)) & (df["date"] <= pd.Timestamp(end))
    return df[mask].sort_values("date").reset_index(drop=True)


def get_day(region: str, d: date) -> dict:
    """특정 날짜 하루 날씨 (기록 저장 시 자동 첨부용)."""
    df = get_weather(region, d, d)
    if df.empty:
        return {}
    row = df.iloc[0]
    return {k: float(row[k]) for k in ["temp_mean", "temp_max", "temp_min", "humidity", "precipitation"]}


def get_forecast(region: str, days: int = 4) -> pd.DataFrame:
    """오늘 포함 앞으로 며칠 예보."""
    lat, lon = REGIONS.get(region, REGIONS["서울"])
    try:
        df = _forecast(lat, lon, 1, days)
    except Exception:
        return pd.DataFrame()
    return df[df["date"] >= pd.Timestamp(date.today())].reset_index(drop=True)
