from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, File, UploadFile, Form
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional, Any
import asyncio
import json
import os
import time  # time 모듈 추가됨
import redis.asyncio as redis
import math
import pandas as pd
import shutil
import re
import urllib.request
import urllib.error

app = FastAPI(title="C-ITS 관제 백엔드")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

redis_client = redis.Redis(host='localhost', port=6379, decode_responses=True)

CARLA_LAT_ORIGIN = 37.5665  
CARLA_LON_ORIGIN = 126.9780
EARTH_RADIUS = 6378137.0       

def carla_to_wgs84(x, y):
    dlat = (-y / EARTH_RADIUS) * (180.0 / math.pi)
    dlon = (x / (EARTH_RADIUS * math.cos(math.pi * CARLA_LAT_ORIGIN / 180.0))) * (180.0 / math.pi)
    lon = CARLA_LON_ORIGIN + dlon
    lat = CARLA_LAT_ORIGIN + dlat
    return round(lon, 6), round(lat, 6)

def wgs84_to_carla(lon, lat):
    dlon = lon - CARLA_LON_ORIGIN
    dlat = lat - CARLA_LAT_ORIGIN
    x = dlon * (math.pi / 180.0) * (EARTH_RADIUS * math.cos(math.pi * CARLA_LAT_ORIGIN / 180.0))
    y = -dlat * (math.pi / 180.0) * EARTH_RADIUS
    return x, y

class CommandPayload(BaseModel):
    vehicle_id: str
    command: str

class IncidentPayload(BaseModel):
    id: str
    lon: float
    lat: float
    type: str

class LaneStatusPayload(BaseModel):
    segment_id: int
    status: str
    lon: float
    lat: float


class DestinationPayload(BaseModel):
    vehicle_id: Optional[str] = None
    segment_id: Optional[int] = None
    lon: float
    lat: float

# 모바일/웹에서 수집한 도로 제보를 파일(JSONL)로 저장하기 위한 모델
class RoadReportPayload(BaseModel):
    segment_id: int
    road_id: Optional[int] = None
    lane_id: Optional[int] = None
    report_type: str
    description: str
    source: str = "MOBILE_USER"
    lon: Optional[float] = None
    lat: Optional[float] = None


ALLOWED_REPORT_TYPES = {
    "ACCIDENT",
    "OBSTACLE",
    "CONGESTION",
    "LANE_BLOCKED",
    "ROAD_CLOSED",
    "CONSTRUCTION",
    "LANE_CHANGE_DIFFICULTY",
    "OTHER",
}

# DB 대신 사용하는 append-only JSONL 저장소
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
REPORT_FILE = os.path.join(DATA_DIR, "road_reports.jsonl")
os.makedirs(DATA_DIR, exist_ok=True)
report_file_lock = asyncio.Lock()

# ==========================================
# 1. 제보 및 차선 통제 엔드포인트 (중복 제거 & 통합)
# ==========================================
@app.post("/api/incident/report")
async def report_incident(payload: IncidentPayload):
    carla_x, carla_y = wgs84_to_carla(payload.lon, payload.lat)
    
    # 1. CARLA 에이전트 제어용 퍼블리시
    incident_cmd = {
        "command": "OBSTACLE_DETECTED",
        "incident_id": payload.id,
        "location": {"x": carla_x, "y": carla_y},
        "type": payload.type
    }
    await redis_client.publish("vehicle_commands", json.dumps(incident_cmd))
    
    # 2. 대시보드 및 모바일 앱으로 브로드캐스트 (manager 대신 Redis 사용)
    broadcast_msg = {"type": "incident", "data": payload.dict()}
    await redis_client.publish("live_telemetry", json.dumps(broadcast_msg))
    
    print(f"🚨 [장애물 제보] X={carla_x:.2f}, Y={carla_y:.2f} 전파 완료")
    return {"status": "success"}

@app.post("/api/incident/lane")
async def report_lane_incident(payload: LaneStatusPayload):
    carla_x, carla_y = wgs84_to_carla(payload.lon, payload.lat)
    status = payload.status.strip().upper()

    if status not in {"BLOCKED", "NORMAL"}:
        raise HTTPException(
            status_code=400,
            detail="status는 BLOCKED 또는 NORMAL이어야 합니다.",
        )

    # 관리자 패널의 차단/복구 상태를 CARLA 에이전트에도 전달한다.
    if status == "BLOCKED":
        vehicle_command = {
            "command": "OBSTACLE_DETECTED",
            "incident_id": f"LANE_{payload.segment_id}",
            "segment_id": payload.segment_id,
            "location": {"x": carla_x, "y": carla_y},
            "type": "LANE_BLOCKED",
        }
    else:
        vehicle_command = {
            "command": "ROAD_RESTORED",
            "incident_id": f"LANE_{payload.segment_id}",
            "segment_id": payload.segment_id,
            "location": {"x": carla_x, "y": carla_y},
            "type": "LANE_RESTORED",
        }

    await redis_client.publish(
        "vehicle_commands",
        json.dumps(vehicle_command),
    )

    # 대시보드 및 모바일 앱에도 같은 상태를 실시간 반영한다.
    broadcast_msg = {
        "type": "lane_status",
        "data": {
            "segment_id": payload.segment_id,
            "status": status,
        },
    }
    await redis_client.publish(
        "live_telemetry",
        json.dumps(broadcast_msg),
    )

    print(
        f"🛣️ [차선 상태 변경] Segment={payload.segment_id} "
        f"Status={status} X={carla_x:.2f}, Y={carla_y:.2f}"
    )

    return {
        "status": "success",
        "data": {
            "segment_id": payload.segment_id,
            "lane_status": status,
        },
    }


