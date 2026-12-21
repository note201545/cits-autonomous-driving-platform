import json
import csv
import os

# 분석할 대상 파일 (25회 주행 기록)
input_file = "cits_eval_30_result.json"
output_csv = "combined_results_v2.csv"

# 사용자가 요청한 표준 헤더 구성
headers = [
    "File_Name", "Scenario_ID", "Repetition", "Status", 
    "Driving_Score", "Route_Completion(%)", "Infraction_Penalty", 
    "Vehicle_Collisions", "Red_Light", "Route_Deviation", "Blocked"
]

all_records = []

if os.path.exists(input_file):
    try:
        with open(input_file, 'r') as f:
            data = json.load(f)
            
        records = data.get('_checkpoint', {}).get('records', [])
        
        for record in records:
            route_full = record.get('route_id', '')
            # 반복 회차 번호만 추출
            repetition = route_full.split('_rep')[-1] if '_rep' in route_full else "0"
            
            status = "Success" if "Failed" not in record.get('status', '') else "Failed"
            scores = record.get('scores', {})
            inf = record.get('infractions', {})
            
            row = [
                "CITS_PROD",  # 파일 식별자
                "30",         # 시나리오 ID
                repetition,   # 반복 회차
                status,
                round(scores.get('score_composed', 0), 2),
                round(scores.get('score_route', 0), 2),
                round(scores.get('score_penalty', 0), 4),
                len(inf.get('collisions_vehicle', [])),
                len(inf.get('red_light', [])),
                len(inf.get('route_dev', [])), # 🌟 이전 기록에선 1이었던 부분
                len(inf.get('vehicle_blocked', []))
            ]
            all_records.append(row)
            
        with open(output_csv, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerows(all_records)
            
        print(f"✅ {len(all_records)}개의 데이터를 '{output_csv}'에 표준 포맷으로 저장했습니다.")
            
    except Exception as e:
        print(f"❌ 에러 발생: {e}")
