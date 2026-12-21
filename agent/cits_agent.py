import carla
import asyncio
import websockets
import json
import time
import math
import sys
import os
import networkx as nx

# CARLA PythonAPI 경로 설정
sys.path.append(os.path.join(os.environ.get('CARLA_ROOT', os.path.expanduser('~/carla')), 'PythonAPI', 'carla'))

from agents.navigation.behavior_agent import BehaviorAgent
from agents.navigation.global_route_planner import GlobalRoutePlanner


is_emergency = False


async def execute_emergency_stop(vehicle):
    global is_emergency
    is_emergency = True

    print(f"\n🚨 [긴급 개입] {vehicle.id}번 차량 제어권 환수 및 급제동 시작!")

    vehicle.set_autopilot(False)
    control = carla.VehicleControl(
        throttle=0.0,
        steer=0.0,
        brake=1.0,
        hand_brake=True,
    )
    vehicle.apply_control(control)

    await asyncio.sleep(5.0)

    print("✅ [제어 복귀] 긴급 정지 해제, 에이전트 주행 복귀")
    is_emergency = False


def get_driving_waypoint(carla_map, location):
    """주어진 위치를 가장 가까운 Driving lane waypoint로 투영한다."""
    return carla_map.get_waypoint(
        location,
        project_to_road=True,
        lane_type=carla.LaneType.Driving,
    )


async def send_current_route(websocket, vehicle, agent):
    """현재 BehaviorAgent의 남은 경로를 관제 대시보드로 전송한다."""
    route_plan = agent.get_local_planner().get_plan()
    path_xy = [
        [
            wp[0].transform.location.x,
            wp[0].transform.location.y,
        ]
        for wp in route_plan
    ]

    await websocket.send(
        json.dumps(
            {
                "msg_type": "route",
                "vehicle_id": f"CARLA_{vehicle.id}",
                "path_xy": path_xy,
            }
        )
    )


def collect_edges_for_blocked_roads(planner, blocked_road_ids):
    """
    GlobalRoutePlanner 그래프에서 차단 road_id에 속하는 edge를 모은다.

    LANEFOLLOW edge뿐 아니라 해당 도로로 들어가는 lane-change edge도 함께
    제거하도록 entry/exit/change waypoint 및 path를 검사한다.
    """
    blocked_road_ids = set(blocked_road_ids)
    edges_to_remove = set()

    # 1) planner가 가지고 있는 road -> section -> lane -> edge 매핑 활용
    for road_id in blocked_road_ids:
        road_sections = planner._road_id_to_edge.get(road_id, {})
        for lane_map in road_sections.values():
            for edge in lane_map.values():
                if edge is not None and len(edge) == 2:
                    edges_to_remove.add((edge[0], edge[1]))

    # 2) lane-change edge까지 포함하도록 graph 속성을 추가 확인
    for node_from, node_to, edge_data in list(planner._graph.edges(data=True)):
        edge_road_ids = set()

        for key in ("entry_waypoint", "exit_waypoint", "change_waypoint"):
            waypoint = edge_data.get(key)
            if waypoint is not None:
                edge_road_ids.add(waypoint.road_id)

        for waypoint in edge_data.get("path", []):
            edge_road_ids.add(waypoint.road_id)

        if edge_road_ids.intersection(blocked_road_ids):
            edges_to_remove.add((node_from, node_to))

    return edges_to_remove


