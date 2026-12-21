import carla
import json
import math

# 1. CARLA 서버 연결 및 환경 객체 로드
client = carla.Client('localhost', 2000)
client.set_timeout(10.0)
world = client.get_world()

# 2. 도로 추출 시 사용했던 기준점과 지구 반지름
LAT_ORIGIN = 37.5665
LON_ORIGIN = 126.9780
EARTH_RADIUS = 6378137.0


SCALE_X = 0.53
SCALE_Y = 0.6 

OFFSET_X = -20.0 
OFFSET_Y = -20.0 
# ==========================================

def convert_to_latlon(x, y):
    """CARLA 평면 좌표를 스케일/오프셋 적용 후 위경도로 변환"""
    # [변환 1단계] 비율 수축/팽창 적용
    x = x * SCALE_X
    y = y * SCALE_Y
    
    # [변환 2단계] 평행 이동 적용
    x += OFFSET_X
    y += OFFSET_Y
    
    # [변환 3단계] 위경도 프로젝션 (Y축 부호 반전 포함)
    dlat = (-y / EARTH_RADIUS) * (180.0 / math.pi)
    dlon = (x / (EARTH_RADIUS * math.cos(math.pi * LAT_ORIGIN / 180.0))) * (180.0 / math.pi)
    return [LON_ORIGIN + dlon, LAT_ORIGIN + dlat]

# 3. CARLA 맵 내의 "건물(Buildings)" 라벨을 가진 모든 객체 가져오기
buildings = world.get_environment_objects(carla.CityObjectLabel.Buildings)
features = []

print(f"⏳ 총 {len(buildings)}개의 3D 건물 좌표를 정밀 재조정하여 추출합니다...")

for obj in buildings:
    bbox = obj.bounding_box
    
    # CARLA 내장 엔진을 통해 완벽한 월드 좌표 꼭짓점 8개 동시 추출
    try:
        vertices = bbox.get_world_vertices(obj.transform)
    except Exception as e:
        continue # 가끔 Bounding Box가 깨진 객체는 건너뜁니다
    
    # 바닥면 추출: z(높이)값이 가장 낮은 점 4개를 골라내어 건물의 바닥을 찾습니다.
    lower_vertices = sorted(vertices, key=lambda v: v.z)[:4]
    
    # 꼬임 방지: 4개의 점이 모래시계 모양으로 꼬이지 않도록 중심점을 기준으로 둥글게 정렬(atan2)
    cx = sum(v.x for v in lower_vertices) / 4
    cy = sum(v.y for v in lower_vertices) / 4
    lower_vertices.sort(key=lambda v: math.atan2(v.y - cy, v.x - cx))
    
    # 위경도 변환
    polygon_latlon = []
    for v in lower_vertices:
        lon, lat = convert_to_latlon(v.x, v.y)
        polygon_latlon.append([lon, lat])
        
    # 다각형을 닫기 위해 첫 번째 점을 마지막에 추가 (GeoJSON 필수 규칙)
    if len(polygon_latlon) > 0:
        polygon_latlon.append(polygon_latlon[0])
    
    feature = {
        "type": "Feature",
        "geometry": {
            "type": "Polygon",
            "coordinates": [polygon_latlon]
        },
        "properties": {
            "id": obj.id,
            "name": obj.name,
            "height": bbox.extent.z * 2.0  # 건물의 실제 높이
        }
    }
    features.append(feature)

# 4. JSON 파일로 저장
output_filename = "town06_buildings.geojson"
with open(output_filename, "w") as f:
    json.dump({"type": "FeatureCollection", "features": features}, f)

print(f"✅ 추출 완료! 총 {len(features)}개의 건물 데이터가 '{output_filename}'으로 저장되었습니다.")
