"""건강보험심사평가원 병원정보서비스 API로 피부과 의료기관 조회."""
import pandas as pd
import requests
import streamlit as st

URL = "https://apis.data.go.kr/B551182/hospInfoServicev2/getHospBasisList"
DERMATOLOGY = "14"  # 진료과목 코드: 피부과

SIDO_CODES = {
    "서울": "110000", "부산": "210000", "인천": "220000", "대구": "230000", "광주": "240000",
    "대전": "250000", "울산": "260000", "세종": "410000", "경기": "310000", "강원": "320000",
    "충북": "330000", "충남": "340000", "전북": "350000", "전남": "360000", "경북": "370000",
    "경남": "380000", "제주": "390000",
}


def configured() -> bool:
    from shopping import service_key
    return bool(service_key())


def _items(js: dict) -> tuple[list, int]:
    body = js.get("response", {}).get("body", {})
    total = int(body.get("totalCount") or 0)
    items = body.get("items") or {}
    if isinstance(items, dict):
        items = items.get("item", [])
    if isinstance(items, dict):
        items = [items]
    return items, total


def _get(params: dict) -> dict:
    """공공데이터포털은 해외 서버에서 응답이 느릴 때가 있어 https → http 순서로 재시도한다."""
    last = None
    for url in [URL, URL.replace("https://", "http://")]:
        for _ in range(1):
            try:
                r = requests.get(url, params=params, timeout=25)
                r.raise_for_status()
                try:
                    return r.json()
                except ValueError:
                    raise RuntimeError(r.text[:200])
            except RuntimeError:
                raise
            except Exception as e:
                last = e
    raise last


@st.cache_data(ttl=60 * 60 * 24, show_spinner=False)
def dermatology_clinics(region: str, dong: str = "", max_rows: int = 600) -> pd.DataFrame:
    sido = SIDO_CODES.get(region, "110000")
    rows, page, per_page = [], 1, 100
    while True:
        params = {
            "serviceKey": __import__("shopping").service_key(),
            "sidoCd": sido, "dgsbjtCd": DERMATOLOGY,
            "numOfRows": per_page, "pageNo": page, "_type": "json",
        }
        if dong:
            params["emdongNm"] = dong
        items, total = _items(_get(params))
        rows.extend(items)
        if not items or len(rows) >= min(total, max_rows):
            break
        page += 1
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = df.rename(columns={
        "yadmNm": "기관명", "clCdNm": "종별", "addr": "주소", "telno": "전화번호",
        "hospUrl": "홈페이지", "sgguCdNm": "시군구", "emdongNm": "읍면동",
        "drTotCnt": "의사 수", "XPos": "lon", "YPos": "lat",
    })
    df["lat"] = pd.to_numeric(df.get("lat"), errors="coerce")
    df["lon"] = pd.to_numeric(df.get("lon"), errors="coerce")
    keep = [c for c in ["기관명", "종별", "시군구", "읍면동", "주소", "전화번호", "의사 수", "홈페이지", "lat", "lon"] if c in df.columns]
    return df[keep].dropna(subset=["lat", "lon"])
