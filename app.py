"""한포로그(HanpoLog): 한포진 증상 기록 · 날씨 분석 · 케어 웹앱.

실행: streamlit run app.py
"""
import io
import re
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import pydeck as pdk
import streamlit as st
from PIL import Image
from plotly.subplots import make_subplots

import analysis
import db
import hospital
import shopping
import weather

st.set_page_config(page_title="한포로그 | 한포진 기록", page_icon=":material/healing:", layout="wide")

ITCH_LABEL = {1: "1 · 거의 없음", 2: "2 · 약간", 3: "3 · 보통", 4: "4 · 심함", 5: "5 · 매우 심함"}
CHANGE_LABEL = {-1: "좋아졌어요", 0: "비슷해요", 1: "심해졌어요"}
PART_LABEL = {"hand": "손", "foot": "발", "other": "기타"}
SYMPTOMS = {"bleeding": "피가 남", "blisters": "물집", "oozing": "진물", "cracking": "갈라짐"}
COMMON_PRODUCTS = ["보습크림", "세라마이드 크림", "바셀린", "스테로이드 연고", "항히스타민제(먹는 약)",
                   "면장갑", "판테놀 크림", "한방 연고", "냉찜질"]
ACCENT = "#E8735A"
MENU = ["홈", "오늘 기록", "경과 보기", "날씨와 증상", "케어", "병원 찾기", "내 정보"]
DISCLAIMER = "※ 한포로그는 개인 기록·참고용 서비스이며 의료 진단이나 치료를 대신하지 않습니다. 증상이 심하면 전문의와 상담하세요."

st.markdown("""
<style>
.block-container {padding-top: 2rem; max-width: 1200px;}
div[data-testid="stMetric"] {background: #F6F3F0; border-radius: 12px; padding: 12px 16px;}
.small-muted {color: #8a8a8a; font-size: 0.85rem;}
</style>
""", unsafe_allow_html=True)


# ===========================================================================
# 공통: 데이터 불러오기 (쓰기 후에만 다시 불러와 속도를 높인다)
# ===========================================================================
def mark_dirty():
    st.session_state.data_dirty = True


def get_data():
    if st.session_state.get("data_dirty", True) or "records" not in st.session_state:
        st.session_state.records = db.load_records()
        st.session_state.photos = db.load_photos()
        st.session_state.data_dirty = False
    return st.session_state.records, st.session_state.photos


def profile():
    if "profile" not in st.session_state:
        st.session_state.profile = db.get_profile()
    return st.session_state.profile


def is_demo() -> bool:
    try:
        return st.session_state.user["email"] == st.secrets["demo"]["email"]
    except Exception:
        return False


def go_to(page: str):
    st.session_state.menu = page


def streak(records: pd.DataFrame, photos: pd.DataFrame) -> int:
    days = set()
    if not records.empty:
        days |= set(records.dropna(subset=["itch"])["record_date"].dt.date)
    if not photos.empty:
        days |= set(photos["record_date"].dt.date)
    d = date.today() if date.today() in days else date.today() - timedelta(days=1)
    n = 0
    while d in days:
        n += 1
        d -= timedelta(days=1)
    return n


def photo_grid(rows: pd.DataFrame, cols: int = 4, caption_fn=None, delete=False):
    if rows.empty:
        return
    urls = db.signed_urls(rows["path"].tolist())
    grid = st.columns(cols)
    for i, (_, r) in enumerate(rows.iterrows()):
        with grid[i % cols]:
            url = urls.get(r["path"])
            if url:
                st.image(url, caption=caption_fn(r) if caption_fn else None)
            if delete and st.button("삭제", key=f"del_{r['id']}"):
                db.delete_photo(int(r["id"]), r["path"])
                mark_dirty()
                st.rerun()


# ===========================================================================
# 로그인 / 회원가입
# ===========================================================================
CONSENT_TEXT = """
**개인정보 수집·이용 안내**
- 수집 항목: 이메일, 닉네임, 지역, 손·발 사진, 증상 기록
- 이용 목적: 본인의 증상 기록 저장, 추세 분석, 날씨 연관 분석
- 보관: 회원 본인만 접근 가능한 데이터베이스(Supabase)에 저장되며, 사진은 비공개 저장소에 보관됩니다.
- '내 정보' 메뉴에서 언제든지 모든 데이터를 삭제할 수 있습니다.
- 데이터는 국내(서울) 리전 서버에 저장됩니다.
"""


def login_page():
    left, right = st.columns([1.1, 1], gap="large")
    with left:
        st.title("한포로그")
        st.markdown("##### 한포진 증상 기록과 분석")
        st.markdown("""
손·발 사진과 그날의 증상을 기록하고, 변화 추이와 날씨와의 관계를 확인하는 웹앱입니다.

- 사진과 증상 기록
- 기간별 추이와 사진 비교
- 날씨 기반 악화 위험 예측
- 의약품 정보와 지역 피부과 찾기
        """)
        st.caption(DISCLAIMER)
    with right:
        t_login, t_signup, t_demo = st.tabs(["로그인", "회원가입", "데모 체험"])
        with t_login:
            with st.form("login_form"):
                email = st.text_input("이메일")
                pw = st.text_input("비밀번호", type="password")
                if st.form_submit_button("로그인", type="primary", width="stretch"):
                    try:
                        db.sign_in(email, pw)
                        st.rerun()
                    except Exception as e:
                        st.error("로그인에 실패했어요. 이메일과 비밀번호를 확인하세요.")
        with t_signup:
            with st.form("signup_form"):
                email = st.text_input("이메일", key="su_email")
                pw = st.text_input("비밀번호 (6자 이상)", type="password", key="su_pw")
                nick = st.text_input("닉네임")
                region = st.selectbox("사는 지역 (날씨 분석·병원 찾기 기준)", list(weather.REGIONS))
                with st.expander("개인정보 수집·이용 안내 보기"):
                    st.markdown(CONSENT_TEXT)
                agree = st.checkbox("개인정보 수집·이용에 동의합니다 (필수)")
                if st.form_submit_button("가입하기", type="primary", width="stretch"):
                    if not agree:
                        st.warning("개인정보 수집·이용에 동의해야 가입할 수 있어요.")
                    elif len(pw) < 6 or "@" not in email:
                        st.warning("이메일 형식과 비밀번호 길이(6자 이상)를 확인하세요.")
                    else:
                        try:
                            ok = db.sign_up(email, pw, nick or email.split("@")[0], region)
                            if ok:
                                st.rerun()
                            else:
                                st.info("가입 확인 메일을 보냈어요. 메일의 링크를 누른 뒤 로그인하세요.")
                        except Exception as e:
                            msg = str(e)
                            if "already" in msg.lower():
                                st.error("이미 가입된 이메일이에요.")
                            else:
                                st.error(f"가입에 실패했어요: {msg}")
        with t_demo:
            st.markdown("가상의 90일치 기록이 들어 있는 **데모 계정**으로 모든 기능을 바로 둘러볼 수 있어요. "
                        "데모 사진은 실제 사진이 아닌 일러스트입니다.")
            if st.button("데모 계정으로 둘러보기", type="primary", width="stretch"):
                try:
                    db.sign_in(st.secrets["demo"]["email"], st.secrets["demo"]["password"])
                    st.rerun()
                except Exception:
                    st.error("데모 계정 설정을 확인할 수 없어요.")