def plan_route_avoiding_roads(
    carla_map,
    start_location,
    destination,
    blocked_road_ids,
    sampling_resolution=2.0,
):
    """
    blocked_road_ids에 포함된 road의 모든 차선을 GlobalRoutePlanner 그래프에서
    제거한 뒤 현재 위치 -> 목적지 경로를 다시 계산한다.

    성공 시 [(Waypoint, RoadOption), ...]를 반환하고 실패 시 None을 반환한다.
    """
    blocked_road_ids = set(blocked_road_ids)

    start_wp = get_driving_waypoint(carla_map, start_location)
    destination_wp = get_driving_waypoint(carla_map, destination)

    if start_wp is None or destination_wp is None:
        print("❌ [경로 재탐색 실패] 시작점 또는 목적지를 주행 차선에 투영할 수 없습니다.")
        return None

    # 차량이 이미 폐쇄된 road 위에 있으면 그 road를 그래프에서 완전히 제거할 경우
    # 시작 edge 자체가 사라진다. 이 상황에서는 무리하게 재탐색하지 않는다.
    if start_wp.road_id in blocked_road_ids:
        print(
            f"⚠️ [경로 재탐색 보류] 현재 차량이 차단된 Road {start_wp.road_id} 위에 있습니다."
        )
        return None

    if destination_wp.road_id in blocked_road_ids:
        print(
            f"❌ [경로 재탐색 실패] 목적지가 차단된 Road {destination_wp.road_id} 위에 있습니다."
        )
        return None

    planner = GlobalRoutePlanner(
        carla_map,
        sampling_resolution,
    )

    edges_to_remove = collect_edges_for_blocked_roads(
        planner,
        blocked_road_ids,
    )

    for node_from, node_to in edges_to_remove:
        if planner._graph.has_edge(node_from, node_to):
            planner._graph.remove_edge(node_from, node_to)

    if blocked_road_ids:
        print(
            f"🚧 [도로 폐쇄 적용] Roads={sorted(blocked_road_ids)} | "
            f"제거 Graph Edge={len(edges_to_remove)}"
        )

    try:
        route_trace = planner.trace_route(
            start_location,
            destination_wp.transform.location,
        )
    except (nx.NetworkXNoPath, nx.NodeNotFound, KeyError, TypeError) as error:
        print(f"❌ [경로 재탐색 실패] {error}")
        return None
    except Exception as error:
        print(f"❌ [GlobalRoutePlanner 오류] {error}")
        return None

    if not route_trace:
        print("❌ [경로 재탐색 실패] 대체 경로가 없습니다.")
        return None

    # 방어적 검증: 결과 경로에 차단 road가 섞여 있으면 사용하지 않는다.
    used_blocked_roads = {
        waypoint.road_id
        for waypoint, _ in route_trace
        if waypoint.road_id in blocked_road_ids
    }

    if used_blocked_roads:
        print(
            f"❌ [경로 검증 실패] 재탐색 경로가 차단 Road를 포함합니다: "
            f"{sorted(used_blocked_roads)}"
        )
        return None

    return route_trace


def apply_route(agent, route_trace):
    """계산한 전역 경로를 BehaviorAgent의 LocalPlanner에 주입한다."""
    agent.set_global_plan(
        route_trace,
        stop_waypoint_creation=True,
        clean_queue=True,
    )


def replan_to_current_destination(vehicle, agent, carla_map, navigation_state):
    """현재 차량 위치에서 현재 목적지까지 차단 도로를 제외하고 재탐색한다."""
    destination = navigation_state.get("current_destination")

    if destination is None:
        print("❌ [경로 재탐색 실패] 현재 목적지가 설정되어 있지 않습니다.")
        return None

    return plan_route_avoiding_roads(
        carla_map=carla_map,
        start_location=vehicle.get_location(),
        destination=destination,
        blocked_road_ids=navigation_state["blocked_road_ids"],
        sampling_resolution=2.0,
    )


