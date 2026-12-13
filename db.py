"""Supabase 연결과 데이터 저장/조회.

사용자마다 별도의 Supabase 클라이언트를 st.session_state에 보관한다.
(st.cache_resource로 공유하면 다른 사용자의 로그인 정보가 섞이므로 사용하지 않는다.)
"""
import io
import uuid
from datetime import date

import pandas as pd
import streamlit as st
from PIL import Image, ImageOps
from supabase import create_client

BUCKET = "photos"
RECORD_COLS = [
    "record_date", "itch", "bleeding", "blisters", "oozing", "cracking", "change",
    "sleep_hours", "stress", "products", "memo",
    "temp_mean", "temp_max", "temp_min", "humidity", "precipitation",
]


# ---------------------------------------------------------------------------
# 연결 / 인증
# ---------------------------------------------------------------------------
def is_configured() -> bool:
    try:
        return bool(st.secrets["supabase"]["url"]) and bool(st.secrets["supabase"]["key"])
    except Exception:
        return False


def client():
    if "sb" not in st.session_state:
        st.session_state.sb = create_client(
            st.secrets["supabase"]["url"], st.secrets["supabase"]["key"]
        )
    return st.session_state.sb


def sign_in(email: str, password: str):
    res = client().auth.sign_in_with_password({"email": email, "password": password})
    st.session_state.user = {"id": res.user.id, "email": res.user.email}
    return res


def sign_up(email: str, password: str, nickname: str, region: str):
    res = client().auth.sign_up({"email": email, "password": password})
    if res.session is None:
        # 이메일 확인이 켜져 있는 프로젝트
        return False
    st.session_state.user = {"id": res.user.id, "email": res.user.email}
    save_profile(nickname=nickname, region=region)
    return True


def sign_out():
    try:
        client().auth.sign_out()
    except Exception:
        pass
    for k in list(st.session_state.keys()):
        del st.session_state[k]


def refresh_session():
    """만료된 토큰이 있으면 갱신. 실패하면 로그아웃 처리."""
    if "user" not in st.session_state:
        return
    try:
        sess = client().auth.get_session()
        if sess is None:
            sign_out()
    except Exception:
        sign_out()


def uid() -> str:
    return st.session_state.user["id"]


# ---------------------------------------------------------------------------
# 프로필
# ---------------------------------------------------------------------------
def get_profile() -> dict:
    res = client().table("profiles").select("*").eq("user_id", uid()).execute()
    if res.data:
        return res.data[0]
    save_profile(nickname=st.session_state.user["email"].split("@")[0], region="서울")
    return {"nickname": st.session_state.user["email"].split("@")[0], "region": "서울"}


def save_profile(**fields):
    fields["user_id"] = uid()
    client().table("profiles").upsert(fields, on_conflict="user_id").execute()


