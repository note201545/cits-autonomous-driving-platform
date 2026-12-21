# 크라우드 소싱 기반 자율주행 커스터마이징 플랫폼

> 도로 제보를 LLM으로 주행 지침으로 바꿔, **재학습 없이** 자율주행 에이전트에 주입하는 C-ITS 플랫폼
> 1인 개발 · 2026 · 🏆 캡스톤디자인 경진대회 포스터 발표 부문 **장려상**

<p align="center">
  <img src="docs/images/demo_dashboard_carla.gif" width="820" alt="웹 관제 대시보드와 CARLA 차량이 실시간으로 연동되는 시연">
  <br><sub>웹 관제 대시보드 ↔ CARLA 차량 실시간 연동 · <a href="docs/videos/cits_web_merged.mp4">전체 영상</a></sub>
</p>

## 시연 영상

| 영상 | 내용 |
|---|---|
| [cits_final_1.mp4](docs/videos/cits_final_1.mp4) | 전체 시연 — CARLA Town06 실행, 차량 주행, 웹 관제소에서 차선 통제 |
| [cits_final_2.mp4](docs/videos/cits_final_2.mp4) | 모바일 제보 → Segment 통계 → AI 지침 생성 → 승인·거절 |
| [cits_web_merged.mp4](docs/videos/cits_web_merged.mp4) | 웹 대시보드와 CARLA 차량 실시간 연동, 원격 긴급 정지 |
| [cits_accident_report.mp4](docs/videos/cits_accident_report.mp4) | 사고 생성과 차선 상태 표시 |
| [cits_improved_model.mp4](docs/videos/cits_improved_model.mp4) | CARLA Town06 유턴 구간 TransFuser++ 주행 평가 |

> 링크를 누르면 파일 페이지가 열립니다. 재생이 안 되면 **View raw** 또는 다운로드로 보세요.

## 왜 만들었나

End-to-End 자율주행 에이전트 **TransFuser++** 는 같은 구간에서 같은 방식으로 반복 실패했습니다. 기준 평가 56회 중 완주는 2회뿐이었습니다.
차량 한 대의 센서와 판단만으로는 사각지대나 현장 상황(사고, 통제)에 대응하기 어렵고, 모델을 다시 학습하려면 비용과 시간이 큽니다.
그래서 **사람의 도로 제보를 모아 구간별 주행 지침으로 바꾸고, 검증을 거쳐 주행 루프에 주입**하는 방식으로 보완했습니다.

## 결과

CARLA Leaderboard 2.0 시나리오 30에서 지침 **1건**만 적용한 결과입니다.

| 지표 | 적용 전 | 적용 후 |
|---|:---:|:---:|
| 문제 구간(52.8% 지점) 통과 | 0/10 | **26/26** |
| 목적지 완주 | 0/10 | **22/26** |
| 평균 진행도 | 52.80% | **95.92%** (+43.12%p) |

<p align="center">
  <img src="docs/images/scenario30-route.jpg" width="820" alt="시나리오 30의 문제 구간: 기대 경로(파랑)와 실제 이탈 주행(빨강)">
  <br><sub>지침 적용 전: 기대 경로(파랑) 대신 작은 틈으로 유턴하듯 빠져나가(빨강) 경로 이탈 → 차로 유지·조향 제한 지침으로 해결</sub>
</p>

<p align="center">
  <img src="docs/images/demo_tfpp_uturn.gif" width="420" alt="CARLA Town06 유턴 구간에서 TransFuser++ 주행 평가">
  <br><sub>CARLA Town06 유턴 구간 주행 평가 · <a href="docs/videos/cits_improved_model.mp4">전체 영상</a></sub>
</p>

남은 과제: 문제 구간 이후 고난도 구간(연속 차선 변경)에서의 충돌

## 시스템 구성

```mermaid
flowchart LR
    A[모바일 V2X 앱<br/>사고·장애물·통제 제보] -->|도로 제보| B[관제 서버<br/>FastAPI · Redis · WebSocket]
    B -->|관리자 명령| C[CARLA 자율주행 에이전트<br/>TransFuser++ · Town06]
    C -->|위치·속도·경로 0.1초 주기| B
    B -->|실시간 중계| D[웹 관제 대시보드<br/>React · Deck.gl]
    B -->|Segment 통계| E[LLM 지침 생성<br/>Gemini → JSON]
    E -->|검증 대상 후보| F[Validator · 관리자 승인]
    D -->|승인 / 거절| F
    F -->|승인된 지침| G[지침 미세 조정 · 적용]
    G -->|주행 루프에 주입| C
```

| 구성 요소 | 역할 | 기술 |
|---|---|---|
| 모바일 V2X 앱 | 도로 Segment 선택, 사고·장애물·통제 제보 | Expo (React Native) |
| 관제 서버 | 제보 저장, 차량·대시보드 간 실시간 중계 | FastAPI, Redis, WebSocket |
| 웹 관제 대시보드 | 도로망·차선·지침·차량 경로 통합 관제, 지침 승인 | React, Deck.gl |
| LLM 지침 생성 | 구간별 제보 통계 → JSON 지침 후보 | Gemini API |
| Validator | 형식과 허용 행동 검증 후 사람이 최종 결정 | Python |
| 데이터 저장 | 제보 기록, 지침 후보·승인 이력 | JSONL · JSON, Docker (Redis · PostGIS) |
| CARLA 에이전트 | End-to-End 주행, 차선 단위 노드 맵, 지침 주입 | CARLA 0.9.15, TransFuser++ |