def ensure_demo_seeded():
    if not is_demo():
        return
    records, _ = get_data()
    if len(records) >= 30:
        return
    st.info("데모 데이터를 준비하고 있어요. 처음 한 번만 30초 정도 걸려요.")
    bar = st.progress(0.0)
    import demo_data
    demo_data.seed_demo(progress=bar.progress)
    st.session_state.pop("profile", None)
    mark_dirty()
    st.rerun()


# ===========================================================================
# 홈
# ===========================================================================
def page_home():
    records, photos = get_data()
    p = profile()
    st.title(f"{p.get('nickname') or '사용자'}님의 한포로그")
    st.caption(f"오늘은 {date.today():%Y년 %m월 %d일}이에요. 기준 지역: {p.get('region', '서울')}")

    with st.expander("한포로그 소개와 사용법", expanded=records.empty):
        st.markdown("""
**한포로그**는 한포진(손·발바닥에 작은 물집과 심한 가려움이 반복되는 습진)을 겪는 사람을 위한 기록 앱입니다.
사진만으로는 알기 어려웠던 "나아지고 있는지", "무엇이 영향을 주는지"를 데이터로 보여줍니다.

| 메뉴 | 할 수 있는 일 |
| --- | --- |
| 오늘 기록 | 손·발 사진을 찍고 가려움(1~5), 피남·물집·진물·갈라짐, 수면·스트레스를 기록. 그날 날씨가 자동 저장 |
| 경과 대시보드 | 증상 추이, 달력, **두 날짜 사진 비교**, 기록 다운로드 |
| 날씨와 내 증상 | 기온·습도·일교차와 가려움의 관계 분석, **내 기록으로 학습한 모델의 악화 위험 예보** |
| 케어 | 식약처 약 정보 검색, 내가 쓴 제품별 증상 비교, 관심 제품, 관련 뉴스 키워드 |
| 병원 찾기 | 악화 신호 알림과 우리 지역 피부과 지도 |

**사용 순서:** 매일 '오늘 기록' → 1~2주 뒤 '경과 대시보드'와 '날씨와 내 증상'에서 패턴 확인
        """)

    today_done = (not records.empty) and (pd.Timestamp(date.today()) in set(records.dropna(subset=["itch"])["record_date"]))
    r = records.dropna(subset=["itch"])
    last7 = r[r["record_date"] > pd.Timestamp(date.today() - timedelta(days=7))]
    prev7 = r[(r["record_date"] <= pd.Timestamp(date.today() - timedelta(days=7))) &
              (r["record_date"] > pd.Timestamp(date.today() - timedelta(days=14)))]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("오늘 기록", "완료 " if today_done else "아직이에요")
    c2.metric("연속 기록", f"{streak(records, photos)}일")
    avg7 = last7["itch"].mean() if len(last7) else None
    delta = (avg7 - prev7["itch"].mean()) if (avg7 is not None and len(prev7)) else None
    c3.metric("최근 7일 평균 가려움", f"{avg7:.1f} / 5" if avg7 is not None else "-",
              f"{delta:+.1f}" if delta is not None else None, delta_color="inverse")
    c4.metric("전체 기록 / 사진", f"{len(r)}일 / {len(photos)}장")

    status = analysis.trend_status(records)
    if status["level"] == "worse":
        st.warning(f"**악화 신호가 보여요.** {status['msg']}. 증상이 계속되면 피부과 진료를 고려해 보세요.")
        st.button("근처 피부과 찾아보기", on_click=go_to, args=("병원 찾기",))
    elif status["level"] == "better":
        st.success(f"{status['msg']}. 지금 관리법을 이어가 보세요.")
    else:
        st.info(f"{status['msg']}")

    if not today_done:
        st.button("오늘 기록하러 가기", type="primary", on_click=go_to, args=("오늘 기록",))

    if len(r):
        st.subheader("최근 30일 가려움")
        recent = r[r["record_date"] > pd.Timestamp(date.today() - timedelta(days=30))]
        fig = px.area(recent, x="record_date", y="itch", markers=True,
                      labels={"record_date": "날짜", "itch": "가려움"})
        fig.update_traces(line_color=ACCENT, fillcolor="rgba(232,115,90,0.15)")
        fig.update_layout(height=260, margin=dict(l=10, r=10, t=10, b=10), yaxis=dict(range=[0.5, 5.5], dtick=1))
        st.plotly_chart(fig)

    fc = weather.get_forecast(p.get("region", "서울"), 1)
    if not fc.empty:
        t = fc.iloc[0]
        st.caption(f"오늘 {p.get('region')} 날씨: 평균 {t['temp_mean']}°C (최저 {t['temp_min']}° / 최고 {t['temp_max']}°), "
                   f"습도 {t['humidity']}%, 강수 {t['precipitation']}mm")
    st.caption(DISCLAIMER)