async def handle_road_blocked(
    websocket,
    vehicle,
    agent,
    carla_map,
    navigation_state,
    data,
):
    location = data.get("location")

    if not location:
        print("⚠️ [도로 차단 오류] 위치 정보가 없습니다.")
        return

    try:
        obstacle_location = carla.Location(
            x=float(location["x"]),
            y=float(location["y"]),
            z=float(location.get("z", vehicle.get_location().z)),
        )
    except (KeyError, TypeError, ValueError):
        print("⚠️ [도로 차단 오류] 잘못된 좌표 정보입니다.")
        return

    obstacle_wp = get_driving_waypoint(carla_map, obstacle_location)

    if obstacle_wp is None:
        print("⚠️ [도로 차단 오류] 해당 위치에서 주행 도로를 찾을 수 없습니다.")
        return

    blocked_road_id = obstacle_wp.road_id
    navigation_state["blocked_road_ids"].add(blocked_road_id)

    print(
        f"\n🚫 [도로 사용 불가] Road {blocked_road_id} 전체를 차단합니다. "
        f"Blocked={sorted(navigation_state['blocked_road_ids'])}"
    )

    new_route = replan_to_current_destination(
        vehicle,
        agent,
        carla_map,
        navigation_state,
    )

    if new_route is None:
        navigation_state["route_available"] = False
        print(
            "🛑 [대체 경로 없음] 차단 도로를 사용하지 않기 위해 차량을 정지 상태로 유지합니다."
        )
        return

    apply_route(agent, new_route)
    navigation_state["route_available"] = True

    await send_current_route(
        websocket,
        vehicle,
        agent,
    )

    print(
        f"✅ [경로 재탐색 완료] Road {blocked_road_id} 제외 | "
        f"새 경로 waypoint={len(new_route)}"
    )


async def handle_road_restored(
    websocket,
    vehicle,
    agent,
    carla_map,
    navigation_state,
    data,
):
    location = data.get("location")

    if not location:
        print("⚠️ [도로 복구 오류] 위치 정보가 없습니다.")
        return

    try:
        restored_location = carla.Location(
            x=float(location["x"]),
            y=float(location["y"]),
            z=float(location.get("z", vehicle.get_location().z)),
        )
    except (KeyError, TypeError, ValueError):
        print("⚠️ [도로 복구 오류] 잘못된 좌표 정보입니다.")
        return

    restored_wp = get_driving_waypoint(carla_map, restored_location)

    if restored_wp is None:
        print("⚠️ [도로 복구 오류] 해당 위치에서 주행 도로를 찾을 수 없습니다.")
        return

    restored_road_id = restored_wp.road_id
    was_blocked = restored_road_id in navigation_state["blocked_road_ids"]
    navigation_state["blocked_road_ids"].discard(restored_road_id)

    print(
        f"\n✅ [도로 복구] Road {restored_road_id} 사용 가능 | "
        f"남은 차단 Roads={sorted(navigation_state['blocked_road_ids'])}"
    )

    if not was_blocked:
        print("ℹ️ 해당 Road는 에이전트 차단 목록에 이미 존재하지 않았습니다.")

    new_route = replan_to_current_destination(
        vehicle,
        agent,
        carla_map,
        navigation_state,
    )

    if new_route is None:
        navigation_state["route_available"] = False
        print("⚠️ [복구 후 재탐색 실패] 현재 위치에서 목적지까지 경로를 찾지 못했습니다.")
        return

    apply_route(agent, new_route)
    navigation_state["route_available"] = True

    await send_current_route(
        websocket,
        vehicle,
        agent,
    )

    print(
        f"🔄 [경로 복구 완료] 복구된 Road {restored_road_id}를 다시 사용할 수 있는 "
        f"전체 도로망으로 경로를 계산했습니다."
    )