@app.post("/api/destination")
async def set_vehicle_destination(payload: DestinationPayload):
    """
    관리자 패널에서 선택한 지도 위치를 CARLA 차량의 새 목적지로 전달한다.

    vehicle_id가 있으면 해당 차량만 명령을 처리하고,
    None이면 현재 연결된 단일/모든 에이전트가 명령을 받을 수 있다.
    """
    carla_x, carla_y = wgs84_to_carla(payload.lon, payload.lat)

    destination_command = {
        "command": "SET_DESTINATION",
        "vehicle_id": payload.vehicle_id,
        "segment_id": payload.segment_id,
        "location": {
            "x": carla_x,
            "y": carla_y,
        },
    }

    await redis_client.publish(
        "vehicle_commands",
        json.dumps(destination_command),
    )

    print(
        f"🎯 [목적지 변경] Vehicle={payload.vehicle_id or 'AUTO'} "
        f"Segment={payload.segment_id} X={carla_x:.2f}, Y={carla_y:.2f}"
    )

    return {
        "status": "success",
        "data": {
            "vehicle_id": payload.vehicle_id,
            "segment_id": payload.segment_id,
            "carla_location": {
                "x": carla_x,
                "y": carla_y,
            },
        },
    }


@app.post("/api/command")
async def send_vehicle_command(payload: CommandPayload):
    command_data = {"vehicle_id": payload.vehicle_id, "command": payload.command}
    await redis_client.publish("vehicle_commands", json.dumps(command_data))
    return {"status": "success"}


# ==========================================
# 1-1. 도로/차선 제보 수집 API (JSONL 영구 저장)
# ==========================================
@app.post("/api/reports")
async def create_road_report(payload: RoadReportPayload):
    report_type = payload.report_type.strip().upper()
    description = payload.description.strip()

    if report_type not in ALLOWED_REPORT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"지원하지 않는 report_type 입니다: {report_type}",
        )

    if not description:
        raise HTTPException(
            status_code=400,
            detail="description은 비어 있을 수 없습니다.",
        )

    now = time.time()
    report = {
        "report_id": f"RPT_{time.time_ns()}",
        "segment_id": payload.segment_id,
        "road_id": payload.road_id,
        "lane_id": payload.lane_id,
        "report_type": report_type,
        "description": description,
        "source": payload.source,
        "lon": payload.lon,
        "lat": payload.lat,
        "status": "ACTIVE",
        "created_at": now,
    }

    # 동시에 여러 모바일 제보가 들어와도 한 줄씩 안전하게 저장
    async with report_file_lock:
        with open(REPORT_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(report, ensure_ascii=False) + "\n")

    # 웹/모바일 관제 화면에 실시간 공유
    await redis_client.publish(
        "live_telemetry",
        json.dumps(
            {"type": "road_report", "data": report},
            ensure_ascii=False,
        ),
    )

    print(
        f"📢 [도로 제보 저장] Segment={payload.segment_id} "
        f"Road={payload.road_id} Lane={payload.lane_id} Type={report_type}"
    )

    return {"status": "success", "data": report}