# ===========================================================================
# 오늘 기록
# ===========================================================================
def _exif_date(img: Image.Image):
    try:
        exif = img.getexif()
        raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)
        if raw:
            return datetime.strptime(str(raw)[:10], "%Y:%m:%d").date()
    except Exception:
        pass
    return None


def _name_date(name: str):
    m = re.search(r"(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})", name)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return None


def bulk_import():
    st.markdown("예전에 찍어 둔 사진을 여러 장 한 번에 올리면 **사진 촬영 날짜(EXIF)**나 **파일 이름의 날짜**를 읽어 자동으로 정리해요.")
    files = st.file_uploader("사진 선택 (여러 장 가능)", type=["jpg", "jpeg", "png", "heic"],
                             accept_multiple_files=True, key="bulk_files")
    default_part = st.radio("부위", ["자동 (파일명에 foot/발 있으면 발)", "모두 손", "모두 발"], horizontal=True)
    if not files:
        return
    rows = []
    for f in files:
        data = f.getvalue()
        try:
            img = Image.open(io.BytesIO(data))
            d = _exif_date(img) or _name_date(f.name)
        except Exception:
            d = _name_date(f.name)
        if default_part.startswith("모두 손"):
            part = "hand"
        elif default_part.startswith("모두 발"):
            part = "foot"
        else:
            part = "foot" if re.search(r"foot|발", f.name, re.I) else "hand"
        rows.append({"파일": f.name, "날짜": d, "부위": part})
    prev = pd.DataFrame(rows)
    edited = st.data_editor(
        prev, hide_index=True, key="bulk_editor",
        column_config={
            "파일": st.column_config.TextColumn(disabled=True),
            "날짜": st.column_config.DateColumn("날짜 (비어 있으면 직접 입력)", max_value=date.today()),
            "부위": st.column_config.SelectboxColumn(options=["hand", "foot", "other"]),
        },
    )
    missing = edited["날짜"].isna().sum()
    if missing:
        st.warning(f"날짜를 찾지 못한 사진이 {missing}장 있어요. 표에서 날짜를 입력하거나 그대로 두면 제외돼요.")
    if st.button(f"{len(edited) - missing}장 업로드", type="primary"):
        by_name = {f.name: f for f in files}
        bar = st.progress(0.0)
        ok = 0
        todo = edited.dropna(subset=["날짜"])
        for i, (_, r) in enumerate(todo.iterrows()):
            try:
                d = pd.Timestamp(r["날짜"]).date()
                db.upload_photo(d, r["부위"], by_name[r["파일"]].getvalue())
                ok += 1
            except Exception as e:
                st.error(f"{r['파일']} 업로드 실패: {e}")
            bar.progress((i + 1) / len(todo))
        if ok:
            db.ensure_record_dates([pd.Timestamp(x).date() for x in todo["날짜"]])
        mark_dirty()
        st.success(f"{ok}장을 저장했어요. '경과 대시보드'에서 확인하세요.")


def page_record():
    records, photos = get_data()
    p = profile()
    st.title("오늘 기록")
    t_today, t_import = st.tabs(["하루 기록", "지난 사진 한꺼번에 가져오기"])

    with t_import:
        if is_demo():
            st.info("데모 계정에서는 사진 일괄 업로드를 막아 두었어요.")
        else:
            bulk_import()

    with t_today:
        d = st.date_input("기록 날짜", value=date.today(), max_value=date.today())
        existing = records[records["record_date"] == pd.Timestamp(d)] if not records.empty else pd.DataFrame()
        ex = existing.iloc[0].to_dict() if len(existing) else {}
        if ex and pd.notna(ex.get("itch")):
            st.info("이 날짜에 이미 기록이 있어요. 수정해서 다시 저장할 수 있어요.")

        st.subheader("1. 사진")
        st.caption("밝은 곳에서 같은 각도로 찍으면 날짜별 비교가 쉬워요. 사진은 본인만 볼 수 있어요.")
        mode = st.radio("사진 입력 방식", ["파일 업로드", "카메라로 촬영"], horizontal=True, label_visibility="collapsed")
        ph_cols = st.columns(2)
        new_photos = {}
        for col, part in zip(ph_cols, ["hand", "foot"]):
            with col:
                st.markdown(f"**{PART_LABEL[part]}**")
                if mode == "카메라로 촬영":
                    f = st.camera_input(f"{PART_LABEL[part]} 촬영", key=f"cam_{part}_{d}", label_visibility="collapsed")
                else:
                    f = st.file_uploader(f"{PART_LABEL[part]} 사진", type=["jpg", "jpeg", "png"], key=f"up_{part}_{d}",
                                         label_visibility="collapsed")
                if f is not None:
                    new_photos[part] = f.getvalue()

        day_photos = photos[photos["record_date"] == pd.Timestamp(d)] if not photos.empty else pd.DataFrame()
        if len(day_photos):
            with st.expander(f"이 날짜에 저장된 사진 {len(day_photos)}장"):
                photo_grid(day_photos, cols=4, caption_fn=lambda r: PART_LABEL.get(r["part"], ""), delete=not is_demo())

        st.subheader("2. 증상")
        with st.form("record_form"):
            itch = st.select_slider("오늘 가려움 정도", options=[1, 2, 3, 4, 5],
                                    value=int(ex["itch"]) if pd.notna(ex.get("itch", np.nan)) else 3,
                                    format_func=lambda v: ITCH_LABEL[v])
            st.markdown("오늘 있었던 증상")
            sc = st.columns(4)
            flags = {}
            for c, (k, label) in zip(sc, SYMPTOMS.items()):
                flags[k] = c.checkbox(label, value=bool(ex.get(k)) if pd.notna(ex.get(k, np.nan)) else False)
            change = st.radio("어제와 비교하면?", [-1, 0, 1], format_func=lambda v: CHANGE_LABEL[v], horizontal=True,
                              index=[-1, 0, 1].index(int(ex["change"])) if pd.notna(ex.get("change", np.nan)) else 1)
            c1, c2 = st.columns(2)
            sleep = c1.number_input("어젯밤 수면 시간", 0.0, 14.0,
                                    float(ex["sleep_hours"]) if pd.notna(ex.get("sleep_hours", np.nan)) else 7.0, 0.5)
            stress = c2.select_slider("스트레스", options=[1, 2, 3, 4, 5],
                                      value=int(ex["stress"]) if pd.notna(ex.get("stress", np.nan)) else 3,
                                      format_func=lambda v: {1: "1 · 편안", 2: "2", 3: "3 · 보통", 4: "4", 5: "5 · 매우 높음"}[v])
            prev_products = [x.strip() for x in str(ex.get("products") or "").split(",") if x.strip()]
            options = list(dict.fromkeys(COMMON_PRODUCTS + prev_products))
            used = st.multiselect("오늘 사용한 제품·약", options, default=prev_products,
                                  accept_new_options=True)
            memo = st.text_area("메모", value=ex.get("memo") or "", placeholder="예: 설거지 후 가려움이 심했음")
            submitted = st.form_submit_button("저장하기", type="primary", width="stretch")

        if submitted:
            if is_demo() and d != date.today():
                st.warning("데모 계정은 오늘 날짜만 저장할 수 있어요.")
                return
            with st.spinner("날씨를 불러오고 저장하는 중..."):
                w = weather.get_day(p.get("region", "서울"), d)
                row = {"record_date": d, "itch": itch, **flags, "change": change, "sleep_hours": sleep,
                       "stress": stress, "products": ", ".join(used), "memo": memo, **w}
                try:
                    db.upsert_record(row)
                    for part, data in new_photos.items():
                        db.upload_photo(d, part, data)
                except Exception as e:
                    st.error(f"저장 중 문제가 생겼어요: {e}")
                    return
            mark_dirty()
            st.toast("저장했어요.", icon=":material/check_circle:")
            st.success(f"{d:%m월 %d일} 기록을 저장했어요." + (f" 사진 {len(new_photos)}장 포함." if new_photos else ""))
            if w:
                a, b, c = st.columns(3)
                a.metric("그날 평균 기온", f"{w['temp_mean']}°C")
                b.metric("평균 습도", f"{w['humidity']}%")
                c.metric("일교차", f"{w['temp_max'] - w['temp_min']:.1f}°C")
            else:
                st.caption("날씨 정보를 가져오지 못했어요. 분석 시 다시 시도해요.")


