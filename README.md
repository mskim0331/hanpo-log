# 🩹 한포로그 (HanpoLog)

한포진 환자가 손·발 사진과 증상을 매일 기록하고, 날씨와의 관계를 분석해 악화를 미리 대비하도록 돕는 Streamlit 웹앱입니다.

## 주요 기능
| 메뉴 | 기능 |
| --- | --- |
| 🔐 로그인 | 회원가입·로그인(Supabase Auth), 개인정보 동의, 데모 계정 체험 |
| 🏠 홈 | 앱 소개, 오늘 기록 여부, 연속 기록일, 최근 7일 추세, 악화 신호 알림 |
| 📸 오늘 기록 | 손·발 사진(카메라/업로드), 가려움 1~5, 피남·물집·진물·갈라짐, 수면·스트레스, 사용 제품, 메모. 그날 날씨 자동 저장. 지난 사진 일괄 가져오기(EXIF 날짜 인식) |
| 📈 경과 대시보드 | 증상 추이(7일 이동평균), 가려움 달력, 증상 빈도, 두 날짜 사진 비교, 사진 타임라인, CSV 다운로드 |
| 🌦️ 날씨와 내 증상 | 기온·습도·일교차와 가려움의 상관분석, 선형회귀 vs 랜덤포레스트 교차검증, 3일 악화 위험 예보 |
| 🧴 케어 | 식약처 의약품 정보 검색, 내가 쓴 제품별 평균 가려움, 관심 제품, 관련 뉴스 크롤링 + 워드클라우드 |
| 🏥 병원 찾기 | 악화 신호 안내, 건강보험심사평가원 피부과 목록과 지도 |
| ⚙️ 내 정보 | 닉네임·지역 변경, 내 데이터 전체 삭제 |

## 기술 구성
- 화면: Streamlit, plotly, pydeck
- 인증·DB·사진 저장: Supabase (Auth, Postgres, Storage, 행 수준 보안 RLS)
- 분석: pandas, scikit-learn
- 외부 데이터: Open-Meteo 날씨 API, 식약처 의약품개요정보(e약은요) API, 건강보험심사평가원 병원정보서비스 API, Google 뉴스 RSS 크롤링(BeautifulSoup)

## 파일 구조
```
app.py          화면과 메뉴 (각 페이지 함수)
db.py           Supabase 연결, 기록·사진·관심 제품 저장/조회
weather.py      Open-Meteo 날씨 조회
analysis.py     날씨 결합, 추세 판단, 머신러닝 예측
shopping.py     식약처 약 정보 API, 뉴스 크롤링, 워드클라우드 폰트
hospital.py     심평원 피부과 조회
demo_data.py    데모 계정용 가상 데이터·일러스트 생성
setup.sql       Supabase 테이블·보안 정책 생성 SQL
packages.txt    Streamlit Cloud 한글 폰트(fonts-nanum)
```

## 실행 방법
1. Supabase SQL Editor에서 `setup.sql` 실행
2. `secrets.toml.example`을 `.streamlit/secrets.toml`로 복사해 키 입력
3. `pip install -r requirements.txt`
4. `streamlit run app.py`

※ 의료 진단을 대신하지 않는 개인 기록용 서비스입니다.
