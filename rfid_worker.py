"""RFID 태그를 읽어 아이템 획득/랩 계산을 담당하는 스레드."""

from __future__ import annotations

import threading
from time import sleep, time

import app_state
import config
from hardware import HardwareController
from items import ItemManager

try:
    from mfrc522 import SimpleMFRC522
except Exception as exc:
    SimpleMFRC522 = None  # type: ignore
    print(f"[rfid] 리더 라이브러리 임포트 실패: {exc}")


class RFIDThread(threading.Thread):
    def __init__(self, item_manager: ItemManager, hw: HardwareController, publisher, pub_topic: str):
        super().__init__()
        self.item_manager = item_manager
        self.hw = hw
        self.publisher = publisher
        self.pub_topic = pub_topic
        self.reader = self._init_reader()
        self.lap_tag_cooldown = 5

    def _init_reader(self):
        if not SimpleMFRC522:
            return None
        try:
            return SimpleMFRC522()
        except Exception as exc:
            print(f"[rfid] RFID 리더 초기화 실패: {exc}")
            return None

    def reactivate_tag(self, tag):
        app_state.state.inactive_tags.discard(tag)
        print(f"태그 {tag} 재활성화")

    def _handle_item_tag(self, tag_id: int) -> None:
        item = self.item_manager.random_item()
        gained = self.item_manager.add_item(item)
        if gained:
            app_state.state.inactive_tags.add(tag_id)
            threading.Timer(3.0, self.reactivate_tag, args=[tag_id]).start()
            if self.publisher:
                self.publisher(f"TAG_INACTIVE:{tag_id}")
            print(f"Inventory: {app_state.state.my_items}")
        sleep(1)

    def _handle_lap_tag(self, tag_id: int, last_lap_tag_time: float) -> float:
        current_event_time = time()
        if current_event_time - last_lap_tag_time <= self.lap_tag_cooldown:
            print(f"쿨타임 내 랩 태그 감지 무시 (태그 ID: {tag_id})")
            return last_lap_tag_time
        app_state.state.lap_current += 1
        print(f"{app_state.state.lap_current}/{app_state.state.lap_total} 랩 돌파 (태그 ID: {tag_id})")
        self.hw.sound_lap()
        app_state.update_ui_laps()
        app_state.state.inactive_tags.add(tag_id)
        threading.Timer(self.lap_tag_cooldown, self.reactivate_tag, args=[tag_id]).start()
        if app_state.state.lap_current == app_state.state.lap_total:
            app_state.touch_ai_event()
            if app_state.main_app_instance:
                app_state.main_app_instance.trigger_ai_event("final_lap")
        return current_event_time

    def run(self) -> None:
        if not self.reader:
            print("RFID 리더를 사용할 수 없습니다. 스레드를 종료합니다.")
            return
        last_lap_tag_time = 0.0
        while True:
            if app_state.state.game_finished:
                print("게임 종료. RFID 스레드 종료")
                break
            try:
                tag = self.reader.read()[0]
                if tag in app_state.state.inactive_tags:
                    continue
                if tag in config.ITEM_TAG_IDS:
                    self._handle_item_tag(tag)
                    continue
                if app_state.state.lap_current < app_state.state.lap_total:
                    last_lap_tag_time = self._handle_lap_tag(tag, last_lap_tag_time)
                elif app_state.state.lap_current == app_state.state.lap_total:
                    app_state.state.game_finished = True
                    app_state.state.player_won = True
                    print(f"게임 종료! 모든 랩 완료 (태그 ID: {tag})")
                    self.hw.motor_stop()
                    app_state.update_ui_laps()
                    if app_state.main_app_instance:
                        app_state.main_app_instance.trigger_ai_event("game_finished_winner")
                        if self.publisher:
                            self.publisher(f"GAME_FINISHED:{self.pub_topic}")
                        if hasattr(app_state.main_app_instance, "camera_thread"):
                            app_state.main_app_instance.camera_thread.stop_and_show_message.emit("WIN!!")
                sleep(0.5)
            except Exception as exc:
                msg = str(exc)
                if "read() takes 1 positional argument but 2 were given" in msg or "No Card Tagged" in msg or "list index out of range" in msg:
                    pass
                else:
                    print(f"RFID 읽기 오류: {exc}")
                sleep(0.2)
