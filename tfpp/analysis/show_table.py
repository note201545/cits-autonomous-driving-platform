import json

def print_result_table(json_file):
    try:
        with open(json_file, 'r') as f:
            data = json.load(f)
        
        # Leaderboard 2.0 결과 파일에서 라벨과 수치 배열 추출
        labels = data.get('labels') or data.get('_checkpoint', {}).get('global_record', {}).get('labels', [])
        values = data.get('values') or data.get('_checkpoint', {}).get('global_record', {}).get('values', [])
        
        if not labels or not values:
            print("❌ 데이터를 찾을 수 없습니다. JSON 구조를 확인해 주세요.")
            return

        print("\n" + "="*55)
        print(f"{'자율주행 평가 지표 (Metrics)':<35} | {'결과 (Values)'}")
        print("="*55)
        
        for label, value in zip(labels, values):
            # 연구에 가장 중요한 4대 핵심 지표는 노란색으로 강조
            if label in ['Driving score', 'Route completion', 'Infraction penalty', 'Collisions with vehicles']:
                print(f"\033[93m{label:<35} | {value}\033[0m") 
            else:
                print(f"{label:<35} | {value}")
                
        print("="*55 + "\n")
        
    except FileNotFoundError:
        print(f"❌ {json_file} 파일을 찾을 수 없습니다.")
    except Exception as e:
        print(f"❌ 오류가 발생했습니다: {e}")

if __name__ == "__main__":
    print_result_table('town06_results.json')