# ===========================================================================
# 경과 대시보드
# ===========================================================================
def calendar_heatmap(r: pd.DataFrame):
    if r.empty:
        return None
    full = pd.DataFrame({"record_date": pd.date_range(r["record_date"].min(), r["record_date"].max())})
    full = full.merge(r[["record_date", "itch"]], how="left")
    start = full["record_date"].min() - pd.Timedelta(days=full["record_date"].min().weekday())
    full["week"] = ((full["record_date"] - start).dt.days // 7)
    full["weekday"] = full["record_date"].dt.weekday
    z = full.pivot(index="weekday", columns="week", values="itch")
    text = full.pivot(index="weekday", columns="week", values="record_date").map(
        lambda x: x.strftime("%m/%d") if pd.notna(x) else "")
    week_labels = [(start + pd.Timedelta(weeks=int(w))).strftime("%m/%d") for w in z.columns]
    fig = go.Figure(go.Heatmap(
        z=z.values, x=week_labels, y=["월", "화", "수", "목", "금", "토", "일"][: len(z)],
        text=text.values, hovertemplate="%{text}<br>가려움 %{z}<extra></extra>",
        colorscale=[[0, "#FFF3E8"], [0.5, "#F4A582"], [1, "#B2182B"]], zmin=1, zmax=5,
        xgap=3, ygap=3, colorbar=dict(title="가려움", tickvals=[1, 2, 3, 4, 5]),
    ))
    fig.update_layout(height=260, margin=dict(l=10, r=10, t=10, b=10), yaxis=dict(autorange="reversed"))
    return fig


def page_dashboard():
    records, photos = get_data()
    st.title("경과 보기")
    r = records.dropna(subset=["itch"])
    if r.empty and photos.empty:
        st.info("아직 기록이 없어요. '오늘 기록'에서 첫 기록을 남겨 보세요.")
        return

    all_dates = pd.concat([r["record_date"], photos["record_date"]]) if len(photos) else r["record_date"]
    lo, hi = all_dates.min().date(), all_dates.max().date()
    default_lo = max(lo, hi - timedelta(days=59))
    sel = st.date_input("기간", value=(default_lo, hi), min_value=lo, max_value=hi)
    if not isinstance(sel, tuple) or len(sel) != 2:
        st.stop()
    a, b = pd.Timestamp(sel[0]), pd.Timestamp(sel[1])
    rf = r[(r["record_date"] >= a) & (r["record_date"] <= b)].copy()
    pf = photos[(photos["record_date"] >= a) & (photos["record_date"] <= b)] if len(photos) else photos

    if len(rf):
        rf["종합 점수"] = analysis.symptom_score(rf)
        half = len(rf) // 2
        first, second = rf.iloc[:half]["itch"].mean(), rf.iloc[half:]["itch"].mean()
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("기록한 날", f"{len(rf)}일")
        c2.metric("평균 가려움", f"{rf['itch'].mean():.2f}", f"{second - first:+.2f} (전반→후반)" if half else None,
                  delta_color="inverse")
        c3.metric("가장 심했던 날", f"{rf.loc[rf['itch'].idxmax(), 'record_date']:%m/%d} ({rf['itch'].max()}점)")
        c4.metric("피가 난 날", f"{int(rf['bleeding'].fillna(False).sum())}일")

        st.subheader("증상 추이")
        rf["7일 이동평균"] = rf.set_index("record_date")["itch"].rolling("7D").mean().values
        fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.65, 0.35], vertical_spacing=0.06)
        fig.add_trace(go.Scatter(x=rf["record_date"], y=rf["itch"], mode="markers", name="가려움",
                                 marker=dict(color=ACCENT, size=7, opacity=0.6)), row=1, col=1)
        fig.add_trace(go.Scatter(x=rf["record_date"], y=rf["7일 이동평균"], mode="lines", name="7일 이동평균",
                                 line=dict(color="#B2182B", width=3)), row=1, col=1)
        colors = {"bleeding": "#B2182B", "blisters": "#F4A582", "oozing": "#92C5DE", "cracking": "#8073AC"}
        for k, label in SYMPTOMS.items():
            fig.add_trace(go.Bar(x=rf["record_date"], y=rf[k].fillna(False).astype(int), name=label,
                                 marker_color=colors[k]), row=2, col=1)
        fig.update_layout(barmode="stack", height=480, margin=dict(l=10, r=10, t=10, b=10),
                          legend=dict(orientation="h", y=1.08))
        fig.update_yaxes(title_text="가려움(1~5)", range=[0.5, 5.5], dtick=1, row=1, col=1)
        fig.update_yaxes(title_text="증상 개수", row=2, col=1)
        st.plotly_chart(fig)

        left, right = st.columns([1.4, 1])
        with left:
            st.subheader("가려움 달력")
            st.plotly_chart(calendar_heatmap(rf))
        with right:
            st.subheader("증상 빈도")
            freq = pd.DataFrame({"증상": list(SYMPTOMS.values()),
                                 "일수": [int(rf[k].fillna(False).sum()) for k in SYMPTOMS]})
            fig = px.bar(freq, x="일수", y="증상", orientation="h", color_discrete_sequence=[ACCENT])
            fig.update_layout(height=260, margin=dict(l=10, r=10, t=10, b=10))
            st.plotly_chart(fig)

        with st.expander("수면·스트레스와 가려움"):
            c1, c2 = st.columns(2)
            for c, col, label in [(c1, "sleep_hours", "수면 시간"), (c2, "stress", "스트레스")]:
                g = rf.dropna(subset=[col]).groupby(col)["itch"].agg(["mean", "count"]).reset_index()
                fig = px.bar(g, x=col, y="mean", text="count", labels={col: label, "mean": "평균 가려움", "count": "일수"},
                             color_discrete_sequence=[ACCENT])
                fig.update_traces(texttemplate="%{text}일", textposition="outside")
                fig.update_layout(height=280, margin=dict(l=10, r=10, t=30, b=10), yaxis=dict(range=[0, 5.5]))
                c.plotly_chart(fig)

    if len(pf):
        st.subheader("사진 비교")
        part = st.radio("부위", [p for p in ["hand", "foot", "other"] if p in set(pf["part"])],
                        format_func=lambda v: PART_LABEL[v], horizontal=True)
        pp = pf[pf["part"] == part].sort_values("record_date")
        dates = sorted(pp["record_date"].dt.date.unique())
        if len(dates) >= 2:
            d1, d2 = st.select_slider("비교할 두 날짜", options=dates, value=(dates[0], dates[-1]),
                                      format_func=lambda x: x.strftime("%Y-%m-%d"))
        else:
            d1 = d2 = dates[0]
        itch_by_date = dict(zip(r["record_date"].dt.date, r["itch"]))
        c1, c2 = st.columns(2)
        for c, dd in [(c1, d1), (c2, d2)]:
            row = pp[pp["record_date"].dt.date == dd].iloc[-1]
            url = db.signed_urls([row["path"]]).get(row["path"])
            it = itch_by_date.get(dd)
            with c:
                st.markdown(f"**{dd:%Y-%m-%d}** · 가려움 {int(it) if pd.notna(it) else '기록 없음'}")
                if url:
                    st.image(url)

        with st.expander(f"사진 타임라인 ({len(pp)}장)"):
            show = pp.sort_values("record_date", ascending=False).head(24)
            photo_grid(show, cols=6, caption_fn=lambda x: f"{x['record_date']:%m/%d}")
            if len(pp) > 24:
                st.caption("최근 24장만 표시해요. 기간을 바꾸면 다른 사진을 볼 수 있어요.")

    if len(rf):
        with st.expander("기록 표 보기 / 내려받기"):
            table = rf[["record_date", "itch", "bleeding", "blisters", "oozing", "cracking", "change",
                        "sleep_hours", "stress", "products", "memo", "temp_mean", "humidity"]].rename(columns={
                "record_date": "날짜", "itch": "가려움", "bleeding": "피남", "blisters": "물집", "oozing": "진물",
                "cracking": "갈라짐", "change": "어제 대비", "sleep_hours": "수면", "stress": "스트레스",
                "products": "사용 제품", "memo": "메모", "temp_mean": "평균기온", "humidity": "습도"})
            table["날짜"] = table["날짜"].dt.date
            st.dataframe(table, hide_index=True)
            st.download_button("CSV로 내려받기", table.to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"hanpolog_{sel[0]}_{sel[1]}.csv", mime="text/csv")


