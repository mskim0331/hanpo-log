"""데모 계정용 가상 데이터 생성.

실제 날씨(Open-Meteo)를 바탕으로, 습도·일교차·스트레스가 높을수록 가려움이 심해지도록
가상의 90일 기록을 만든다. 사진은 실제 사진 대신 PIL로 직접 그린 일러스트를 사용한다.
"""
import io
import random
from datetime import date, timedelta

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFilter

import db
import weather

PRODUCTS = ["세라마이드 보습크림", "스테로이드 연고", "면장갑", "바셀린", "판테놀 크림", ""]
MEMOS = ["설거지 후 가려움 심함", "운동 후 땀이 많이 남", "잠을 설침", "연고 바르고 진정됨",
         "시험 기간이라 스트레스", "손 씻은 뒤 바로 보습함", "", "", ""]


def _synthetic_weather(start: date, days: int) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    dates = pd.date_range(start, periods=days)
    doy = dates.dayofyear.values
    temp = 13 - 12 * np.cos((doy - 15) / 365 * 2 * np.pi) + rng.normal(0, 2.5, days)
    hum = 60 + 12 * np.sin((doy - 120) / 365 * 2 * np.pi) + rng.normal(0, 10, days)
    rng_t = np.abs(rng.normal(9, 2.5, days))
    return pd.DataFrame({
        "date": dates, "temp_mean": temp.round(1), "temp_max": (temp + rng_t / 2).round(1),
        "temp_min": (temp - rng_t / 2).round(1), "humidity": np.clip(hum, 25, 98).round(1),
        "precipitation": np.where(rng.random(days) < 0.25, rng.gamma(2, 4, days), 0).round(1),
    })


def make_records(days: int = 90, region: str = "서울") -> pd.DataFrame:
    end = date.today()
    start = end - timedelta(days=days - 1)
    w = weather.get_weather(region, start, end)
    if len(w) < days * 0.8:
        w = _synthetic_weather(start, days)
    w = w.sort_values("date").reset_index(drop=True)
    rng = np.random.default_rng(42)
    n = len(w)
    stress = np.clip(np.round(rng.normal(3, 1, n)), 1, 5)
    sleep = np.clip(np.round(rng.normal(6.5, 1.0, n) * 2) / 2, 4, 9)
    flare = np.zeros(n)
    for c in rng.choice(np.arange(10, n - 5), size=3, replace=False):  # 악화 시기 3번
        flare[c:c + 6] += np.array([0.6, 1.2, 1.5, 1.1, 0.6, 0.3])[: len(flare[c:c + 6])]
    rngt = (w["temp_max"] - w["temp_min"]).values
    score = (2.3 + 0.035 * (w["humidity"].values - 60) + 0.09 * (rngt - 8)
             + 0.03 * (w["temp_mean"].values - 15) + 0.25 * (stress - 3)
             - 0.15 * (sleep - 6.5) + flare + rng.normal(0, 0.45, n))
    itch = np.clip(np.round(score), 1, 5).astype(int)
    df = pd.DataFrame({
        "record_date": w["date"].dt.date,
        "itch": itch,
        "bleeding": (itch >= 4) & (rng.random(n) < 0.5),
        "blisters": (itch >= 3) & (rng.random(n) < 0.7),
        "oozing": (itch >= 4) & (rng.random(n) < 0.3),
        "cracking": rng.random(n) < (itch / 8),
        "sleep_hours": sleep, "stress": stress.astype(int),
        "products": [random.Random(i).choice(PRODUCTS) for i in range(n)],
        "memo": [random.Random(i * 7).choice(MEMOS) for i in range(n)],
        "temp_mean": w["temp_mean"], "temp_max": w["temp_max"], "temp_min": w["temp_min"],
        "humidity": w["humidity"], "precipitation": w["precipitation"],
    })
    d = df["itch"].diff()
    df["change"] = np.sign(d).fillna(0).astype(int)
    for c in ["bleeding", "blisters", "oozing", "cracking"]:
        df[c] = df[c].astype(bool)
    return df


def draw_part(part: str, severity: int, seed: int) -> bytes:
    """손 또는 발 일러스트에 증상 정도만큼 물집·붉은 반점을 그린다."""
    rnd = random.Random(seed)
    W = H = 640
    bg = (236, 240, 245)
    skin = (241, 200, 170)
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    if part == "hand":
        d.rounded_rectangle([190, 300, 450, 560], radius=90, fill=skin)          # 손바닥
        for i, (x, top) in enumerate([(200, 120), (262, 80), (324, 90), (386, 140)]):
            d.rounded_rectangle([x, top, x + 54, 360], radius=27, fill=skin)      # 손가락
        d.rounded_rectangle([420, 300, 560, 360], radius=30, fill=skin)          # 엄지
        area = [(200, 110, 440, 540), (420, 300, 550, 355)]
    else:
        d.ellipse([220, 160, 420, 600], fill=skin)                               # 발바닥
        for i, (x, y, r) in enumerate([(228, 110, 34), (282, 96, 26), (326, 100, 23), (364, 112, 20), (396, 130, 17)]):
            d.ellipse([x, y, x + r * 2, y + r * 2], fill=skin)                    # 발가락
        area = [(235, 180, 405, 580)]
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    n_red = severity * 6
    n_blister = severity * 9
    for _ in range(n_red):
        x0, y0, x1, y1 = rnd.choice(area)
        x, y, r = rnd.randint(x0, x1), rnd.randint(y0, y1), rnd.randint(14, 34)
        ld.ellipse([x - r, y - r, x + r, y + r], fill=(220, 80, 80, 70 + severity * 12))
    for _ in range(n_blister):
        x0, y0, x1, y1 = rnd.choice(area)
        x, y, r = rnd.randint(x0, x1), rnd.randint(y0, y1), rnd.randint(3, 7)
        ld.ellipse([x - r, y - r, x + r, y + r], fill=(255, 245, 230, 230), outline=(200, 120, 110, 200))
    layer = layer.filter(ImageFilter.GaussianBlur(1.2))
    gray = img.convert("L")
    bg_l = gray.getpixel((0, 0))
    skin_mask = gray.point(lambda v: 0 if v == bg_l else 255)
    spots = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
    img = Image.composite(spots, img, skin_mask)
    d = ImageDraw.Draw(img)
    d.text((20, 20), "DEMO", fill=(150, 160, 175))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def seed_demo(progress=None, days: int = 90):
    """현재 로그인한 계정에 데모 데이터를 채운다."""
    df = make_records(days)
    db.upsert_records_bulk(df.to_dict("records"))
    photo_days = df.iloc[::3]
    total = len(photo_days) + len(df.iloc[::6])
    done = 0
    for _, row in photo_days.iterrows():
        db.upload_photo(row["record_date"], "hand",
                        draw_part("hand", int(row["itch"]), row["record_date"].toordinal()),
                        already_prepared=True)
        done += 1
        if progress:
            progress(done / total)
    for _, row in df.iloc[::6].iterrows():
        db.upload_photo(row["record_date"], "foot",
                        draw_part("foot", int(row["itch"]), row["record_date"].toordinal() + 99991),
                        already_prepared=True)
        done += 1
        if progress:
            progress(done / total)
    db.save_profile(nickname="데모 사용자", region="서울")
