"""PySide 메인 윈도우 및 앱 조립."""

from __future__ import annotations

import json
import threading
from time import time

from PySide2.QtCore import QTimer, Qt
from PySide2.QtWidgets import QMainWindow
from PySide2.QtGui import QPixmap

import app_state
import config
import controls
from ai_worker import OpenAIWorker
from camera_worker import CameraThread
from gamepad_controller import GamepadController
from hardware import HardwareController
from items import ItemManager
from mqtt_handler import MQTTHandler
from rfid_worker import RFIDThread
from ui_form import Ui_MainWindow


class MainApp(QMainWindow, Ui_MainWindow):
    def __init__(self):
        super().__init__()
        self.setupUi(self)
        app_state.set_main_app(self)

        # 구성 요소
        self.hw = HardwareController(app_state.state)
        self.item_manager = ItemManager(self.hw)
        self.topics = config.mqtt_topics(config.PLAYER)
        self.mqtt_handler = MQTTHandler(self.topics, self.item_manager, self.hw)
        self.ai_worker = OpenAIWorker()

        # 상태
        self.openai_is_processing = False
        self.last_event_time = time()
        self.last_api_call_time = 0

        # 타이머/스레드
        self.ai_worker.responseReady.connect(self.update_openai_label)
        self.ai_event_timer = QTimer(self)
        self.ai_event_timer.timeout.connect(self.check_ai_events)
        self.ai_event_timer.start(10000)
        self.ai_periodic_timer = QTimer(self)
        self.ai_periodic_timer.timeout.connect(self.periodic_ai_check)
        self.ai_periodic_timer.start(20000)

        self.camera_thread = CameraThread(self)
        self.camera_thread.updateSignal.connect(self.update_camera)
        self.camera_thread.stop_and_show_message.connect(self.camera_thread.stop_camera_and_set_message)
        self.rfid_thread = RFIDThread(self.item_manager, self.hw, self.mqtt_handler.publish, self.topics.pub_topic)
        self.gamepad_controller = GamepadController(self.hw, self.item_manager, self.mqtt_handler.publish)

        # UI 초기화
        self._init_ui_fonts()
        self.update_item_display()
        self.update_speed_display()
        self.update_lap_display()
        self.speed_timer = QTimer(self)
        self.speed_timer.timeout.connect(self.update_speed_display)
        self.speed_timer.start(200)

        self.start_all_threads()

    def _init_ui_fonts(self) -> None:
        speed_font = self.speed_output.font()
        speed_font.setPointSize(22)
        self.speed_output.setFont(speed_font)
        self.speed_output.setStyleSheet("color: red;")
        laps_font = self.laps.font()
        laps_font.setPointSize(20)
        laps_font.setBold(True)
        self.laps.setFont(laps_font)
        self.laps.setStyleSheet("color: green;")

    def start_all_threads(self) -> None:
        self.mqtt_handler.start()
        self.camera_thread.start()
        self.rfid_thread.start()
        self.gamepad_controller.start()
        print("모든 백그라운드 스레드 시작")

    # --- UI 업데이트 ---
    def update_camera(self, pixmap):
        scaled_pixmap = pixmap.scaled(
            self.cam_output.size(), aspectMode=Qt.KeepAspectRatio, transformMode=Qt.SmoothTransformation
        )
        self.cam_output.setPixmap(scaled_pixmap)

    def update_speed_display(self):
        self.speed_output.setText(f"{app_state.state.cur_speed} km/h")

    def update_lap_display(self):
        if app_state.state.game_finished and app_state.state.lap_current >= app_state.state.lap_total:
            self.laps.setText("")
        else:
            self.laps.setText(f"{app_state.state.lap_current}/{app_state.state.lap_total} 랩")

    def update_item_display(self):
        import os

        script_dir = os.path.dirname(os.path.abspath(__file__))
        item1_name = app_state.state.my_items[0]
        image_path1 = config.IMAGE_MAPPING.get(item1_name, config.IMAGE_MAPPING["empty"])
        full_path1 = os.path.join(script_dir, image_path1)
        try:
            pixmap1 = self._load_pixmap(full_path1, item1_name, self.item_1.size())
            self.item_1.setPixmap(pixmap1)
        except Exception as exc:
            print(f"아이템1 이미지 로드 실패: {exc}")
            self.item_1.setText(item1_name if item1_name != "empty" else "빈 슬롯")

        item2_name = app_state.state.my_items[1]
        image_path2 = config.IMAGE_MAPPING.get(item2_name, config.IMAGE_MAPPING["empty"])
        full_path2 = os.path.join(script_dir, image_path2)
        try:
            pixmap2 = self._load_pixmap(full_path2, item2_name, self.item_2.size())
            self.item_2.setPixmap(pixmap2)
        except Exception as exc:
            print(f"아이템2 이미지 로드 실패: {exc}")
            self.item_2.setText(item2_name if item2_name != "empty" else "빈 슬롯")

    def _load_pixmap(self, path, fallback_name, target_size):
        pixmap = QPixmap(path)
        if pixmap.isNull():
            raise ValueError(f"Pixmap is null: {path}")
        return pixmap.scaled(target_size, aspectMode=Qt.KeepAspectRatio, transformMode=Qt.SmoothTransformation)

    # --- AI 호출 ---
    def create_racing_data(self, event_type):
        return {
            "current_speed": app_state.state.cur_speed,
            "base_speed": app_state.state.base_speed,
            "boost_active": app_state.state.boost_active,
            "under_attack": app_state.state.under_attack,
            "lap_current": app_state.state.lap_current,
            "lap_total": app_state.state.lap_total,
            "event_type": event_type,
            "game_finished": app_state.state.game_finished,
            "player_won": app_state.state.player_won,
        }

    def create_prompt(self, event_type):
        racing_data = self.create_racing_data(event_type)
        game_result_message = ""
        if event_type == "game_finished_winner":
            game_result_message = " (WIN!!)"
        elif event_type == "game_finished_loser":
            game_result_message = " (GAME OVER!!)"
        elif event_type == "game_finished_for_other_player":
            game_result_message = " (상대가 경기를 마쳤습니다.)"
        if event_type == "boost_used":
            return f"상황 업데이트: 부스트 사용! 속도 {racing_data['current_speed']}km/h. 데이터: {json.dumps(racing_data, ensure_ascii=False)}"
        if event_type == "under_attack":
            return f"상황 업데이트: 공격 당함. 데이터: {json.dumps(racing_data, ensure_ascii=False)}"
        if event_type == "final_lap":
            return f"상황 업데이트: 마지막 랩 돌입 {racing_data['lap_current']}/{racing_data['lap_total']}. 데이터: {json.dumps(racing_data, ensure_ascii=False)}"
        if event_type.startswith("game_finished"):
            return f"상황 업데이트: 경기 종료{game_result_message}. 데이터: {json.dumps(racing_data, ensure_ascii=False)}"
        if event_type == "high_speed":
            return f"상황 업데이트: 고속 주행 {racing_data['current_speed']}km/h. 데이터: {json.dumps(racing_data, ensure_ascii=False)}"
        return f"상황 업데이트: 속도 {racing_data['current_speed']}km/h, 랩 {racing_data['lap_current']}/{racing_data['lap_total']}. 데이터: {json.dumps(racing_data, ensure_ascii=False)}"

    def trigger_ai_event(self, event_type):
        current_time = time()
        if current_time - self.last_api_call_time < 15:
            print(f"AI API 호출 쿨타임... ({15 - (current_time - self.last_api_call_time):.1f}초 남음)")
            return
        if self.openai_is_processing:
            print("이전 AI 호출 처리 중. 대기")
            return
        prompt = self.create_prompt(event_type)
        self.openai_is_processing = True
        app_state.touch_ai_event()
        self.openAI_text.setText("AI 코멘트 생성 중...")
        print(f"AI 이벤트 트리거: {event_type}")
        self.last_api_call_time = current_time
        thread = threading.Thread(target=self.ai_worker.process_request, args=(prompt,))
        thread.daemon = True
        thread.start()

    def check_ai_events(self):
        if app_state.state.game_finished:
            return
        if app_state.state.boost_active and time() - app_state.state.last_ai_event_time > 5:
            app_state.state.boost_active = False
            print("부스트 효과 만료")
        if app_state.state.under_attack and time() - app_state.state.last_ai_event_time > 3:
            app_state.state.under_attack = False
            print("공격 효과 만료")

    def periodic_ai_check(self):
        if app_state.state.game_finished:
            return
        if time() - app_state.state.last_ai_event_time > 25 and time() - self.last_api_call_time > 18:
            if not self.openai_is_processing:
                self.trigger_ai_event("general_status")

    def update_openai_label(self, response):
        print(f"AI 응답: {response}")
        self.openAI_text.setText(response)
        self.openai_is_processing = False

    # --- 종료 처리 ---
    def closeEvent(self, event):
        print("Closing application...")
        try:
            if hasattr(self, "speed_timer") and self.speed_timer.isActive():
                self.speed_timer.stop()
            if hasattr(self, "ai_event_timer") and self.ai_event_timer.isActive():
                self.ai_event_timer.stop()
            if hasattr(self, "ai_periodic_timer") and self.ai_periodic_timer.isActive():
                self.ai_periodic_timer.stop()
        except Exception:
            pass
        if hasattr(self, "camera_thread"):
            self.camera_thread.stop()
        if hasattr(self, "rfid_thread") and self.rfid_thread.is_alive():
            app_state.state.game_finished = True
            self.rfid_thread.join(timeout=1)
        self.hw.shutdown()
        self.mqtt_handler.stop()
        print("Application closed")
        event.accept()