# ===========================================================================
# 날씨와 내 증상
# ===========================================================================
def page_weather():
    records, _ = get_data()
    p = profile()
    region = p.get("region", "서울")
    st.title("날씨와 증상")
    st.caption(f"한포진은 땀, 더위·습도, 계절 변화의 영향을 받는다고 알려져 있어요. 내 기록에서도 그런지 확인해 봅니다. "
               f"(날씨 기준: {region} · 출처: Open-Meteo)")
    r = records.dropna(subset=["itch"])
    if len(r) < 5:
        st.info("기록이 5일 이상 쌓이면 분석을 시작할 수 있어요.")
        return
    with st.spinner("기록 기간의 날씨를 불러오는 중..."):
        df = analysis.with_weather(r, region)
    if df["humidity"].isna().all():
        st.error("날씨 데이터를 불러오지 못했어요. 잠시 후 다시 시도하세요.")
        return

    st.subheader("가려움과 날씨 함께 보기")
    var = st.radio("비교할 날씨", list(analysis.FEATURES), format_func=lambda v: analysis.FEATURES[v], horizontal=True)
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Bar(x=df["record_date"], y=df["itch"], name="가려움", marker_color="rgba(232,115,90,0.55)"),
                  secondary_y=False)
    fig.add_trace(go.Scatter(x=df["record_date"], y=df[var], name=analysis.FEATURES[var], mode="lines",
                             line=dict(color="#2166AC", width=2)), secondary_y=True)
    fig.update_yaxes(title_text="가려움", range=[0, 5.5], secondary_y=False)
    fig.update_yaxes(title_text=analysis.FEATURES[var], secondary_y=True)
    fig.update_layout(height=340, margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h", y=1.1))
    st.plotly_chart(fig)

    left, right = st.columns(2)
    with left:
        st.subheader("어떤 날씨와 관련이 클까?")
        corr = analysis.correlations(df)
        if len(corr):
            corr = corr.sort_values("상관계수")
            fig = px.bar(corr, x="상관계수", y="변수", orientation="h", text="상관계수",
                         color="상관계수", color_continuous_scale="RdBu_r", range_color=[-1, 1])
            fig.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), coloraxis_showscale=False,
                              xaxis=dict(range=[-1, 1]))
            st.plotly_chart(fig)
            top = corr.iloc[corr["상관계수"].abs().argmax()]
            direction = "높을수록 가려움도 커지는" if top["상관계수"] > 0 else "높을수록 가려움이 줄어드는"
            st.caption(f"상관계수는 -1~1 사이 값이에요. 내 기록에서는 **{top['변수']}**가 {direction} 경향이 가장 뚜렷해요 "
                       f"(r = {top['상관계수']}). 상관관계가 곧 원인을 뜻하지는 않아요.")
    with right:
        st.subheader("산점도")
        x = df[[var, "itch"]].dropna()
        fig = px.scatter(x, x=var, y="itch", opacity=0.6, labels={var: analysis.FEATURES[var], "itch": "가려움"},
                         color_discrete_sequence=[ACCENT])
        if len(x) >= 3 and x[var].std() > 0:
            k, c0 = np.polyfit(x[var], x["itch"], 1)
            xs = np.linspace(x[var].min(), x[var].max(), 20)
            fig.add_trace(go.Scatter(x=xs, y=k * xs + c0, mode="lines", name="추세선", line=dict(color="#2166AC")))
        fig.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), showlegend=False)
        st.plotly_chart(fig)

    st.divider()
    st.subheader("앞으로 3일 악화 위험 예보")
    result = analysis.train_models(df)
    if result is None:
        n = len(df.dropna(subset=["itch"] + list(analysis.FEATURES)))
        st.info(f"예측 모델은 날씨 정보가 있는 기록이 {analysis.MIN_RECORDS}일 이상 필요해요. (현재 {n}일)")
        st.progress(min(n / analysis.MIN_RECORDS, 1.0))
        return
    fc = weather.get_forecast(region, 4)
    if fc.empty:
        st.warning("날씨 예보를 불러오지 못했어요.")
        return
    last_temp = df.sort_values("record_date")["temp_mean"].dropna()
    pred = analysis.predict_forecast(result, fc, float(last_temp.iloc[-1]) if len(last_temp) else None)
    cols = st.columns(len(pred))
    weekday = "월화수목금토일"
    for c, (_, row) in zip(cols, pred.iterrows()):
        dd = row["date"]
        label = "오늘" if dd.date() == date.today() else f"{dd:%m/%d}({weekday[dd.weekday()]})"
        with c:
            st.metric(label, row["위험도"], f"예상 가려움 {row['예측 가려움']}", delta_color="off")
            st.caption(f"{row['temp_min']}~{row['temp_max']}°C · 습도 {row['humidity']:.0f}%")
    if (pred["위험도"] == "높음").any():
        st.warning("위험도가 높은 날에는 손을 자주 보습하고, 땀이 차지 않게 장갑·양말을 갈아 주는 등 미리 관리해 보세요.")

    with st.expander("모델은 어떻게 만들었나요?"):
        st.markdown(f"""
- 내 기록 **{result['n']}일**의 날씨(평균 기온, 습도, 일교차, 전날 대비 기온 변화, 강수량)로 그날의 가려움을 예측하도록 학습했어요.
- **선형회귀**와 **랜덤포레스트**를 5겹 교차검증으로 비교해 더 나은 모델을 골랐어요.
- 위험도는 내 평균 가려움({result['mean']:.1f}) ± 표준편차의 절반을 기준으로 나눴어요.
        """)
        s = pd.DataFrame({"모델": list(result["scores"]), "교차검증 R²": [round(v, 3) for v in result["scores"].values()]})
        c1, c2 = st.columns(2)
        c1.dataframe(s, hide_index=True)
        c1.caption(f"선택된 모델: **{result['best']}**. R²가 1에 가까울수록 잘 맞고, 0 근처면 날씨만으로는 설명이 어렵다는 뜻이에요.")
        imp = result["importance"].sort_values("영향")
        title = "회귀 계수 (1단위 변화 시 가려움 변화)" if result["best"] == "선형회귀" else "변수 중요도"
        fig = px.bar(imp, x="영향", y="변수", orientation="h", title=title, color_discrete_sequence=["#2166AC"])
        fig.update_layout(height=280, margin=dict(l=10, r=10, t=40, b=10))
        c2.plotly_chart(fig)
    st.caption(DISCLAIMER)


