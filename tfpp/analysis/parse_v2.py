import json
import csv
import os

# v2 결과 파일 지정
input_file = "cits_eval_30_result.json"
output_csv = "combined_results_v2.csv"

headers = ["Rep", "Status", "Score", "Completion(%)", "Penalty", "Coll_V", "Dev", "Blocked"]
all_records = []

if os.path.exists(input_file):
    with open(input_file, 'r') as f:
        data = json.load(f)
    
    records = data.get('_checkpoint', {}).get('records', [])
    for record in records:
        route_id = record.get('route_id', '')
        rep = route_id.split('_rep')[-1] if '_rep' in route_id else "0"
        s = record.get('scores', {})
        inf = record.get('infractions', {})
        
        all_records.append([
            rep,
            "Success" if "Failed" not in record.get('status', '') else "Failed",
            round(s.get('score_composed', 0), 2),
            round(s.get('score_route', 0), 2),
            round(s.get('score_penalty', 0), 3),
            len(inf.get('collisions_vehicle', [])),
            len(inf.get('route_dev', [])),
            len(inf.get('vehicle_blocked', []))
        ])

    with open(output_csv, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(all_records)
    print(f"✅ {len(all_records)}개의 데이터가 '{output_csv}'로 저장되었습니다.")
else:
    print(f"❌ {input_file} 파일이 존재하지 않습니다.")
