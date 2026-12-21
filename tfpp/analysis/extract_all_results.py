import json
import csv
import os

# 확보하신 4개의 결과 파일 목록
file_list = [
    "town06_results.json",
    "town06_results_20260412_005511.json",
    "town06_results_20260412_123130.json",
    "town06_results_20260412_204321.json"
]

output_csv = "combined_results.csv"

# CSV 파일에 기록할 컬럼명 (보고서용)
headers = [
    "File_Name", "Scenario_ID", "Repetition", "Status", 
    "Driving_Score", "Route_Completion(%)", "Infraction_Penalty", 
    "Vehicle_Collisions", "Red_Light", "Route_Deviation", "Blocked"
]

all_records_data = []

print("="*80)
print(f"{'파일 읽는 중...':<30} | {'추출된 기록 수'}")
print("="*80)

for file_name in file_list:
    if not os.path.exists(file_name):
        print(f"\033[91m[실패]\033[0m {file_name} 파일을 찾을 수 없습니다.")
        continue
        
    try:
        with open(file_name, 'r') as f:
            data = json.load(f)
            
        records = data.get('_checkpoint', {}).get('records', [])
        print(f"[성공] {file_name:<30} | {len(records)}회 주행 기록 추출")
        
        for record in records:
            # 시나리오 ID와 반복 회차 분리 (예: RouteScenario_30_rep0 -> 30, 0)
            route_full = record.get('route_id', '')
            parts = route_full.replace('RouteScenario_', '').split('_rep')
            scenario_id = parts[0] if len(parts) > 0 else 'Unknown'
            repetition = parts[1] if len(parts) > 1 else 'Unknown'
            
            status = "Success" if "Failed" not in record.get('status', '') else "Failed"
            
            scores = record.get('scores', {})
            infractions = record.get('infractions', {})
            
            # 핵심 데이터 추출
            row = [
                file_name.replace('town06_results', '').replace('.json', '').replace('_', ''), # 파일 식별자
                scenario_id,
                repetition,
                status,
                round(scores.get('score_composed', 0), 2),
                round(scores.get('score_route', 0), 2),
                round(scores.get('score_penalty', 0), 4),
                len(infractions.get('collisions_vehicle', [])),
                len(infractions.get('red_light', [])),
                len(infractions.get('route_dev', [])),
                len(infractions.get('vehicle_blocked', []))
            ]
            all_records_data.append(row)
            
    except Exception as e:
        print(f"\033[91m[오류]\033[0m {file_name} 처리 중 에러 발생: {e}")

# CSV 파일로 저장
with open(output_csv, 'w', newline='', encoding='utf-8-sig') as f:
    writer = csv.writer(f)
    writer.writerow(headers)
    writer.writerows(all_records_data)

print("="*80)
print(f"🎉 총 {len(all_records_data)}개의 주행 데이터가 '{output_csv}' 파일로 성공적으로 통합되었습니다!")
print("💡 이 파일을 엑셀이나 구글 스프레드시트에서 열어서 보고서용 표를 작성하세요.")
print("="*80)