# ===========================================================================
# 케어 제품
# ===========================================================================
def page_care():
    records, _ = get_data()
    st.title("케어")
    t_drug, t_mine, t_wish, t_news = st.tabs(["약 정보 검색", "내가 쓴 제품 효과", "관심 제품", "관련 뉴스"])

    with t_drug:
        st.markdown("처방받았거나 약국에서 산 **연고·먹는 약 이름**을 검색하면 식약처가 제공하는 효능, 사용법, 주의사항을 보여줘요.")
        if not shopping.service_key():
            st.info("공공데이터포털 인증키가 설정되면 약 정보를 검색할 수 있어요.")
        else:
            c1, c2 = st.columns([1, 2])
            preset = c1.selectbox("자주 찾는 약", ["직접 입력", "베타메타손", "더마톱", "리도멕스", "세티리진", "로라타딘",
                                              "페니라민", "비판텐", "에스로반"])
            q = c2.text_input("약 이름", value="" if preset == "직접 입력" else preset, placeholder="예: 더마톱")
            if q.strip():
                try:
                    with st.spinner("식약처 데이터를 검색하는 중..."):
                        drugs = shopping.search_drugs(q.strip())
                except Exception as e:
                    st.error(f"검색에 실패했어요. 인증키 승인 상태를 확인하세요. ({str(e)[:120]})")
                    drugs = pd.DataFrame()
                if drugs.empty:
                    st.info("검색 결과가 없어요. 제품명 일부만 입력해 보세요. (일반의약품 위주로 제공돼요)")
                else:
                    st.caption(f"{len(drugs)}개 제품을 찾았어요.")
                    drugs = drugs.where(pd.notna(drugs), None)
                    for i, (_, d) in enumerate(drugs.iterrows()):
                        with st.expander(f"{d.get('itemName', '')} · {d.get('entpName', '')}", expanded=(i == 0)):
                            left, right = st.columns([1, 3])
                            img = d.get("itemImage")
                            if isinstance(img, str) and img.startswith("http"):
                                left.image(img)
                            else:
                                left.caption("제품 이미지 없음")
                            with right:
                                for k, label in shopping.DRUG_FIELDS.items():
                                    v = d.get(k)
                                    if isinstance(v, str) and v.strip():
                                        st.markdown(f"**{label}**  \n{v}")
                            if st.button("오늘 기록의 '사용 제품'에 추가할 이름 복사", key=f"drug_{i}"):
                                st.code(d.get("itemName", ""), language=None)
                    st.caption("출처: 식품의약품안전처 의약품개요정보(e약은요), 공공데이터포털. 복용·사용은 의사·약사와 상담하세요.")

    with t_mine:
        r = records.dropna(subset=["itch"])
        rows = []
        for _, x in r.iterrows():
            for prod in [s.strip() for s in str(x.get("products") or "").split(",") if s.strip()]:
                rows.append({"제품": prod, "가려움": x["itch"], "record_date": x["record_date"]})
        if not rows:
            st.info("'오늘 기록'에서 사용한 제품을 입력하면, 제품을 쓴 날의 증상을 비교해 드려요.")
        else:
            u = pd.DataFrame(rows)
            base = r["itch"].mean()
            g = u.groupby("제품")["가려움"].agg(["mean", "count"]).reset_index()
            g = g[g["count"] >= 2].sort_values("mean")
            st.markdown(f"제품을 사용한 날의 **평균 가려움**이에요. 점선은 전체 평균({base:.2f})이에요. (2일 이상 쓴 제품만)")
            fig = px.bar(g, x="mean", y="제품", orientation="h", text="count",
                         labels={"mean": "평균 가려움", "count": "사용 일수"}, color_discrete_sequence=[ACCENT])
            fig.update_traces(texttemplate="%{text}일", textposition="outside")
            fig.add_vline(x=base, line_dash="dash", line_color="#555")
            fig.update_layout(height=max(240, 45 * len(g)), margin=dict(l=10, r=10, t=10, b=10), xaxis=dict(range=[0, 5.5]))
            st.plotly_chart(fig)
            st.caption("증상이 심한 날 연고를 더 쓰는 것처럼, 제품이 증상의 원인이 아니라 결과일 수도 있어요.")

    with t_wish:
        st.markdown("써 보고 싶은 보습제·장갑 등을 링크와 함께 저장해 두세요.")
        with st.form("wish_form", clear_on_submit=True):
            c1, c2, c3 = st.columns([2, 1, 2])
            title = c1.text_input("제품명")
            price = c2.number_input("가격(원)", 0, 10_000_000, 0, 1000)
            link = c3.text_input("구매 링크", placeholder="https://")
            mall = st.text_input("판매처 / 메모", placeholder="예: 올리브영, 피부과 추천")
            if st.form_submit_button("저장", type="primary"):
                if not title.strip():
                    st.warning("제품명을 입력하세요.")
                else:
                    db.add_wishlist({"title": title.strip(), "price": int(price), "mall": mall.strip(),
                                     "link": link.strip() or f"memo:{title.strip()}", "image": ""})
                    st.toast("관심 제품에 담았어요.", icon=":material/check_circle:")
        wl = db.load_wishlist()
        if not wl.empty:
            st.metric("관심 제품 합계", f"{int(wl['price'].fillna(0).sum()):,}원", f"{len(wl)}개", delta_color="off")
            for _, it in wl.iterrows():
                c1, c2, c3, c4 = st.columns([4, 1.2, 1.2, 1])
                c1.markdown(f"**{it['title']}**  \n<span class='small-muted'>{it.get('mall') or ''}</span>", unsafe_allow_html=True)
                c2.markdown(f"**{int(it['price'] or 0):,}원**")
                if str(it.get("link", "")).startswith("http"):
                    c3.link_button("보러 가기", it["link"])
                if c4.button("삭제", key=f"wl_del_{it['id']}"):
                    db.remove_wishlist(int(it["id"]))
                    st.rerun()

    with t_news:
        kw = st.text_input("뉴스 키워드", "한포진")
        with st.spinner("뉴스를 수집하는 중..."):
            try:
                news = shopping.crawl_news(kw)
            except Exception:
                news = pd.DataFrame()
        if news.empty:
            st.info("뉴스를 가져오지 못했어요.")
        else:
            counter = shopping.word_counts(news["제목"].tolist(), kw)
            c1, c2 = st.columns([1.2, 1])
            with c1:
                st.subheader(f"'{kw}' 뉴스 키워드")
                font = shopping.korean_font()
                if font and counter:
                    from wordcloud import WordCloud
                    import matplotlib.pyplot as plt
                    wc = WordCloud(width=800, height=420, font_path=font, background_color="white",
                                   colormap="OrRd").generate_from_frequencies(dict(counter.most_common(60)))
                    fig, ax = plt.subplots(figsize=(8, 4.2))
                    ax.imshow(wc, interpolation="bilinear")
                    ax.axis("off")
                    st.pyplot(fig)
                top = pd.DataFrame(counter.most_common(10), columns=["단어", "빈도"])
                fig = px.bar(top.sort_values("빈도"), x="빈도", y="단어", orientation="h",
                             color_discrete_sequence=[ACCENT])
                fig.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10))
                st.plotly_chart(fig)
            with c2:
                st.subheader(f"최근 기사 {min(15, len(news))}건")
                for _, n in news.head(15).iterrows():
                    st.markdown(f"- [{n['제목']}]({n['링크']})  \n  <span class='small-muted'>{n['언론사']} · {n['날짜']}</span>",
                                unsafe_allow_html=True)
            st.caption(f"수집한 기사 {len(news)}건의 제목을 단어 단위로 나눠 빈도를 셌어요. (출처: Google 뉴스 RSS)")


