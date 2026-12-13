"""건강보험심사평가원 병원정보서비스 API로 피부과 의료기관 조회."""
import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup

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


def _get(params: dict) -> tuple[list, int]:
    """XML 응답(이 API의 기본 형식)을 받아 dict 목록으로 바꾼다.
    https가 느리면 http로 한 번 더 시도한다."""
    last = None
    for url in [URL, URL.replace("https://", "http://")]:
        try:
            r = requests.get(url, params=params, timeout=20)
            r.raise_for_status()
        except Exception as e:
            last = e
            continue
        soup = BeautifulSoup(r.content, "xml")
        code = soup.find("resultCode") or soup.find("returnReasonCode")
        if code and code.get_text(strip=True) not in ("00", "0"):
            msg = soup.find("resultMsg") or soup.find("returnAuthMsg") or soup.find("errMsg")
            raise RuntimeError(msg.get_text(strip=True) if msg else r.text[:200])
        total_tag = soup.find("totalCount")
        total = int(total_tag.get_text(strip=True)) if total_tag else 0
        items = [{c.name: c.get_text(strip=True) for c in it.find_all(recursive=False)}
                 for it in soup.find_all("item")]
        return items, total
    raise last


@st.cache_data(ttl=60 * 60 * 24, show_spinner=False)
def dermatology_clinics(region: str, dong: str = "", max_rows: int = 600) -> pd.DataFrame:
    from shopping import service_key
    sido = SIDO_CODES.get(region, "110000")
    rows, page, per_page = [], 1, 100
    while True:
        params = {
            "serviceKey": service_key(), "sidoCd": sido, "dgsbjtCd": DERMATOLOGY,
            "numOfRows": per_page, "pageNo": page,
        }
        if dong:
            params["emdongNm"] = dong
        items, total = _get(params)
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
