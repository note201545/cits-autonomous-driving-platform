#!/bin/bash

# 평가 결과지 초기화
rm -f cits_test.json

export CARLA_ROOT=${CARLA_ROOT:-$HOME/carla}
export SCENARIO_RUNNER_ROOT=~/workspace/scenario_runner
export LEADERBOARD_ROOT=~/workspace/leaderboard
export PYTHONPATH="${CARLA_ROOT}/PythonAPI/carla/":"${SCENARIO_RUNNER_ROOT}":"${LEADERBOARD_ROOT}":${PYTHONPATH}

echo "=================================================="
echo "🛡️ C-ITS 하이브리드 아키텍처 테스트 시작"
echo "실행 에이전트: team_code/cits_agent.py"
echo "경로 파일: longest6_town06.xml"
echo "=================================================="

python ${LEADERBOARD_ROOT}/leaderboard/leaderboard_evaluator.py \
--routes=longest6_town06.xml \
--repetitions=1 \
--agent=team_code/cits_agent_prod.py \
--agent-config=models/pretrained_models/all_towns \
--track=SENSORS \
--resume=True \
--checkpoint=cits_test.json
