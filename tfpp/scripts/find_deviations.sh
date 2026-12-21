#!/bin/bash

# 좌표 추적 전용 결과 파일명
RESULT_FILE="cits_deviation_coords.json"

# 이전 기록 삭제
rm -f $RESULT_FILE

export PYTHONUNBUFFERED=1
trap "echo -e '\n🛑 [강제 종료] 즉시 종료합니다.'; pkill -9 -f leaderboard_evaluator.py; exit" SIGINT

export CARLA_ROOT=${CARLA_ROOT:-$HOME/carla}
export SCENARIO_RUNNER_ROOT=~/workspace/scenario_runner
export LEADERBOARD_ROOT=~/workspace/leaderboard
export PYTHONPATH="${CARLA_ROOT}/PythonAPI/carla/":"${SCENARIO_RUNNER_ROOT}":"${LEADERBOARD_ROOT}":${PYTHONPATH}

echo "=================================================="
echo " 🕵️‍♂️ 시나리오 30~35 경로 이탈 좌표 추적 주행 시작"
echo " 평가 횟수: 1회 (좌표 수집 목적)"
echo " 출력 파일: $RESULT_FILE"
echo "=================================================="

python ${LEADERBOARD_ROOT}/leaderboard/leaderboard_evaluator.py \
--routes=longest6_town06.xml \
--repetitions=1 \
--agent=team_code/cits_agent_prod.py \
--agent-config=models/pretrained_models/all_towns \
--track=SENSORS \
--resume=True \
--checkpoint=$RESULT_FILE
