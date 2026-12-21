#!/bin/bash

echo "=================================================="
echo "🔍 시나리오 30번 테스트 자가 진단 시작..."
echo "=================================================="

# 1. 원본 파일 존재 여부 확인
if [ ! -f "longest6_town06.xml" ]; then
    echo "❌ [1단계 실패] 'longest6_town06.xml' 파일이 현재 폴더에 없습니다!"
    exit 1
else
    echo "✅ [1단계 통과] 원본 경로 파일 확인 완료"
fi

# 2. 파이썬 스크립트 안전하게 생성 및 실행
cat << 'PYEOF' > extract_30_safe.py
import xml.etree.ElementTree as ET
import sys

try:
    tree = ET.parse('longest6_town06.xml')
    root = tree.getroot()
    # 안전하게 리스트로 변환 후 삭제 진행
    for route in list(root.findall('route')):
        if route.get('id') != 'RouteScenario_30':
            root.remove(route)
    tree.write('route_30_only.xml')
    print("✅ [2단계 통과] 시나리오 30번 전용 XML 파일 생성 완료")
except Exception as e:
    print(f"❌ [2단계 실패] XML 처리 중 파이썬 에러: {e}")
    sys.exit(1)
PYEOF

python extract_30_safe.py
if [ $? -ne 0 ]; then exit 1; fi

# 3. CARLA 및 리더보드 환경 변수 검사
export CARLA_ROOT=${CARLA_ROOT:-$HOME/carla}
export SCENARIO_RUNNER_ROOT=~/workspace/scenario_runner
export LEADERBOARD_ROOT=~/workspace/leaderboard
export PYTHONPATH="${CARLA_ROOT}/PythonAPI/carla/":"${SCENARIO_RUNNER_ROOT}":"${LEADERBOARD_ROOT}":${PYTHONPATH}

if [ ! -d "$CARLA_ROOT" ]; then
    echo "❌ [3단계 실패] CARLA 폴더($CARLA_ROOT)를 찾을 수 없습니다!"
    exit 1
fi
echo "✅ [3단계 통과] 환경 변수 및 경로 확인 완료"

echo "=================================================="
echo "🚀 모든 준비 완료! 본격적인 주행 평가를 시작합니다..."
echo "=================================================="

# 4. 평가 실행
python ${LEADERBOARD_ROOT}/leaderboard/leaderboard_evaluator.py \
--routes=route_30_only.xml \
--repetitions=1 \
--agent=team_code/sensor_agent.py \
--agent-config=models/pretrained_models/all_towns \
--track=SENSORS \
--checkpoint=test01.json
