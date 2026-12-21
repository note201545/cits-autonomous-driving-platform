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