async def handle_set_destination(
    websocket,
    vehicle,
    agent,
    carla_map,
    navigation_state,
    data,
):
    location = data.get("location")

    if not location:
        print("⚠️ [목적지 변경 오류] 위치 정보가 없습니다.")
        return

    try:
        requested_location = carla.Location(
            x=float(location["x"]),
            y=float(location["y"]),
            z=float(location.get("z", vehicle.get_location().z)),
        )
    except (KeyError, TypeError, ValueError):
        print("⚠️ [목적지 변경 오류] 잘못된 좌표 정보입니다.")
        return

    destination_wp = get_driving_waypoint(
        carla_map,
        requested_location,
    )

    if destination_wp is None:
        print("⚠️ [목적지 변경 오류] 선택 위치를 주행 가능한 차선에 투영할 수 없습니다.")
        return

    if destination_wp.road_id in navigation_state["blocked_road_ids"]:
        print(
            f"❌ [목적지 변경 거부] 선택한 목적지가 차단된 Road "
            f"{destination_wp.road_id} 위에 있습니다."
        )
        return

    candidate_destination = destination_wp.transform.location

    new_route = plan_route_avoiding_roads(
        carla_map=carla_map,
        start_location=vehicle.get_location(),
        destination=candidate_destination,
        blocked_road_ids=navigation_state["blocked_road_ids"],
        sampling_resolution=2.0,
    )

    if new_route is None:
        print("❌ [목적지 변경 실패] 현재 차단 상태에서 선택한 목적지까지 갈 수 없습니다.")
        return

    navigation_state["current_destination"] = candidate_destination
    navigation_state["current_destination_segment"] = data.get("segment_id")
    navigation_state["route_available"] = True

    apply_route(agent, new_route)

    await send_current_route(
        websocket,
        vehicle,
        agent,
    )

    print(
        f"\n🎯 [목적지 변경 완료] Segment={data.get('segment_id')} "
        f"Road={destination_wp.road_id} "
        f"X={candidate_destination.x:.1f}, Y={candidate_destination.y:.1f}"
    )


async def listen_for_commands(
    websocket,
    vehicle,
    agent,
    carla_map,
    navigation_state,
):
    try:
        async for message in websocket:
            try:
                data = json.loads(message)

                # 특정 vehicle_id가 지정된 명령은 대상 차량만 처리한다.
                target_vehicle_id = data.get("vehicle_id")
                if (
                    target_vehicle_id
                    and target_vehicle_id != f"CARLA_{vehicle.id}"
                ):
                    continue

                command = data.get("command")

                if command == "EMERGENCY_STOP":
                    if not is_emergency:
                        asyncio.create_task(
                            execute_emergency_stop(vehicle)
                        )

                elif command == "OBSTACLE_DETECTED":
                    await handle_road_blocked(
                        websocket,
                        vehicle,
                        agent,
                        carla_map,
                        navigation_state,
                        data,
                    )

                elif command == "ROAD_RESTORED":
                    await handle_road_restored(
                        websocket,
                        vehicle,
                        agent,
                        carla_map,
                        navigation_state,
                        data,
                    )

                elif command == "SET_DESTINATION":
                    await handle_set_destination(
                        websocket,
                        vehicle,
                        agent,
                        carla_map,
                        navigation_state,
                        data,
                    )

            except Exception as error:
                # 잘못된 단일 메시지가 전체 수신 루프를 종료하지 않도록 한다.
                print(f"⚠️ [명령 처리 오류] {error}")

    except Exception as error:
        print(f"명령 수신 대기 중 오류: {error}")


