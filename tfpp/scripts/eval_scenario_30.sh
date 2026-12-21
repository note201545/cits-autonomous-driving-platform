#!/bin/bash

# 평가 결과지 초기화 (이전 결과 덮어쓰기 방지)
rm -f cits_eval_30_result.json

# 파이썬 print() 강제 즉시 출력
export PYTHONUNBUFFERED=1

# 🚨 자폭 스위치
trap "echo -e '\n🛑 [강제 종료] 시뮬레이터 정리를 생략하고 즉시 종료합니다.'; pkill -9 -f leaderboard_evaluator.py; exit" SIGINT

export CARLA_ROOT=${CARLA_ROOT:-$HOME/carla}
export SCENARIO_RUNNER_ROOT=~/workspace/scenario_runner
export LEADERBOARD_ROOT=~/workspace/leaderboard
export PYTHONPATH="${CARLA_ROOT}/PythonAPI/carla/":"${SCENARIO_RUNNER_ROOT}":"${LEADERBOARD_ROOT}":${PYTHONPATH}

echo "=================================================="
echo "🏆 C-ITS 아키텍처 단일 시나리오(30) 집중 평가 시작"
echo "실행 에이전트: team_code/cits_agent_prod.py"
echo "반경 30m 가상 가드레일 / 동적 제동 탑재"
echo "평가 횟수: 10회 반복"
echo "=================================================="

# 핵심 파라미터가 10회 반복 및 새 XML 파일로 수정되었습니다.
python ${LEADERBOARD_ROOT}/leaderboard/leaderboard_evaluator.py \
--routes=scenario_30.xml \
--repetitions=30 \
--agent=team_code/cits_agent_prod.py \
--agent-config=models/pretrained_models/all_towns \
--track=SENSORS \
--resume=True \
--checkpoint=cits_eval_30_result.json
