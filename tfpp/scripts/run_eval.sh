#!/bin/bash

export CARLA_ROOT=${CARLA_ROOT:-$HOME/carla}
export SCENARIO_RUNNER_ROOT=${SCENARIO_RUNNER_ROOT:-$HOME/workspace/scenario_runner}
export LEADERBOARD_ROOT=${LEADERBOARD_ROOT:-$HOME/workspace/leaderboard}
export PYTHONPATH="${CARLA_ROOT}/PythonAPI/carla/":"${SCENARIO_RUNNER_ROOT}":"${LEADERBOARD_ROOT}":${PYTHONPATH}

echo "=================================================="
echo "TransFuser++ SOTA 모델 평가(및 관제망 연동)를 시작합니다!"
echo "모델 경로: models/pretrained_models/all_towns"
echo "=================================================="

python ${LEADERBOARD_ROOT}/leaderboard/leaderboard_evaluator.py \
--port=2000 \
--traffic-manager-port=8000 \
--routes=${LEADERBOARD_ROOT}/data/routes_devtest.xml \
--agent=team_code/sensor_agent.py \
--agent-config=models/pretrained_models/all_towns \
--track=SENSORS \
--resume=False \
--checkpoint=evaluation_results.json
