import carla
import time
import sys

def main():
    try:
        # 1. CARLA 서버 연결
        client = carla.Client('localhost', 2000)
        client.set_timeout(10.0)
        world = client.get_world()
        spectator = world.get_spectator()

        print("🚁 드론(관전자) 위치 추적을 시작합니다. (종료: Ctrl+C)")
        print("CARLA 창을 클릭하고 W,A,S,D로 맵을 날아다녀 보세요!\n")

        # 2. 0.1초마다 관전자 카메라의 위치를 가져와서 덮어쓰기 출력
        while True:
            loc = spectator.get_transform().location
            # \r 을 사용해 줄바꿈 없이 제자리에서 숫자만 업데이트되도록 합니다.
            sys.stdout.write(f"\r📍 현재 카메라 좌표 -> X: {loc.x:07.2f} | Y: {loc.y:07.2f} | Z: {loc.z:07.2f}")
            sys.stdout.flush()
            time.sleep(0.1)

    except KeyboardInterrupt:
        print("\n\n🛑 좌표 추적을 종료합니다.")

if __name__ == '__main__':
    main()
