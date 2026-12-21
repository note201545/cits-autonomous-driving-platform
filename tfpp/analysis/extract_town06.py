import xml.etree.ElementTree as ET

# 현재 폴더(carla_garage) 안의 경로를 지정
input_file = 'leaderboard/data/longest6.xml'
output_file = 'longest6_town06.xml' # 추출된 파일을 현재 폴더에 바로 저장

tree = ET.parse(input_file)
root = tree.getroot()

# Town06이 아닌 모든 경로는 삭제
for route in root.findall('route'):
    if route.get('town') != 'Town06':
        root.remove(route)

tree.write(output_file)
print("성공적으로 Town06 경로만 추출되었습니다: " + output_file)
