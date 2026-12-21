import json
import os

file_name = "town06_results_20260412_005511.json"

if not os.path.exists(file_name):
    print(f"❌ {file_name} 파일을 찾을 수 없습니다.")
    exit()

with open(file_name, 'r') as f:
    data = json.load(f)

records = data.get('_checkpoint', {}).get('records', [])

print("="*70)
print(" 🕵️‍♂️ C-ITS 에피소드 정밀 해부 리포트 (실패 사유 및 충돌 로그)")
print("="*70)

for record in records:
    route_full = record.get('route_id', '')
    rep = route_full.split('_rep')[-1] if '_rep' in route_full else "?"
    
    status = record.get('status', '')
    comp = record.get('scores', {}).get('score_route', 0)
    
    # 1. 에피소드 헤더
    if "Failed" in status:
        print(f"\n❌ [Repetition {rep}] - 상태: {status} (완주율: {comp:.1f}%)")
    else:
        print(f"\n✅ [Repetition {rep}] - 상태: {status} (완주율: {comp:.1f}%)")
        
    infractions = record.get('infractions', {})
    
    # 2. 실패(강제 종료) 사유 분석
    blocked = infractions.get('vehicle_blocked', [])
    timeout = infractions.get('route_timeout', [])
    if blocked:
        print(f"  🛑 [치명적 실패] 에이전트 멈춤(Blocked): {blocked[0]}")
    if timeout:
        print(f"  ⏰ [치명적 실패] 시간 초과(Timeout): {timeout[0]}")
        
    # 3. 경로 이탈 기록
    dev = infractions.get('route_dev', [])
    if dev:
        print(f"  ⚠️ [경로 이탈] {len(dev)}회 발생: {dev[0]}")
        
    # 4. 차량 충돌 상세 기록
    col_v = infractions.get('collisions_vehicle', [])
    if col_v:
        print(f"  💥 [차량 충돌] 총 {len(col_v)}회 발생")
        # 로그가 너무 길어질 수 있으므로 첫 2건만 상세 좌표 출력
        for i, log in enumerate(col_v[:2]):
            print(f"      - {log}")
        if len(col_v) > 2:
            print(f"      - ... (외 {len(col_v)-2}건의 연쇄/반복 충돌)")
            
    # 5. 신호 위반 기록
    red = infractions.get('red_light', [])
    if red:
        print(f"  🚦 [신호 위반] 총 {len(red)}회 발생: {red[0]}")

print("\n" + "="*70)
