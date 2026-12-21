import xml.etree.ElementTree as ET

try:
    tree = ET.parse('longest6_town06.xml')
    root = tree.getroot()
    for route in root.findall('route'):
        if route.get('id') != 'RouteScenario_30':
            root.remove(route)
    tree.write('route_30_only.xml')
    print("✅ 시나리오 30번 경로 분리 완료 (route_30_only.xml)")
except Exception as e:
    print("❌ 오류 발생: ", e)
