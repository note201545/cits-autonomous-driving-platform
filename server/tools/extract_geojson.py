import carla
import json
import math

# 1. CARLA 서버 연결
client = carla.Client('localhost', 2000)
client.set_timeout(10.0)

# 2. Town06 맵 로드 확인
world = client.get_world()
if not world.get_map().name.endswith('Town06'):
    print("🗺️ Town06 맵으로 변경 중...")
    world = client.load_world('Town06')
carla_map = world.get_map()

# 3. 가상의 지구 중심 좌표 (서울시청 기준)
LAT_ORIGIN = 37.5665
LON_ORIGIN = 126.9780
EARTH_RADIUS = 6378137.0

# 4. 좌표 변환 함수 (CARLA 미터 단위 -> 위경도)
def convert_to_latlon(x, y):
    dlat = (-y / EARTH_RADIUS) * (180.0 / math.pi)
    dlon = (x / (EARTH_RADIUS * math.cos(math.pi * LAT_ORIGIN / 180.0))) * (180.0 / math.pi)
    return [LON_ORIGIN + dlon, LAT_ORIGIN + dlat]

# 5. 도로망 토폴로지 추출
print("⏳ 도로망(Topology) 추출 중... 잠시만 기다려주세요.")
topology = carla_map.get_topology()
features = []

for segment in topology:
    wp1, wp2 = segment[0], segment[1]
    
    # 두 노드 사이를 1미터 간격의 웨이포인트들로 채움
    waypoints = wp1.next_until_lane_end(1.0)
    
    # 각 웨이포인트를 위경도로 변환
    coordinates = []
    for wp in [wp1] + waypoints + [wp2]:
        lon, lat = convert_to_latlon(wp.transform.location.x, wp.transform.location.y)
        coordinates.append([lon, lat])
        
    # GeoJSON Feature (선분) 생성
    feature = {
        "type": "Feature",
        "geometry": {
            "type": "LineString",
            "coordinates": coordinates
        },
        "properties": {
            "road_id": wp1.road_id,
            "lane_id": wp1.lane_id
        }
    }
    features.append(feature)

# 6. JSON 파일로 저장
geojson_data = {
    "type": "FeatureCollection",
    "features": features
}

output_filename = "town06_roads.geojson"
with open(output_filename, "w") as f:
    json.dump(geojson_data, f)

print(f"✅ 추출 완료! 총 {len(features)}개의 차선 구간이 '{output_filename}'으로 저장되었습니다.")
