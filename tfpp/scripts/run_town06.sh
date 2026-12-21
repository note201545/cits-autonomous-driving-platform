#!/bin/bash
export CARLA_ROOT=${CARLA_ROOT:-$HOME/carla}
export SCENARIO_RUNNER_ROOT=~/workspace/scenario_runner
export LEADERBOARD_ROOT=~/workspace/leaderboard
export PYTHONPATH="${CARLA_ROOT}/PythonAPI/carla/":"${SCENARIO_RUNNER_ROOT}":"${LEADERBOARD_ROOT}":${PYTHONPATH}

# 1. 현재 날짜와 시간을 구해서 파일명에 삽입 (예: 20260412_143000)
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
RESULT_FILE="town06_results_${TIMESTAMP}.json"

# 2. 각 경로당 반복 횟수 설정 (논문용으로는 보통 3을 많이 사용합니다)
REPETITIONS=3 

echo "=================================================="
echo "TransFuser++ Town06 집중 벤치마크 시작! (Headless)"
echo "반복 횟수(Repetitions): ${REPETITIONS}회"
echo "결과 저장: ${RESULT_FILE}"
echo "=================================================="

# 리더보드 평가 실행 (반복 옵션 추가됨)
python ${LEADERBOARD_ROOT}/leaderboard/leaderboard_evaluator.py \
--routes=longest6_town06.xml \
--repetitions=${REPETITIONS} \
--agent=team_code/sensor_agent.py \
--agent-config=models/pretrained_models/all_towns \
--track=SENSORS \
--resume=True \
--checkpoint=${RESULT_FILE}
