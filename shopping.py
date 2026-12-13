"""의약품 정보(식약처 e약은요 API)와 관련 뉴스 수집(웹 크롤링)."""
import os
import re
from collections import Counter

import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup

DRUG_URL = "https://apis.data.go.kr/1471000/DrbEasyDrugInfoService/getDrbEasyDrugList"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36")

STOPWORDS = {"한포진", "있는", "하는", "위한", "대한", "통해", "에서", "으로", "그리고", "이번",
             "기자", "뉴스", "관련", "지난", "오늘", "올해", "가장", "모든", "하고", "있다", "까지"}

DRUG_FIELDS = {
    "efcyQesitm": "효능", "useMethodQesitm": "사용법", "atpnWarnQesitm": "사용 전 경고",
    "atpnQesitm": "주의사항", "intrcQesitm": "함께 쓰면 안 되는 약·음식", "seQesitm": "부작용",
    "depositMethodQesitm": "보관법",
}


def service_key() -> str | None:
    """공공데이터포털 인증키 (심평원·식약처 공용)."""
    for sec in ["datagokr", "hira"]:
        try:
            v = st.secrets[sec]["service_key"]
            if v:
                return v
        except Exception:
            continue
    return None


def clean_html(text: str) -> str:
    return BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True)


@st.cache_data(ttl=60 * 60 * 24, show_spinner=False)
def search_drugs(name: str, n: int = 30) -> pd.DataFrame:
    """식약처 의약품개요정보(e약은요)에서 제품명으로 검색."""
    r = requests.get(DRUG_URL, params={
        "serviceKey": service_key(), "itemName": name, "pageNo": 1, "numOfRows": n, "type": "json",
    }, timeout=15)
    r.raise_for_status()
    try:
        js = r.json()
    except ValueError:
        raise RuntimeError(r.text[:200])
    body = js.get("body", {})
    items = body.get("items") or []
    if isinstance(items, dict):
        items = items.get("item", [])
    if isinstance(items, dict):
        items = [items]
    df = pd.DataFrame(items)
    if df.empty:
        return df
    for c in DRUG_FIELDS:
        if c in df:
            df[c] = df[c].map(clean_html)
    return df


@st.cache_data(ttl=60 * 60, show_spinner=False)
def crawl_news(keyword: str = "한포진") -> pd.DataFrame:
    """구글 뉴스 RSS를 requests + BeautifulSoup으로 크롤링 (Ch12 방식).
    """
    rows = []
    try:
        url = "https://news.google.com/rss/search"
        r = requests.get(url, params={"q": keyword, "hl": "ko", "gl": "KR", "ceid": "KR:ko"},
                         headers={"User-Agent": UA}, timeout=10)
        r.raise_for_status()
        soup = BeautifulSoup(r.content, "xml")
        for item in soup.find_all("item")[:60]:
            title = item.title.get_text(strip=True)
            source = item.source.get_text(strip=True) if item.source else ""
            if source and title.endswith(f" - {source}"):
                title = title[: -len(source) - 3]
            rows.append({
                "제목": title, "언론사": source,
                "날짜": pd.to_datetime(item.pubDate.get_text(), errors="coerce"),
                "링크": item.link.get_text(strip=True),
            })
    except Exception:
        rows = []
    df = pd.DataFrame(rows)
    if not df.empty:
        df["날짜"] = pd.to_datetime(df["날짜"], utc=True).dt.tz_convert("Asia/Seoul").dt.date
        df = df.sort_values("날짜", ascending=False)
    return df


def word_counts(titles: list[str], keyword: str) -> Counter:
    words = []
    for t in titles:
        for w in re.findall(r"[A-Za-z0-9]+|[가-힣]+", t):
            if len(w) >= 2 and w not in STOPWORDS and w != keyword:
                words.append(w)
    return Counter(words)


def korean_font() -> str | None:
    """워드클라우드용 한글 폰트 경로 (Streamlit Cloud: packages.txt의 fonts-nanum)."""
    candidates = [
        "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
        "C:/Windows/Fonts/malgun.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
        "/Library/Fonts/AppleGothic.ttf",
        os.path.join(os.path.dirname(__file__), "fonts", "NanumGothic.ttf"),
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None