# ---------------------------------------------------------------------------
# 증상 기록
# ---------------------------------------------------------------------------
def load_records() -> pd.DataFrame:
    res = (
        client().table("records").select("*").eq("user_id", uid())
        .order("record_date").execute()
    )
    df = pd.DataFrame(res.data)
    if df.empty:
        return pd.DataFrame(columns=RECORD_COLS)
    df["record_date"] = pd.to_datetime(df["record_date"])
    for c in ["temp_mean", "temp_max", "temp_min", "humidity", "precipitation", "sleep_hours"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def upsert_record(row: dict):
    row = {k: v for k, v in row.items() if k in RECORD_COLS}
    row["user_id"] = uid()
    row["record_date"] = str(row["record_date"])
    row["updated_at"] = pd.Timestamp.utcnow().isoformat()
    client().table("records").upsert(row, on_conflict="user_id,record_date").execute()


def upsert_records_bulk(rows: list[dict]):
    clean = []
    for r in rows:
        r = {k: v for k, v in r.items() if k in RECORD_COLS}
        r["user_id"] = uid()
        r["record_date"] = str(r["record_date"])
        clean.append(r)
    for i in range(0, len(clean), 200):
        client().table("records").upsert(clean[i:i + 200], on_conflict="user_id,record_date").execute()


def ensure_record_dates(dates: list[date]):
    """사진만 있는 날짜도 기록 행이 있도록 빈 행을 만든다 (기존 행은 건드리지 않음)."""
    recs = load_records()
    existing = set(recs["record_date"].dt.date) if not recs.empty else set()
    new = [{"user_id": uid(), "record_date": str(d)} for d in sorted(set(dates)) if d not in existing]
    for i in range(0, len(new), 200):
        client().table("records").insert(new[i:i + 200]).execute()


def delete_record(record_date: date):
    client().table("records").delete().eq("user_id", uid()).eq("record_date", str(record_date)).execute()


# ---------------------------------------------------------------------------
# 사진
# ---------------------------------------------------------------------------
def prepare_image(data: bytes, max_side: int = 1280) -> bytes:
    """EXIF 회전 보정 + 크기 축소 + JPEG 변환."""
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def upload_photo(record_date: date, part: str, data: bytes, already_prepared: bool = False):
    jpg = data if already_prepared else prepare_image(data)
    path = f"{uid()}/{record_date}_{part}_{uuid.uuid4().hex[:8]}.jpg"
    client().storage.from_(BUCKET).upload(
        path, jpg, {"content-type": "image/jpeg", "upsert": "true"}
    )
    client().table("photos").insert(
        {"user_id": uid(), "record_date": str(record_date), "part": part, "path": path}
    ).execute()
    return path


def load_photos() -> pd.DataFrame:
    res = (
        client().table("photos").select("*").eq("user_id", uid())
        .order("record_date").execute()
    )
    df = pd.DataFrame(res.data)
    if df.empty:
        return pd.DataFrame(columns=["record_date", "part", "path", "id"])
    df["record_date"] = pd.to_datetime(df["record_date"])
    return df


def signed_urls(paths: list[str], expires: int = 3600) -> dict:
    """경로 목록 -> 임시 URL. 세션 안에서 캐시해 반복 요청을 줄인다."""
    cache = st.session_state.setdefault("url_cache", {})
    need = [p for p in paths if p not in cache]
    for i in range(0, len(need), 100):
        chunk = need[i:i + 100]
        try:
            res = client().storage.from_(BUCKET).create_signed_urls(chunk, expires)
            for item in res:
                url = item.get("signedURL") or item.get("signedUrl")
                if url:
                    cache[item["path"]] = url
        except Exception:
            pass
    return {p: cache.get(p) for p in paths}


def delete_photo(photo_id: int, path: str):
    client().storage.from_(BUCKET).remove([path])
    client().table("photos").delete().eq("id", photo_id).execute()
    st.session_state.get("url_cache", {}).pop(path, None)


# ---------------------------------------------------------------------------
# 관심 제품
# ---------------------------------------------------------------------------
def load_wishlist() -> pd.DataFrame:
    res = client().table("wishlist").select("*").eq("user_id", uid()).order("created_at", desc=True).execute()
    return pd.DataFrame(res.data)


def add_wishlist(item: dict):
    item["user_id"] = uid()
    client().table("wishlist").upsert(item, on_conflict="user_id,link").execute()


def remove_wishlist(item_id: int):
    client().table("wishlist").delete().eq("id", item_id).execute()


# ---------------------------------------------------------------------------
# 전체 삭제 (개인정보 보호)
# ---------------------------------------------------------------------------
def delete_all_my_data():
    photos = load_photos()
    paths = photos["path"].tolist() if not photos.empty else []
    for i in range(0, len(paths), 100):
        client().storage.from_(BUCKET).remove(paths[i:i + 100])
    for t in ["photos", "records", "wishlist"]:
        client().table(t).delete().eq("user_id", uid()).execute()
    st.session_state.pop("url_cache", None)
