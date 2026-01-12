"""
기본 설정 값과 상수들을 모아둔 모듈입니다.
하드웨어 주소나 MQTT 토픽, 레이스 규칙(랩 수 등)을 한 곳에서 관리합니다.
필요에 따라 환경변수로 값을 덮어쓸 수 있습니다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

# 플레이어 번호(1 또는 2). 환경변수 RC_PLAYER로 재정의 가능.
PLAYER = int(os.getenv("RC_PLAYER", "1"))

# MQTT 설정
BROKER_ADDRESS = os.getenv("RC_MQTT_BROKER", "70.12.224.225")
MQTT_PORT = 1883

# 속도 및 서보 기본값
DEFAULT_BASE_SPEED = 150
MIN_SPEED = 30
MAX_SPEED = 250
SERVO_CENTER = 345
SERVO_ADDR = 0x6F
MOTOR_ADDR = 0x6F
DEADZONE = 2

# 레이스 설정
LAP_TOTAL = 2

# RFID 태그 ID 목록 (아이템/랩 트리거)
ITEM_TAG_IDS = [565641956767, 151441703875, 978277440221, 1046707897315, 561115582065]

# 아이템 정보
ITEM_NAMES = ["Boost!", "Banana", "FREEZE!", "Reverse!", "Screen Attack!"]
IMAGE_MAPPING = {
    "Boost!": "images/boost.png",
    "Banana": "images/banana.png",
    "FREEZE!": "images/freeze.png",
    "Reverse!": "images/reverse.png",
    "Screen Attack!": "images/screen_attack.png",
    "empty": "images/empty_slot.png",
}


@dataclass(frozen=True)
class MqttTopics:
    broker_address: str
    pub_topic: str
    sub_topic: str
    client_id_base: str


def mqtt_topics(player: int = PLAYER) -> MqttTopics:
    """플레이어 번호에 따라 퍼블리시/서브스크라이브 토픽을 결정합니다."""
    if player == 1:
        return MqttTopics(BROKER_ADDRESS, "player1", "player2", "RC_Car_Player1")
    if player == 2:
        return MqttTopics(BROKER_ADDRESS, "player2", "player1", "RC_Car_Player2")
    # 기본값
    return MqttTopics("localhost", "player1", "player2", "RC_Car_Player_Default")