## 주요 기능

### ① 웹 통합 관제
Segment·차선·지침·차량 경로와 차량 상태를 한 화면에서 관제하고, CARLA 차량과 실시간으로 연동합니다.

<p align="center"><img src="docs/images/dashboard.jpg" width="820" alt="웹 관제 화면: Town06 도로망과 차선, Segment 정보"></p>

### ② 모바일 제보
도로(Segment)를 고른 뒤 사고·장애물·통제를 제보합니다.

<p align="center"><img src="docs/images/mobile-v2x-app.jpg" width="300" alt="모바일 V2X 클라이언트 화면"></p>

### ③ LLM 지침 생성 · 검증 (Human-in-the-loop)
1. Segment별 제보 통계를 만든다
2. Gemini가 JSON 지침 후보를 생성한다
3. Validator가 형식과 허용 행동을 검증한다
4. 관리자가 승인 또는 거절한다

<p align="center"><img src="docs/images/demo_llm_guideline.gif" width="720" alt="대시보드에서 AI 지침 후보를 생성하고 승인·거절하는 시연"></p>

AI는 지침 **후보만** 제시하고, 확정은 사람이 합니다. 허용 행동은 아래로 제한했습니다.

`TARGET_SPEED` `KEEP_LANE` `CHANGE_LANE_L/R` `AVOID_SEGMENT` `LIMIT_STEERING` `STOP` `RESUME_NORMAL`

### ④ 지침 미세 조정 후 적용
제보로 만든 지침을 그대로 쓰지 않고, 값을 조정해 주행 루프에 주입합니다.

| 항목 | 값 |
|---|---|
| 적용 반경 | 38 m |
| 조향 보정 | 방향 차이 × 0.015 |
| 조향 제한 | ±0.25 |
| 속도 상한 | 40 km/h 초과 시 감속 |

## 폴더 구조

```
├── server/            관제 서버 (FastAPI · Redis · WebSocket · Gemini 지침 생성 · Validator)
│   ├── main.py
│   ├── data/          Town06 도로·건물 GeoJSON, 제보 예시 (road_reports.jsonl)
│   ├── guidelines/    LLM 지침 후보 · 승인 · 거절 기록 (JSON)
│   └── tools/         CARLA 맵 → GeoJSON 추출 스크립트
├── frontend/          웹 관제 대시보드 (React · Vite · Deck.gl)
├── mobile/            모바일 V2X 제보 앱 (Expo · React Native)
├── agent/             대시보드와 연동되는 CARLA 차량 에이전트 (BehaviorAgent · WebSocket)
├── tfpp/              TransFuser++ 지침 주입 평가
│   ├── team_code/     C-ITS 지침을 주입하는 TransFuser++ 에이전트 (cits_agent_prod.py = 평가용)
│   ├── routes/        시나리오 30 · Town06 경로
│   ├── scripts/       평가 실행 스크립트
│   ├── analysis/      결과 추출 · 표 작성
│   ├── results/       평가 결과 JSON · CSV
│   └── patches/       leaderboard · scenario_runner 수정분
└── docs/              README 이미지 · 시연 영상
```

## 실행 방법

| 항목 | 버전 |
|---|---|
| OS | Ubuntu 22.04 |
| Python | 3.10 (conda) |
| 시뮬레이터 | CARLA 0.9.15 (GPU 필요) |
| 평가 | TransFuser++ ([carla_garage](https://github.com/autonomousvision/carla_garage)) · CARLA Leaderboard 2.0 |

```bash
# 0) 환경
conda env create -f server/environment.yml          # cits_backend
cp server/.env.example server/.env                  # GEMINI_API_KEY 등 입력
cd server && docker compose up -d && cd ..          # Redis · PostGIS

# 1) CARLA 실행 후 Town06 로드
$CARLA_ROOT/CarlaUE4.sh
python $CARLA_ROOT/PythonAPI/util/config.py -m Town06

# 2) 관제 서버 (8080) — 차선 노드 CSV는 server/data/town06_topology_nodes.csv (또는 LANE_CSV_PATH)
cd server && export $(grep -v '^#' .env | xargs) && uvicorn main:app --host 0.0.0.0 --port 8080

# 3) 웹 대시보드 (5173)
cd frontend && npm install && npm run dev

# 4) CARLA 차량 에이전트
python agent/cits_agent.py

# 5) 모바일 앱
cd mobile && cp .env.example .env && npm install && npx expo start
```

**TransFuser++ 지침 주입 평가**: [carla_garage](https://github.com/autonomousvision/carla_garage)를 받아 `tfpp/team_code/` 의 에이전트와 `tfpp/routes/`, `tfpp/scripts/` 를 복사하고, `tfpp/patches/` 를 leaderboard · scenario_runner 에 적용한 뒤 `bash eval_scenario_30.sh` 로 실행합니다 (conda 환경: `tfpp/environment.yml`).

> CARLA는 용량이 크고 GPU가 필요해, 결과는 위의 이미지·표·[시연 영상](docs/videos)으로 확인할 수 있게 정리했습니다.

## 향후 과제

- 승인된 지침의 자동 반영 (차량이 참고하거나 거부할 수 있는 조언형)
- LTE-V2X · SAE J2735 기반 실제 C-ITS 연동
