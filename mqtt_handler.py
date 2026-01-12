"""MQTT 연결과 메시지 처리."""

from __future__ import annotations

import os
import app_state
import config
import paho.mqtt.client as mqtt

from items import ItemManager
from hardware import HardwareController


class MQTTHandler:
    def __init__(self, topics: config.MqttTopics, item_manager: ItemManager, hw: HardwareController):
        self.topics = topics
        self.item_manager = item_manager
        self.hw = hw
        self.client = mqtt.Client(client_id=f"{topics.client_id_base}_{os.getpid()}")
        self.client.on_message = self.on_message

    def start(self) -> None:
        try:
            self.client.connect(self.topics.broker_address, config.MQTT_PORT, 60)
            self.client.subscribe(self.topics.sub_topic)
            self.client.loop_start()
            print(f"MQTT 연결 성공: {self.topics.broker_address}")
        except Exception as exc:
            print(f"MQTT 연결 실패: {exc}")

    def stop(self) -> None:
        try:
            self.client.loop_stop()
            self.client.disconnect()
        except Exception:
            pass

    def publish(self, message: str) -> None:
        try:
            self.client.publish(self.topics.pub_topic, message)
        except Exception as exc:
            print(f"MQTT publish 실패({message}): {exc}")

    # --- 콜백 ---
    def on_message(self, client, userdata, msg) -> None:
        payload = msg.payload.decode()
        print(f"MQTT 수신 ({msg.topic}): {payload}")
        try:
            parts = payload.split(":", 1)
            msg_type = parts[0]
            msg_data = parts[1] if len(parts) > 1 else ""
            if msg_type == "TAG_INACTIVE":
                try:
                    tag_id_from_opponent = int(msg_data)
                    print(f"상대가 태그 {tag_id_from_opponent}를 비활성화 상태로 공유")
                except ValueError:
                    print(f"잘못된 TAG_INACTIVE 메시지: {payload}")
            elif msg_type == "ITEM_ATTACK":
                self.item_manager.apply_effect(msg_data)
                print(f"상대방 아이템 공격 '{msg_data}' 적용")
            elif msg_type == "GAME_FINISHED":
                self._handle_finish(msg_data)
            else:
                print(f"알 수 없는 MQTT 메시지: {payload}")
        except Exception as exc:
            print(f"MQTT 메시지 처리 오류: {exc}")

    def _handle_finish(self, winner_player_id: str) -> None:
        if app_state.state.game_finished:
            return
        app_state.state.game_finished = True
        app_state.state.lap_current = app_state.state.lap_total
        app_state.state.player_won = winner_player_id == self.topics.pub_topic
        finish_message_display = "WIN!!" if app_state.state.player_won else "GAME OVER!!"
        print(
            f"게임 종료 수신 - 우승자: {winner_player_id}, "
            f"결과: {'승리' if app_state.state.player_won else '패배'}"
        )
        self.hw.motor_stop()
        app_state.update_ui_laps()
        if app_state.main_app_instance:
            app_state.main_app_instance.trigger_ai_event("game_finished_for_other_player")
            if hasattr(app_state.main_app_instance, "camera_thread"):
                app_state.main_app_instance.camera_thread.stop_and_show_message.emit(finish_message_display)