# ===========================================================================
# 병원 찾기
# ===========================================================================
def page_hospital():
    records, _ = get_data()
    p = profile()
    st.title("병원 찾기")
    status = analysis.trend_status(records)
    if status["level"] == "worse":
        st.warning(f"최근 기록에서 악화 신호가 보여요: {status['msg']}. 피부과 진료를 받아 보는 것을 권해요.")
    else:
        st.info("증상이 2주 이상 계속되거나 진물·피가 반복되면 피부과 진료를 받아 보세요.")

    regions = list(hospital.SIDO_CODES)
    region = st.selectbox("지역", regions, index=regions.index(p.get("region", "서울")) if p.get("region") in regions else 0)
    st.link_button(f"네이버 지도에서 '{region} 피부과' 검색", f"https://map.naver.com/p/search/{region}%20피부과")

    dong = st.text_input("동 이름으로 좁히기 (선택)", placeholder="예: 신림동, 역삼동 — 비워 두면 지역 전체")
    if not hospital.configured():
        st.caption("공공데이터(건강보험심사평가원) API 키가 설정되면 이 화면에 피부과 지도가 표시돼요.")
        return
    try:
        with st.spinner("건강보험심사평가원 병원정보를 불러오는 중..."):
            df = hospital.dermatology_clinics(region, dong.strip())
    except Exception as e:
        st.error(f"병원 정보를 불러오지 못했어요. 위의 네이버 지도 버튼을 이용하세요. ({str(e)[:120]})")
        return
    if df.empty:
        st.info("검색된 의료기관이 없어요.")
        return
    c1, c2 = st.columns([1, 1])
    gu_options = sorted(df["시군구"].dropna().unique()) if "시군구" in df else []
    gu = c1.multiselect("시·군·구", gu_options, placeholder="전체")
    name = c2.text_input("기관명 검색", placeholder="예: 연세, 365")
    f = df.copy()
    if gu:
        f = f[f["시군구"].isin(gu)]
    if name:
        f = f[f["기관명"].str.contains(name, na=False)]
    st.metric("피부과 진료 의료기관", f"{len(f)}곳")
    if f.empty:
        return
    view = pdk.ViewState(latitude=f["lat"].mean(), longitude=f["lon"].mean(), zoom=11 if gu else 9.5, pitch=0)
    layer = pdk.Layer("ScatterplotLayer", data=f, get_position="[lon, lat]", get_radius=120,
                      get_fill_color=[232, 115, 90, 200], pickable=True, radius_min_pixels=4)
    st.pydeck_chart(pdk.Deck(layers=[layer], initial_view_state=view, map_style=None,
                             tooltip={"text": "{기관명}\n{주소}\n{전화번호}"}))
    show = f.drop(columns=["lat", "lon"])
    st.dataframe(show, hide_index=True, column_config={"홈페이지": st.column_config.LinkColumn()})
    st.caption("출처: 건강보험심사평가원 병원정보서비스 (공공데이터포털), 진료과목 '피부과' 기준")