async def stream_real_carla_telemetry():
    uri = "ws://localhost:8080/ws/sensor"

    print("🔌 CARLA 시뮬레이터 연결 중...")

    try:
        client = carla.Client('localhost', 2000)
        client.set_timeout(5.0)
        world = client.get_world()
        carla_map = world.get_map()

        settings = world.get_settings()
        settings.fixed_delta_seconds = 0.05
        world.apply_settings(settings)
    except RuntimeError as error:
        print(f"❌ CARLA 서버 오류: {error}")
        return

    print("⏳ 차량 스폰 대기 중...")

    while True:
        vehicles = world.get_actors().filter('vehicle.*')
        if vehicles:
            break
        await asyncio.sleep(1.0)

    my_vehicle = vehicles[0]
    print(f"🚗 타겟 차량 확보! (ID: {my_vehicle.id})")

    # ==========================================
    # 시작지점 및 초기 도착지점 고정 로직
    # ==========================================
    start_loc = carla.Location(
        x=-340.0,
        y=243.0,
        z=0.0,
    )
    start_wp = get_driving_waypoint(
        carla_map,
        start_loc,
    )

    dest_loc = carla.Location(
        x=672.0,
        y=120.0,
        z=0.0,
    )
    dest_wp = get_driving_waypoint(
        carla_map,
        dest_loc,
    )

    if start_wp is None or dest_wp is None:
        print("❌ 시작점 또는 도착지점을 CARLA 도로에 투영하지 못했습니다.")
        return

    spawn_transform = start_wp.transform
    spawn_transform.location.z += 1.0
    my_vehicle.set_transform(spawn_transform)

    my_vehicle.set_target_velocity(
        carla.Vector3D(0, 0, 0)
    )
    my_vehicle.set_target_angular_velocity(
        carla.Vector3D(0, 0, 0)
    )

    agent = BehaviorAgent(
        my_vehicle,
        behavior='cautious',
    )

    navigation_state = {
        # 관리자가 목적지를 변경하면 이 값이 새 목적지로 갱신된다.
        "current_destination": dest_wp.transform.location,
        "current_destination_segment": None,

        # 관리자 패널에서 BLOCKED 처리한 road_id가 누적된다.
        "blocked_road_ids": set(),

        # 대체 경로가 존재하지 않을 때 차량이 기존 차단 경로를 그대로 타지 않도록 사용한다.
        "route_available": True,
    }

    agent.set_destination(
        navigation_state["current_destination"]
    )

    print("📍 초기 경로 설정 완료:")
    print(
        f"   - 시작: X:{start_wp.transform.location.x:.1f}, "
        f"Y:{start_wp.transform.location.y:.1f}"
    )
    print(
        f"   - 도착: X:{dest_wp.transform.location.x:.1f}, "
        f"Y:{dest_wp.transform.location.y:.1f}"
    )

    print("📡 FastAPI 웹소켓 통신 시작...")

    async with websockets.connect(uri) as websocket:
        asyncio.create_task(
            listen_for_commands(
                websocket,
                my_vehicle,
                agent,
                carla_map,
                navigation_state,
            )
        )

        await send_current_route(
            websocket,
            my_vehicle,
            agent,
        )

        while True:
            try:
                if navigation_state["route_available"] and agent.done():
                    print("\n🏁 현재 목적지 도착!")
                    break

                if not is_emergency:
                    if navigation_state["route_available"]:
                        control = agent.run_step()

                        # 기존 코드의 조향 안정화 보정 유지
                        control.steer = control.steer * 0.7

                        velocity = my_vehicle.get_velocity()
                        speed = 3.6 * math.sqrt(
                            velocity.x ** 2
                            + velocity.y ** 2
                        )

                        speed_factor = 1.0 / (
                            1.0 + abs(speed) / 50.0
                        )
                        control.steer = control.steer * speed_factor

                        my_vehicle.apply_control(control)
                    else:
                        # 차단 도로를 제외한 대체 경로가 없으면 기존 경로로 진입하지 않고 정지.
                        stop_control = carla.VehicleControl(
                            throttle=0.0,
                            steer=0.0,
                            brake=1.0,
                            hand_brake=False,
                        )
                        my_vehicle.apply_control(stop_control)

                transform = my_vehicle.get_transform()
                velocity = my_vehicle.get_velocity()
                current_speed = 3.6 * math.sqrt(
                    velocity.x ** 2
                    + velocity.y ** 2
                )

                payload = {
                    "msg_type": "telemetry",
                    "vehicle_id": f"CARLA_{my_vehicle.id}",
                    "location": {
                        "x": round(transform.location.x, 3),
                        "y": round(transform.location.y, 3),
                    },
                    "speed": round(current_speed, 2),
                    "timestamp": time.time(),
                }

                await websocket.send(
                    json.dumps(payload)
                )

                blocked_text = sorted(
                    navigation_state["blocked_road_ids"]
                )

                route_status = (
                    "경로 정상"
                    if navigation_state["route_available"]
                    else "대체 경로 없음-정지"
                )

                print(
                    f"\r[주행 중] 속도: {payload['speed']:05.2f}km/h "
                    f"| {route_status} "
                    f"| 차단 Road: {blocked_text} "
                    f"| 긴급상황: {is_emergency}",
                    end="",
                )

                await asyncio.sleep(0.05)

            except Exception as error:
                print(f"\n⚠️ 통신 오류: {error}")
                break


if __name__ == '__main__':
    asyncio.run(
        stream_real_carla_telemetry()
    )