async def load_road_reports():
    """JSONL 파일에 저장된 전체 도로 제보를 읽어 반환한다."""
    reports = []

    if not os.path.exists(REPORT_FILE):
        return reports

    async with report_file_lock:
        with open(REPORT_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue

                try:
                    reports.append(json.loads(line))
                except json.JSONDecodeError:
                    # 손상된 한 줄 때문에 전체 조회가 실패하지 않도록 건너뜀
                    continue

    return reports


def empty_report_type_counts():
    """프론트엔드가 항상 동일한 키를 받을 수 있도록 0으로 초기화한다."""
    return {report_type: 0 for report_type in sorted(ALLOWED_REPORT_TYPES)}


@app.get("/api/reports")
async def get_road_reports():
    reports = await load_road_reports()
    reports.sort(key=lambda item: item.get("created_at", 0), reverse=True)
    return JSONResponse(content=reports)


@app.get("/api/reports/segment/{segment_id}")
async def get_segment_reports(segment_id: int):
    reports = await load_road_reports()

    segment_reports = [
        report
        for report in reports
        if report.get("segment_id") == segment_id
    ]

    segment_reports.sort(
        key=lambda item: item.get("created_at", 0),
        reverse=True,
    )

    return JSONResponse(
        content={
            "segment_id": segment_id,
            "count": len(segment_reports),
            "reports": segment_reports,
        }
    )


@app.get("/api/reports/stats")
async def get_all_report_stats():
    reports = await load_road_reports()
    now = time.time()
    segments = {}

    for report in reports:
        segment_id = report.get("segment_id")
        if segment_id is None:
            continue

        if segment_id not in segments:
            segments[segment_id] = {
                "segment_id": segment_id,
                "total_reports": 0,
                "active_reports": 0,
                "recent_24h": 0,
                "types": empty_report_type_counts(),
                "latest_report": None,
            }

        stats = segments[segment_id]
        stats["total_reports"] += 1

        if report.get("status") == "ACTIVE":
            stats["active_reports"] += 1

        created_at = report.get("created_at", 0) or 0
        if 0 <= now - created_at <= 86400:
            stats["recent_24h"] += 1

        report_type = report.get("report_type", "OTHER")
        if report_type not in stats["types"]:
            stats["types"][report_type] = 0
        stats["types"][report_type] += 1

        latest_report = stats["latest_report"]
        if (
            latest_report is None
            or created_at > (latest_report.get("created_at", 0) or 0)
        ):
            stats["latest_report"] = report

    segment_list = list(segments.values())
    segment_list.sort(
        key=lambda item: (item["total_reports"], item["recent_24h"]),
        reverse=True,
    )

    return JSONResponse(
        content={
            "total_reports": len(reports),
            "total_segments": len(segment_list),
            "segments": segment_list,
        }
    )


@app.get("/api/reports/stats/{segment_id}")
async def get_segment_report_stats(segment_id: int):
    reports = await load_road_reports()
    now = time.time()

    segment_reports = [
        report
        for report in reports
        if report.get("segment_id") == segment_id
    ]

    type_counts = empty_report_type_counts()
    active_reports = 0
    recent_24h = 0
    latest_report = None

    for report in segment_reports:
        report_type = report.get("report_type", "OTHER")
        if report_type not in type_counts:
            type_counts[report_type] = 0
        type_counts[report_type] += 1

        if report.get("status") == "ACTIVE":
            active_reports += 1

        created_at = report.get("created_at", 0) or 0
        if 0 <= now - created_at <= 86400:
            recent_24h += 1

        if (
            latest_report is None
            or created_at > (latest_report.get("created_at", 0) or 0)
        ):
            latest_report = report

    return JSONResponse(
        content={
            "segment_id": segment_id,
            "total_reports": len(segment_reports),
            "active_reports": active_reports,
            "recent_24h": recent_24h,
            "types": type_counts,
            "latest_report": latest_report,
        }
    )


# ==========================================
# 2. 웹소켓 (에이전트 및 대시보드/앱)
# ==========================================
@app.websocket("/ws/sensor")
async def websocket_sensor_endpoint(websocket: WebSocket):
    await websocket.accept()
    print("🚗 CARLA 에이전트 접속 완료!")
    pubsub = redis_client.pubsub()
    await pubsub.subscribe("vehicle_commands")

    async def listen_to_agent():
        try:
            while True:
                data = await websocket.receive_text()
                payload = json.loads(data)
                msg_type = payload.get("msg_type", "telemetry")
                vid = payload.get("vehicle_id")

                if msg_type == "route":
                    path_xy = payload.get("path_xy", [])
                    path_lonlat = [[*carla_to_wgs84(p[0], p[1])] for p in path_xy]
                    route_data = {"type": "route", "vehicle_id": vid, "path": path_lonlat}
                    route_json = json.dumps(route_data)
                    await redis_client.hset("routes_latest", vid, route_json)
                    await redis_client.publish("live_telemetry", route_json)
                    continue

                if msg_type == "telemetry":
                    loc = payload.get("location", {})
                    x, y = loc.get("x"), loc.get("y")
                    if vid and x is not None and y is not None:
                        lon, lat = carla_to_wgs84(x, y)
                        processed_payload = {
                            "vehicle_id": vid, "location": {"lon": lon, "lat": lat},
                            "speed": payload.get("speed", 0), "timestamp": payload.get("timestamp")
                        }
                        processed_json = json.dumps(processed_payload)
                        await redis_client.hset("vehicles_latest", vid, processed_json)
                        await redis_client.publish("live_telemetry", processed_json)
        except WebSocketDisconnect:
            print("❌ CARLA 에이전트 연결 끊김")

    async def listen_to_redis_commands():
        try:
            async for message in pubsub.listen():
                if message["type"] == "message":
                    await websocket.send_text(message["data"])
        except Exception:
            pass

    agent_task = asyncio.create_task(listen_to_agent())
    redis_task = asyncio.create_task(listen_to_redis_commands())
    done, pending = await asyncio.wait([agent_task, redis_task], return_when=asyncio.FIRST_COMPLETED)
    for task in pending: task.cancel()

@app.websocket("/ws/dashboard")
async def websocket_dashboard_endpoint(websocket: WebSocket):
    await websocket.accept()
    print("🖥️ 대시보드/모바일 앱 접속 완료!")
    pubsub = redis_client.pubsub()
    await pubsub.subscribe("live_telemetry")
    
    try:
        latest_data = await redis_client.hgetall("vehicles_latest")
        if latest_data:
            snapshot = [json.loads(v) for v in latest_data.values()]
            await websocket.send_text(json.dumps({"type": "snapshot", "data": snapshot}))

        latest_routes = await redis_client.hgetall("routes_latest")
        if latest_routes:
            for route_json in latest_routes.values():
                await websocket.send_text(route_json)

        async for message in pubsub.listen():
            if message["type"] == "message":
                raw_data = json.loads(message["data"])
                # 포맷팅된 이벤트(사고, 차선, 채팅)면 그대로 전송, 기본 텔레메트리면 live로 감싸기
                if "type" in raw_data:
                    await websocket.send_text(message["data"])
                else:
                    await websocket.send_text(json.dumps({"type": "live", "data": raw_data}))
                
    except WebSocketDisconnect:
        await pubsub.unsubscribe("live_telemetry")

# ==========================================
# 3. 맵 및 가이드라인, 채팅 API
# ==========================================
MAP_DATA_PATH = os.path.join(DATA_DIR, "town06_roads.geojson")
BUILDING_DATA_PATH = os.path.join(DATA_DIR, "town06_buildings.geojson")
LANE_CSV_PATH = os.getenv("LANE_CSV_PATH", os.path.join(DATA_DIR, "town06_topology_nodes.csv"))
GUIDELINE_DIR = os.path.join(BASE_DIR, "guidelines")
META_FILE = os.path.join(GUIDELINE_DIR, "meta.json")
CANDIDATE_DIR = os.path.join(GUIDELINE_DIR, "candidates")
APPROVED_DIR = os.path.join(GUIDELINE_DIR, "approved")
REJECTED_DIR = os.path.join(GUIDELINE_DIR, "rejected")
GUIDELINE_HISTORY_DIR = os.path.join(GUIDELINE_DIR, "history")

os.makedirs(GUIDELINE_DIR, exist_ok=True)
os.makedirs(CANDIDATE_DIR, exist_ok=True)
os.makedirs(APPROVED_DIR, exist_ok=True)
os.makedirs(REJECTED_DIR, exist_ok=True)
os.makedirs(GUIDELINE_HISTORY_DIR, exist_ok=True)

# LLM API 설정 - Google Gemini 3.1 Flash-Lite
# - GEMINI_API_KEY 환경변수를 권장
# - 기존 LLM_API_KEY도 호환용 fallback으로 허용
# - 별도 Gemini SDK 설치 없이 Python 표준 urllib로 REST generateContent API 호출
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("LLM_API_KEY")
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.1-flash-lite")
LLM_API_BASE = os.getenv(
    "LLM_API_BASE",
    "https://generativelanguage.googleapis.com/v1beta/models",
)
LLM_API_URL = f"{LLM_API_BASE}/{LLM_MODEL}:generateContent"

ALLOWED_GUIDELINE_ACTIONS = {
    "TARGET_SPEED",
    "KEEP_LANE",
    "CHANGE_LANE_LEFT",
    "CHANGE_LANE_RIGHT",
    "AVOID_SEGMENT",
    "STOP",
    "LIMIT_STEERING",
    "RESUME_NORMAL",
}

ALLOWED_RISK_LEVELS = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
GUIDELINE_FILE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")

@app.get("/api/map/roads")
async def get_road_network():
    with open(MAP_DATA_PATH, "r", encoding="utf-8") as f: return JSONResponse(content=json.load(f))

@app.get("/api/map/buildings")
async def get_building_network():
    with open(BUILDING_DATA_PATH, "r", encoding="utf-8") as f: return JSONResponse(content=json.load(f))

@app.get("/api/map/lanes")
async def get_lanes():
    df = pd.read_csv(LANE_CSV_PATH)
    lanes = []
    for _, row in df.iterrows():
        start_lon, start_lat = carla_to_wgs84(row['Start_X'], row['Start_Y'])
        end_lon, end_lat = carla_to_wgs84(row['End_X'], row['End_Y'])
        lanes.append({
            "segment_id": int(row['Segment_ID']), "road_id": int(row['Road_ID']), "lane_id": int(row['Lane_ID']),
            "start_lon": start_lon, "start_lat": start_lat, "end_lon": end_lon, "end_lat": end_lat,
            "change_left": bool(row['Change_Left']), "change_right": bool(row['Change_Right']),
        })
    return JSONResponse(content=lanes)

class GuidelineDescriptionPayload(BaseModel):
    description: str


class GuidelineContentPayload(BaseModel):
    content: Any


class GuidelineRestorePayload(BaseModel):
    backup_name: str


def _atomic_write_json(path: str, data: Any):
    """JSON 파일을 임시 파일에 쓴 뒤 원자적으로 교체한다."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(temp_path, path)


def load_guideline_meta():
    if not os.path.exists(META_FILE):
        return []

    try:
        with open(META_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def save_guideline_meta(meta):
    _atomic_write_json(META_FILE, meta)


def _next_guideline_id(meta):
    ids = [item.get("id") for item in meta if isinstance(item.get("id"), int)]
    return (max(ids) if ids else 0) + 1


def _safe_manual_guideline_filename(filename: str) -> str:
    safe_name = os.path.basename(filename or "").strip()
    if not safe_name or safe_name in {"meta.json"}:
        raise HTTPException(status_code=400, detail="사용할 수 없는 지침 파일명입니다.")
    if not safe_name.lower().endswith(".json"):
        raise HTTPException(status_code=400, detail="지침 파일은 .json 형식이어야 합니다.")
    if safe_name != filename:
        raise HTTPException(status_code=400, detail="파일 경로가 포함된 이름은 사용할 수 없습니다.")
    return safe_name


def _find_guideline_meta(guideline_id: int):
    meta = load_guideline_meta()
    for item in meta:
        if item.get("id") == guideline_id:
            return meta, item
    raise HTTPException(status_code=404, detail="등록된 지침을 찾을 수 없습니다.")


def _manual_guideline_path(entry: dict) -> str:
    safe_name = _safe_manual_guideline_filename(entry.get("name", ""))
    path = os.path.join(GUIDELINE_DIR, safe_name)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="지침 JSON 파일이 존재하지 않습니다.")
    return path


def _load_manual_guideline_content(path: str):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as error:
        raise HTTPException(
            status_code=422,
            detail=f"등록된 지침 JSON 형식이 손상되어 있습니다: {error}",
        ) from error


def _guideline_history_dir(entry: dict) -> str:
    stem = os.path.splitext(entry["name"])[0]
    safe_stem = re.sub(r"[^A-Za-z0-9_.-]", "_", stem)
    directory = os.path.join(GUIDELINE_HISTORY_DIR, safe_stem)
    os.makedirs(directory, exist_ok=True)
    return directory


def _backup_manual_guideline(entry: dict, source_path: str, reason: str = "edit"):
    if not os.path.isfile(source_path):
        return None

    history_dir = _guideline_history_dir(entry)
    stamp = time.time_ns()
    backup_name = f"{stamp}_{reason}.json"
    backup_path = os.path.join(history_dir, backup_name)
    shutil.copy2(source_path, backup_path)
    return backup_name


def _enrich_guideline_meta_entry(entry: dict) -> dict:
    result = dict(entry)
    path = os.path.join(GUIDELINE_DIR, result.get("name", ""))
    result.setdefault("description", "설명 없음")
    result.setdefault("created_at", None)
    result.setdefault("updated_at", None)
    result["file_exists"] = os.path.isfile(path)
    if result["file_exists"]:
        stat = os.stat(path)
        result["size_bytes"] = stat.st_size
        if not result.get("updated_at"):
            result["updated_at"] = stat.st_mtime
    else:
        result["size_bytes"] = 0
    return result


@app.get("/api/guidelines")
async def get_guidelines():
    meta = load_guideline_meta()
    return JSONResponse(content=[_enrich_guideline_meta_entry(item) for item in meta])


@app.post("/api/guidelines")
async def upload_guideline(
    file: UploadFile = File(...),
    description: str = Form("설명 없음"),
):
    filename = _safe_manual_guideline_filename(file.filename or "")
    raw = await file.read()

    try:
        content = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=400, detail=f"올바른 JSON 파일이 아닙니다: {error}") from error

    file_location = os.path.join(GUIDELINE_DIR, filename)
    meta = load_guideline_meta()
    now = time.time()

    existing = next((item for item in meta if item.get("name") == filename), None)
    if existing:
        if os.path.isfile(file_location):
            _backup_manual_guideline(existing, file_location, "upload")
        existing["description"] = description.strip() or "설명 없음"
        existing["updated_at"] = now
        entry = existing
    else:
        entry = {
            "id": _next_guideline_id(meta),
            "name": filename,
            "description": description.strip() or "설명 없음",
            "created_at": now,
            "updated_at": now,
        }
        meta.append(entry)

    _atomic_write_json(file_location, content)
    save_guideline_meta(meta)
    return {"status": "success", "data": _enrich_guideline_meta_entry(entry)}


@app.get("/api/guidelines/manual/{guideline_id}")
async def get_manual_guideline_detail(guideline_id: int):
    _, entry = _find_guideline_meta(guideline_id)
    path = _manual_guideline_path(entry)
    content = _load_manual_guideline_content(path)
    result = _enrich_guideline_meta_entry(entry)
    result["content"] = content
    return {"status": "success", "data": result}


@app.patch("/api/guidelines/manual/{guideline_id}/description")
async def update_manual_guideline_description(
    guideline_id: int,
    payload: GuidelineDescriptionPayload,
):
    meta, entry = _find_guideline_meta(guideline_id)
    description = payload.description.strip() or "설명 없음"
    entry["description"] = description
    entry["updated_at"] = time.time()
    save_guideline_meta(meta)
    return {"status": "success", "data": _enrich_guideline_meta_entry(entry)}


@app.put("/api/guidelines/manual/{guideline_id}/content")
async def update_manual_guideline_content(
    guideline_id: int,
    payload: GuidelineContentPayload,
):
    meta, entry = _find_guideline_meta(guideline_id)
    path = _manual_guideline_path(entry)

    if not isinstance(payload.content, (dict, list)):
        raise HTTPException(
            status_code=400,
            detail="JSON 최상위 데이터는 객체(object) 또는 배열(array)이어야 합니다.",
        )

    backup_name = _backup_manual_guideline(entry, path, "edit")
    _atomic_write_json(path, payload.content)
    entry["updated_at"] = time.time()
    save_guideline_meta(meta)

    result = _enrich_guideline_meta_entry(entry)
    result["content"] = payload.content
    result["backup_name"] = backup_name
    return {"status": "success", "data": result}


@app.get("/api/guidelines/manual/{guideline_id}/history")
async def get_manual_guideline_history(guideline_id: int):
    _, entry = _find_guideline_meta(guideline_id)
    history_dir = _guideline_history_dir(entry)
    history = []

    for name in os.listdir(history_dir):
        if not name.endswith(".json"):
            continue
        path = os.path.join(history_dir, name)
        stat = os.stat(path)
        history.append({
            "backup_name": name,
            "created_at": stat.st_mtime,
            "size_bytes": stat.st_size,
        })

    history.sort(key=lambda item: item["created_at"], reverse=True)
    return {"status": "success", "data": history}


@app.post("/api/guidelines/manual/{guideline_id}/restore")
async def restore_manual_guideline(
    guideline_id: int,
    payload: GuidelineRestorePayload,
):
    meta, entry = _find_guideline_meta(guideline_id)
    path = _manual_guideline_path(entry)
    history_dir = _guideline_history_dir(entry)
    backup_name = os.path.basename(payload.backup_name)

    if backup_name != payload.backup_name or not backup_name.endswith(".json"):
        raise HTTPException(status_code=400, detail="올바르지 않은 백업 파일명입니다.")

    backup_path = os.path.join(history_dir, backup_name)
    if not os.path.isfile(backup_path):
        raise HTTPException(status_code=404, detail="백업 파일을 찾을 수 없습니다.")

    # 복구 전에 현재 버전도 다시 백업한다.
    _backup_manual_guideline(entry, path, "before_restore")
    restored_content = _load_manual_guideline_content(backup_path)
    _atomic_write_json(path, restored_content)
    entry["updated_at"] = time.time()
    save_guideline_meta(meta)

    result = _enrich_guideline_meta_entry(entry)
    result["content"] = restored_content
    return {"status": "success", "data": result}


@app.delete("/api/guidelines/manual/{guideline_id}")
async def delete_manual_guideline(guideline_id: int):
    meta, entry = _find_guideline_meta(guideline_id)
    path = _manual_guideline_path(entry)
    _backup_manual_guideline(entry, path, "deleted")
    os.remove(path)
    meta = [item for item in meta if item.get("id") != guideline_id]
    save_guideline_meta(meta)
    return {"status": "success", "deleted_id": guideline_id}


# ==========================================
# 3-1. LLM 기반 주행 지침 후보 생성 / 검증 / 승인
# ==========================================

def get_lane_info_by_segment(segment_id: int):
    """CSV에서 지정 Segment의 도로/차선 메타데이터를 반환한다."""
    df = pd.read_csv(LANE_CSV_PATH)
    matched = df[df['Segment_ID'] == segment_id]

    if matched.empty:
        return None

    row = matched.iloc[0]
    start_lon, start_lat = carla_to_wgs84(row['Start_X'], row['Start_Y'])
    end_lon, end_lat = carla_to_wgs84(row['End_X'], row['End_Y'])

    return {
        "segment_id": int(row['Segment_ID']),
        "road_id": int(row['Road_ID']),
        "lane_id": int(row['Lane_ID']),
        "start_lon": start_lon,
        "start_lat": start_lat,
        "end_lon": end_lon,
        "end_lat": end_lat,
        "change_left": bool(row['Change_Left']),
        "change_right": bool(row['Change_Right']),
    }


def build_segment_statistics(reports, segment_id: int):
    now = time.time()
    segment_reports = [
        report for report in reports
        if report.get("segment_id") == segment_id
    ]
    segment_reports.sort(
        key=lambda item: item.get("created_at", 0) or 0,
        reverse=True,
    )

    type_counts = empty_report_type_counts()
    active_reports = 0
    recent_24h = 0

    for report in segment_reports:
        report_type = report.get("report_type", "OTHER")
        if report_type not in type_counts:
            type_counts[report_type] = 0
        type_counts[report_type] += 1

        if report.get("status") == "ACTIVE":
            active_reports += 1

        created_at = report.get("created_at", 0) or 0
        if 0 <= now - created_at <= 86400:
            recent_24h += 1

    return {
        "segment_id": segment_id,
        "total_reports": len(segment_reports),
        "active_reports": active_reports,
        "recent_24h": recent_24h,
        "types": type_counts,
        "recent_reports": [
            {
                "report_type": report.get("report_type", "OTHER"),
                "description": report.get("description", ""),
                "created_at": report.get("created_at"),
                "source": report.get("source"),
            }
            for report in segment_reports[:10]
        ],
    }


def guideline_output_schema():
    """LLM이 반드시 맞춰야 하는 Structured Outputs JSON Schema."""
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "risk_level": {
                "type": "string",
                "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"],
            },
            "reason": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "directives": {
                "type": "array",
                "minItems": 1,
                "maxItems": 4,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": sorted(ALLOWED_GUIDELINE_ACTIONS),
                        },
                        "value": {
                            "anyOf": [
                                {"type": "number"},
                                {"type": "null"},
                            ]
                        },
                        "trigger_distance_m": {
                            "anyOf": [
                                {"type": "number"},
                                {"type": "null"},
                            ]
                        },
                    },
                    "required": ["action", "value", "trigger_distance_m"],
                },
            },
        },
        "required": ["risk_level", "reason", "confidence", "directives"],
    }


def extract_gemini_text(response_json: dict) -> str:
    """Gemini generateContent 응답에서 최종 JSON 텍스트를 추출한다."""
    candidates = response_json.get("candidates") or []

    if not candidates:
        prompt_feedback = response_json.get("promptFeedback")
        raise ValueError(
            "Gemini 응답에 candidates가 없습니다. "
            f"promptFeedback={prompt_feedback}"
        )

    candidate = candidates[0]
    content = candidate.get("content") or {}
    parts = content.get("parts") or []

    text_parts = [
        part.get("text")
        for part in parts
        if isinstance(part, dict) and part.get("text")
    ]

    if not text_parts:
        raise ValueError(
            "Gemini 응답에서 생성된 텍스트를 찾지 못했습니다. "
            f"finishReason={candidate.get('finishReason')}"
        )

    return "".join(text_parts).strip()


def call_llm_sync(segment_context: dict) -> dict:
    """
    Gemini 3.1 Flash-Lite generateContent REST API를 호출하여
    C-ITS 주행 지침 후보 JSON을 생성한다.
    """
    if not GEMINI_API_KEY:
        raise RuntimeError(
            "Gemini API 키가 설정되지 않았습니다. "
            "GEMINI_API_KEY 환경변수를 설정하세요."
        )

    instructions = (
        "당신은 CARLA 기반 C-ITS 자율주행 시스템의 도로 지침 분석기입니다. "
        "여러 사용자의 제보를 직접 차량 제어 코드로 변환하지 말고, "
        "허용된 표준 directive만 사용하여 보수적인 주행 지침 후보를 생성하세요. "
        "제보 수가 적거나 근거가 약하면 위험도를 낮게 평가하고 과도한 개입을 피하세요. "
        "차선 변경은 제공된 change_left/change_right가 true일 때만 제안하세요. "
        "TARGET_SPEED의 value는 km/h이며 5~80 범위에서만 제안하세요. "
        "CHANGE_LANE_LEFT/RIGHT의 trigger_distance_m는 5~300m 범위에서 제안하세요. "
        "LIMIT_STEERING의 value는 0.05~1.0 범위의 최대 조향 제한값으로 사용하세요. "
        "STOP은 실제 사고/도로 폐쇄/명확한 정지 필요성이 있을 때만 사용하세요. "
        "서로 모순되는 좌/우 차선 변경이나 STOP과 TARGET_SPEED를 동시에 제안하지 마세요. "
        "설명(reason)은 한국어로 간결하고 검증 가능한 제보 통계를 근거로 작성하세요. "
        "반드시 제공된 JSON 스키마에 맞는 JSON만 출력하세요."
    )

    user_prompt = (
        "다음 Segment 데이터만 근거로 주행 지침 후보를 생성하세요.\n\n"
        + json.dumps(segment_context, ensure_ascii=False, indent=2)
    )

    request_body = {
        "systemInstruction": {
            "parts": [
                {"text": instructions}
            ]
        },
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": user_prompt}
                ],
            }
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": guideline_output_schema(),
            "temperature": 0.2,
        },
    }

    request = urllib.request.Request(
        LLM_API_URL,
        data=json.dumps(request_body, ensure_ascii=False).encode("utf-8"),
        headers={
            "x-goog-api-key": GEMINI_API_KEY,
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            response_json = json.loads(response.read().decode("utf-8"))

    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Gemini API HTTP {error.code}: {body[:1500]}"
        ) from error

    except urllib.error.URLError as error:
        raise RuntimeError(
            f"Gemini API 연결 실패: {error.reason}"
        ) from error

    output_text = extract_gemini_text(response_json)

    try:
        return json.loads(output_text)
    except json.JSONDecodeError as error:
        raise RuntimeError(
            "Gemini가 반환한 JSON을 해석할 수 없습니다. "
            f"응답={output_text[:1500]}"
        ) from error


def validate_generated_guideline(guideline: dict, lane_info: dict):
    errors = []

    risk_level = guideline.get("risk_level")
    if risk_level not in ALLOWED_RISK_LEVELS:
        errors.append(f"허용되지 않은 risk_level: {risk_level}")

    reason = guideline.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        errors.append("reason이 비어 있습니다.")

    confidence = guideline.get("confidence")
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
        errors.append("confidence는 숫자여야 합니다.")
    elif not 0 <= confidence <= 1:
        errors.append("confidence는 0~1 범위여야 합니다.")

    directives = guideline.get("directives")
    if not isinstance(directives, list) or not 1 <= len(directives) <= 4:
        errors.append("directives는 1~4개여야 합니다.")
        directives = []

    actions = []
    for index, directive in enumerate(directives):
        if not isinstance(directive, dict):
            errors.append(f"directives[{index}] 형식이 잘못되었습니다.")
            continue

        action = directive.get("action")
        value = directive.get("value")
        trigger_distance = directive.get("trigger_distance_m")
        actions.append(action)

        if action not in ALLOWED_GUIDELINE_ACTIONS:
            errors.append(f"허용되지 않은 action: {action}")
            continue

        if action == "TARGET_SPEED":
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not 5 <= value <= 80:
                errors.append("TARGET_SPEED value는 5~80 km/h 범위여야 합니다.")

        elif action == "CHANGE_LANE_LEFT":
            if not lane_info.get("change_left"):
                errors.append("해당 Segment는 좌측 차선 변경이 허용되지 않습니다.")
            if (
                not isinstance(trigger_distance, (int, float))
                or isinstance(trigger_distance, bool)
                or not 5 <= trigger_distance <= 300
            ):
                errors.append("CHANGE_LANE_LEFT trigger_distance_m는 5~300m여야 합니다.")

        elif action == "CHANGE_LANE_RIGHT":
            if not lane_info.get("change_right"):
                errors.append("해당 Segment는 우측 차선 변경이 허용되지 않습니다.")
            if (
                not isinstance(trigger_distance, (int, float))
                or isinstance(trigger_distance, bool)
                or not 5 <= trigger_distance <= 300
            ):
                errors.append("CHANGE_LANE_RIGHT trigger_distance_m는 5~300m여야 합니다.")

        elif action == "LIMIT_STEERING":
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0.05 <= value <= 1.0:
                errors.append("LIMIT_STEERING value는 0.05~1.0 범위여야 합니다.")

    if "CHANGE_LANE_LEFT" in actions and "CHANGE_LANE_RIGHT" in actions:
        errors.append("좌/우 차선 변경을 동시에 지시할 수 없습니다.")

    if "STOP" in actions and "TARGET_SPEED" in actions:
        errors.append("STOP과 TARGET_SPEED를 동시에 지시할 수 없습니다.")

    return errors


def safe_guideline_file_path(directory: str, candidate_id: str):
    if not GUIDELINE_FILE_ID_RE.fullmatch(candidate_id):
        raise HTTPException(status_code=400, detail="잘못된 candidate_id 입니다.")
    return os.path.join(directory, f"{candidate_id}.json")


def save_json_file(path: str, data: dict):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_json_file(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def list_guideline_records(directory: str):
    records = []
    if not os.path.isdir(directory):
        return records

    for filename in os.listdir(directory):
        if not filename.endswith(".json"):
            continue
        path = os.path.join(directory, filename)
        try:
            records.append(load_json_file(path))
        except (OSError, json.JSONDecodeError):
            continue

    records.sort(
        key=lambda item: item.get("generated_at", 0) or 0,
        reverse=True,
    )
    return records


@app.post("/api/guidelines/generate/{segment_id}")
async def generate_guideline_candidate(segment_id: int):
    reports = await load_road_reports()
    stats = build_segment_statistics(reports, segment_id)

    if stats["total_reports"] == 0:
        raise HTTPException(
            status_code=400,
            detail="해당 Segment에 저장된 도로 제보가 없습니다.",
        )

    lane_info = get_lane_info_by_segment(segment_id)
    if lane_info is None:
        raise HTTPException(
            status_code=404,
            detail="해당 Segment의 차선 정보를 찾을 수 없습니다.",
        )

    segment_context = {
        "lane": lane_info,
        "statistics": stats,
        "allowed_actions": sorted(ALLOWED_GUIDELINE_ACTIONS),
    }

    try:
        llm_output = await asyncio.to_thread(call_llm_sync, segment_context)
    except (RuntimeError, ValueError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=502, detail=str(error)) from error

    validation_errors = validate_generated_guideline(llm_output, lane_info)
    if validation_errors:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "LLM 지침 후보가 안전 검증을 통과하지 못했습니다.",
                "errors": validation_errors,
                "llm_output": llm_output,
            },
        )

    candidate_id = f"AI_GUIDE_{segment_id}_{int(time.time() * 1000)}"
    guideline = {
        "guideline_id": candidate_id,
        "segment_id": segment_id,
        "road_id": lane_info["road_id"],
        "lane_id": lane_info["lane_id"],
        "risk_level": llm_output["risk_level"],
        "reason": llm_output["reason"].strip(),
        "confidence": round(float(llm_output["confidence"]), 4),
        "directives": llm_output["directives"],
    }

    candidate_record = {
        "candidate_id": candidate_id,
        "status": "CANDIDATE",
        "generated_by": "GEMINI",
        "model": LLM_MODEL,
        "generated_at": time.time(),
        "source": {
            "lane": lane_info,
            "statistics": stats,
        },
        "guideline": guideline,
    }

    candidate_path = safe_guideline_file_path(CANDIDATE_DIR, candidate_id)
    save_json_file(candidate_path, candidate_record)

    return {"status": "success", "data": candidate_record}


@app.get("/api/guidelines/candidates")
async def get_guideline_candidates():
    return JSONResponse(content=list_guideline_records(CANDIDATE_DIR))


@app.get("/api/guidelines/approved")
async def get_approved_guidelines():
    return JSONResponse(content=list_guideline_records(APPROVED_DIR))


@app.post("/api/guidelines/candidates/{candidate_id}/approve")
async def approve_guideline_candidate(candidate_id: str):
    source_path = safe_guideline_file_path(CANDIDATE_DIR, candidate_id)
    if not os.path.isfile(source_path):
        raise HTTPException(status_code=404, detail="지침 후보를 찾을 수 없습니다.")

    record = load_json_file(source_path)
    record["status"] = "APPROVED"
    record["approved_at"] = time.time()

    destination_path = safe_guideline_file_path(APPROVED_DIR, candidate_id)
    save_json_file(destination_path, record)
    os.remove(source_path)

    await redis_client.publish(
        "live_telemetry",
        json.dumps(
            {"type": "guideline_status", "data": record},
            ensure_ascii=False,
        ),
    )

    return {"status": "success", "data": record}


@app.post("/api/guidelines/candidates/{candidate_id}/reject")
async def reject_guideline_candidate(candidate_id: str):
    source_path = safe_guideline_file_path(CANDIDATE_DIR, candidate_id)
    if not os.path.isfile(source_path):
        raise HTTPException(status_code=404, detail="지침 후보를 찾을 수 없습니다.")

    record = load_json_file(source_path)
    record["status"] = "REJECTED"
    record["rejected_at"] = time.time()

    destination_path = safe_guideline_file_path(REJECTED_DIR, candidate_id)
    save_json_file(destination_path, record)
    os.remove(source_path)

    await redis_client.publish(
        "live_telemetry",
        json.dumps(
            {"type": "guideline_status", "data": record},
            ensure_ascii=False,
        ),
    )

    return {"status": "success", "data": record}


chat_messages = []

@app.get("/api/chat")
async def get_chat_messages():
    return JSONResponse(content=chat_messages)

@app.post("/api/chat")
async def post_chat_message(msg: dict):
    new_msg = {
        "id": f"MSG_{len(chat_messages) + 1}",
        "user": msg.get("user", "익명 제보자"),
        "text": msg.get("text", ""),
        "segment_id": msg.get("segment_id", None),
        "timestamp": time.time()
    }
    chat_messages.append(new_msg)
    
    # 1. 채팅 메시지 브로드캐스트
    await redis_client.publish("live_telemetry", json.dumps({"type": "chat_message", "data": new_msg}))
    
    # 2. 특정 차선 지목 시 관제센터 이슈로 동시 접수
    if new_msg["segment_id"] is not None:
        alert_payload = {
            "type": "incident",
            "data": {
                "id": f"BOARD_INC_{new_msg['id']}",
                "type": "USER_REPORT",
                "segment_id": new_msg["segment_id"],
                "description": new_msg["text"]
            }
        }
        await redis_client.publish("live_telemetry", json.dumps(alert_payload))
        
    return {"status": "success", "data": new_msg}


# ==========================================
# 4. React Frontend 정적 파일 제공
# ==========================================
# frontend에서 `npm run build`를 실행하면 생성되는 dist를
# FastAPI가 직접 제공합니다.
#
# 데스크톱:
#   http://<노트북주소>:8080/
#
# 모바일 WebView 지도 전용:
#   http://<노트북주소>:8080/?embed=map
#
FRONTEND_DIST = os.path.join(BASE_DIR, "frontend", "dist")
FRONTEND_ASSETS = os.path.join(FRONTEND_DIST, "assets")

if os.path.isdir(FRONTEND_ASSETS):
    app.mount(
        "/assets",
        StaticFiles(directory=FRONTEND_ASSETS),
        name="frontend-assets",
    )

@app.get("/")
async def frontend_index():
    index_path = os.path.join(FRONTEND_DIST, "index.html")
    if not os.path.isfile(index_path):
        raise HTTPException(
            status_code=503,
            detail=(
                "React build가 없습니다. "
                "~/workspace/cits_dashboard/frontend 에서 "
                "`npm run build`를 실행하세요."
            ),
        )
    return FileResponse(index_path)

@app.get("/{full_path:path}")
async def frontend_spa_fallback(full_path: str):
    # 정의되지 않은 API 경로를 React index.html로 보내지 않음
    if full_path.startswith("api/") or full_path.startswith("ws/"):
        raise HTTPException(status_code=404, detail="Not Found")

    requested_path = os.path.join(FRONTEND_DIST, full_path)

    if os.path.isfile(requested_path):
        return FileResponse(requested_path)

    index_path = os.path.join(FRONTEND_DIST, "index.html")
    if not os.path.isfile(index_path):
        raise HTTPException(
            status_code=503,
            detail="React build가 없습니다. `npm run build`를 실행하세요.",
        )

    return FileResponse(index_path)

# ==========================================
# ★ 4. 호스트 외부 개방을 위한 서버 실행 설정 (문제 해결의 핵심!)
# ==========================================
if __name__ == "__main__":
    import uvicorn
    # host="0.0.0.0" 으로 설정하여 스마트폰 등 외부 기기의 접속을 허용합니다.
    uvicorn.run("main:app", host="0.0.0.0", port=8080, reload=True)