# ===========================================================================
# 내 정보
# ===========================================================================
def page_settings():
    p = profile()
    st.title("내 정보")
    st.write(f"로그인 계정: **{st.session_state.user['email']}**")
    with st.form("profile_form"):
        nick = st.text_input("닉네임", p.get("nickname") or "")
        regions = list(weather.REGIONS)
        region = st.selectbox("지역", regions, index=regions.index(p.get("region", "서울")) if p.get("region") in regions else 0)
        if st.form_submit_button("저장", type="primary"):
            db.save_profile(nickname=nick, region=region)
            st.session_state.pop("profile", None)
            st.success("저장했어요.")
            st.rerun()
    st.divider()
    st.subheader("개인정보")
    st.markdown(CONSENT_TEXT)
    if is_demo():
        if st.button("데모 데이터 초기화"):
            db.delete_all_my_data()
            mark_dirty()
            st.rerun()
        return
    with st.expander("내 데이터 전체 삭제"):
        st.warning("모든 기록, 사진, 관심 제품이 영구 삭제되며 되돌릴 수 없어요.")
        confirm = st.text_input("삭제하려면 '삭제합니다'를 입력하세요")
        if st.button("전체 삭제", type="primary", disabled=confirm != "삭제합니다"):
            db.delete_all_my_data()
            mark_dirty()
            st.success("모든 데이터를 삭제했어요.")


# ===========================================================================
# main
# ===========================================================================
PAGES = {
    "홈": page_home, "오늘 기록": page_record, "경과 보기": page_dashboard,
    "날씨와 증상": page_weather, "케어": page_care, "병원 찾기": page_hospital,
    "내 정보": page_settings,
}


def main():
    if not db.is_configured():
        st.error("Supabase 설정(st.secrets)이 없어요. README의 설정 방법을 확인하세요.")
        st.stop()
    db.refresh_session()
    if "user" not in st.session_state:
        login_page()
        st.stop()
    ensure_demo_seeded()

    p = profile()
    records, _ = get_data()
    with st.sidebar:
        st.markdown(f"### 한포로그\n{p.get('nickname') or ''}님 환영해요")
        if is_demo():
            st.caption("데모 계정으로 둘러보는 중")
        status = analysis.trend_status(records)
        if status["level"] == "worse":
            st.error("최근 악화 신호가 있어요", icon=":material/warning:")
        st.radio("메뉴", MENU, key="menu", label_visibility="collapsed")
        st.divider()
        st.caption(f"{p.get('region', '서울')} 기준")
        if st.button("로그아웃"):
            db.sign_out()
            st.rerun()
    PAGES[st.session_state.get("menu", "홈")]()


if __name__ == "__main__":
    main()
