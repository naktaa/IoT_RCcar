import sys
import threading
import json
from time import sleep, time
# PySide2 또는 PySide6 중 설치된 라이브러리에 맞게 수정하세요.
# 여기서는 PySide2 기준으로 작성합니다.
from PySide2.QtWidgets import *
from PySide2.QtGui import *
from PySide2.QtCore import *
from ui_form import Ui_MainWindow # ui_form.py를 import
import cv2
from picamera2 import Picamera2
from libcamera import Transform
from evdev import InputDevice, categorize, ecodes
import select
import evdev
from Raspi_MotorHAT import Raspi_MotorHAT, Raspi_DCMotor
from Raspi_PWM_Servo_Driver import PWM
from gpiozero import TonalBuzzer
from mfrc522 import SimpleMFRC522
import paho.mqtt.client as mqtt
import os
from openai import OpenAI
import random

##################### set 1 or 2
player = 1 # 또는 2로 설정
################################################

# --- MQTT 클라이언트 설정 수정 ---
if player == 1:
    broker_address = "70.12.224.225" # 실제 환경에 맞게 수정
    pub_topic = "player1" # 내가 발행하는 토픽
    client_id_base = "RC_Car_Player1" # 플레이어 1 기본 ID
    sub_topic = "player2" # 상대방이 발행하는 토픽
elif player == 2:
    broker_address = "70.12.224.225" # 실제 환경에 맞게 수정
    pub_topic = "player2"
    client_id_base = "RC_Car_Player2" # 플레이어 2 기본 ID
    sub_topic = "player1"
else: # 기본값 또는 테스트용
    broker_address = "localhost"
    pub_topic = "player1"
    client_id_base = "RC_Car_Player_Default"
    sub_topic = "player2"

# client 객체 초기화를 if-elif-else 블록 밖으로 이동하고, 고유 ID 생성
client = mqtt.Client(client_id=f"{client_id_base}_{os.getpid()}")
# --- MQTT 클라이언트 설정 수정 끝 ---

# --- Global Variables ---
mh = Raspi_MotorHAT(addr=0x6f); myMotor = mh.getMotor(2)
servo = PWM(0x6F); servo.setPWMFreq(60); servo_channel = 0
cur_speed = 150; base_speed = 150; servo_pos = 345
servo.setPWM(servo_channel, 0, servo_pos)
stick_x = 0.0; stick_y = 0.0; DEADZONE = 2
L1_BTN = ecodes.BTN_TL; R1_BTN = ecodes.BTN_TR # evdev.ecodes 사용
stop_servo_flag = threading.Event(); servo_thread = None; gamepad = None
item_id = [565641956767, 151441703875, 978277440221, 1046707897315, 561115582065]

try: b = TonalBuzzer(17)
except Exception as e: print(f"버저 초기화 실패: {e}"); b = None

item_lst = ["Boost!", "Banana", "FREEZE!", "Reverse!", "Screen Attack!"]
image_mapping = {
    "Boost!": "images/boost.png", "Banana": "images/banana.png",
    "FREEZE!": "images/freeze.png", "Reverse!": "images/reverse.png",
    "Screen Attack!": "images/screen_attack.png", "empty": "images/empty_slot.png"
}
lap_current = 2; lap_total = 2 # 테스트용 2랩
boost_active = False; under_attack = False
last_ai_event_time = time(); game_finished = False
player_won = False # 현재 플레이어가 이겼는지 여부

# OpenAI API 설정
def get_response(sentence):
    api_key = "내 API 키" # 본인의 OpenAI API 키로 교체
    content = """당신은 레이싱 게임의 실황 해설자입니다.
주어진 레이싱 상황에 맞춰 짧고 재미있는 코멘트를 해주세요.
상황별 응답 예시:
- 부스트 사용: "우와! 속도가 확 올라갔어요!", "부스트 발동! 달려요!"
- 상대방 공격: "앗! 공격받았네요!", "화면이 어두워졌어요!", "방해받았어요!"
- 마지막 바퀴: "마지막 바퀴에요! 힘내세요!", "골인이 얼마 안 남았어요!"
- 게임 종료 (승리): "WIN!! 완벽한 승리입니다!", "경기가 끝났습니다! 챔피언!"
- 게임 종료 (패배): "GAME OVER! 아쉽지만 다음 기회에!", "경기가 종료되었습니다."
- 일반 상황: "잘 달리고 있어요!", "순조롭게 진행 중이에요!"
- 고속 주행: "와! 정말 빠르게 달리고 있네요!"
응답은 한국어로 15자 이내의 짧은 감탄사나 코멘트로 해주세요."""
    try:
        client_ai = OpenAI(api_key=api_key)
        response = client_ai.chat.completions.create(
            model="gpt-4o-mini", messages=[{"role": "system", "content": content}, {"role": "user", "content": sentence}],
            max_tokens=256, temperature=1, top_p=1.0, frequency_penalty=0, presence_penalty=0,
        )
        return response.choices[0].message.content
    except Exception as e: print(f"OpenAI API 호출 중 오류 발생: {e}"); return f"API 오류: {str(e)}"

class OpenAIWorker(QObject):
    responseReady = Signal(str)
    def __init__(self): super().__init__()
    def process_request(self, message):
        try: response = get_response(message); self.responseReady.emit(response)
        except Exception as e: self.responseReady.emit(f"API 호출 스레드 오류: {str(e)}")

def sound_get():
    if b: b.play(523); sleep(0.07); b.play(659); sleep(0.07); b.stop()
def sound_use():
    if b: b.play(392); sleep(0.05); b.play(523); sleep(0.05); b.stop()
def sound_lap():
    if b: b.play(659); sleep(0.1); b.play(783); sleep(0.1); b.play(659); sleep(0.1); b.stop()

def get_random_item():
    now = int(time()); index = now % len(item_lst); return item_lst[index]

def boost():
    global base_speed, last_ai_event_time, boost_active
    print("boost"); original_speed = base_speed; base_speed = min(original_speed + 80, 250)
    boost_active = True; last_ai_event_time = time()
    def restore(): global base_speed, boost_active; base_speed = original_speed; boost_active = False; print("Boost ended"); update_ui_speed()
    threading.Timer(3.0, restore).start()
    if main_app_instance: main_app_instance.trigger_ai_event("boost_used")
    update_ui_speed()

def banana():
    global base_speed, last_ai_event_time, under_attack
    print("banana"); original_speed = base_speed; base_speed = max(original_speed - 30, 30)
    under_attack = True; last_ai_event_time = time()
    def restore(): global base_speed, under_attack; base_speed = original_speed; under_attack = False; print("Banana ended"); update_ui_speed()
    threading.Timer(3.0, restore).start()
    if main_app_instance: main_app_instance.trigger_ai_event("under_attack")
    update_ui_speed()

def freeze():
    global stick_y, last_ai_event_time, under_attack
    print("freeze"); original_y = stick_y; stick_y = 0
    under_attack = True; last_ai_event_time = time()
    def restore(): global stick_y, under_attack; stick_y = original_y; under_attack = False; print("Freeze ended")
    threading.Timer(1.5, restore).start()
    if main_app_instance: main_app_instance.trigger_ai_event("under_attack")

_original_get_servo_position = None
def get_servo_position():
    global stick_x, DEADZONE
    if abs(stick_x) < DEADZONE: return 345
    if stick_x < 0: ratio = abs(stick_x) / 128; return int(345 - (145 * ratio))
    else: ratio = stick_x / 128; return int(345 + (105 * ratio))

def reverse():
    global last_ai_event_time, under_attack, _original_get_servo_position
    print("reverse"); under_attack = True; last_ai_event_time = time()
    if _original_get_servo_position is None: _original_get_servo_position = globals()['get_servo_position']
    def patch_get_servo_position():
        global stick_x, DEADZONE
        if abs(stick_x) < DEADZONE: return 345
        if stick_x > 0: ratio = abs(stick_x) / 128; return int(345 - (145 * ratio))
        else: ratio = abs(stick_x) / 128; return int(345 + (105 * ratio))
    globals()['get_servo_position'] = patch_get_servo_position
    def restore():
        global under_attack, _original_get_servo_position
        if _original_get_servo_position is not None: globals()['get_servo_position'] = _original_get_servo_position
        under_attack = False; print("Reverse ended")
    threading.Timer(3.0, restore).start()
    if main_app_instance: main_app_instance.trigger_ai_event("under_attack")

def screen_attack():
    global last_ai_event_time, under_attack
    print("screen_attack"); under_attack = True; last_ai_event_time = time()
    if main_app_instance and hasattr(main_app_instance, "camera_thread"):
        effect = random.choice(["canny", "blur"])
        main_app_instance.camera_thread.effect_mode = effect
        main_app_instance.camera_thread.effect_end_time = time() + 1.5
        print(f"Screen attack effect: {effect}")
    if main_app_instance: main_app_instance.trigger_ai_event("under_attack")

item_effects = {"Banana": banana, "FREEZE!": freeze, "Reverse!": reverse, "Screen Attack!": screen_attack}

def on_message(client, userdata, msg):
    global game_finished, player_won, inactive_lst, item_effects
    payload = msg.payload.decode()
    print(f"MQTT 수신 ({msg.topic}): {payload}")
    try:
        parts = payload.split(":", 1)
        msg_type = parts[0]
        msg_data = parts[1] if len(parts) > 1 else ""

        if msg_type == "TAG_INACTIVE":
            tag_id_from_opponent = int(msg_data)
            print(f"상대방에 의해 태그 {tag_id_from_opponent} 비활성화 알림 받음 (현재 로컬 처리 없음)")
        elif msg_type == "ITEM_ATTACK":
            if msg_data in item_effects:
                item_effects[msg_data]()
                print(f"상대방으로부터 아이템 공격 '{msg_data}' 받음")
        elif msg_type == "GAME_FINISHED":
            winner_player_id_str = msg_data
            if not game_finished:
                game_finished = True
                if winner_player_id_str == pub_topic: player_won = True; finish_message_display = "WIN!!"
                else: player_won = False; finish_message_display = "GAME OVER!!"
                print(f"게임 종료 메시지 수신: 승자 {winner_player_id_str}, 나는 {'승리' if player_won else '패배'}")
                motor_stop(); update_ui_laps()
                if main_app_instance:
                    main_app_instance.trigger_ai_event("game_finished_for_other_player")
                    main_app_instance.camera_thread.stop_and_show_message.emit(finish_message_display)
        else: print(f"알 수 없는 MQTT 메시지 타입: {payload}")
    except ValueError: print(f"MQTT 메시지 형식 오류 (on_message): {payload}")
    except Exception as e: print(f"MQTT 메시지 처리 중 오류 (on_message): {e}")

client.on_message = on_message
try: client.connect(broker_address, 1883, 60); client.subscribe(sub_topic); client.loop_start(); print(f"MQTT 연결 성공: {broker_address}")
except Exception as e: print(f"MQTT 연결 실패: {e}")

my_items = ["empty", "empty"]; MAX_ITEM = 2; inactive_lst = set()
try: reader = SimpleMFRC522()
except Exception as e: print(f"RFID 리더기 초기화 실패: {e}"); reader = None

main_app_instance = None
def reactivate_tag(tag): inactive_lst.discard(tag); print(f"태그 {tag} 재활성화")
def update_ui_items():
    if main_app_instance: main_app_instance.update_item_display()
def update_ui_speed():
    if main_app_instance: main_app_instance.update_speed_display()
def update_ui_laps():
    if main_app_instance: main_app_instance.update_lap_display()

def item_use(BTN): # L1_BTN 또는 R1_BTN 직접 전달
    global my_items; used_item = None; slot_index = -1
    if BTN == L1_BTN: slot_index = 0
    elif BTN == R1_BTN: slot_index = 1
    if slot_index != -1 and my_items[slot_index] != "empty":
        used_item = my_items[slot_index]; my_items[slot_index] = "empty"
    if used_item:
        sound_use()
        if used_item == "Boost!": boost()
        else: client.publish(pub_topic, f"ITEM_ATTACK:{used_item}")
        update_ui_items(); print(f"Inventory after use: {my_items}")

class RFIDThread(threading.Thread):
    def run(self):
        global my_items, lap_current, lap_total, last_ai_event_time, game_finished, player_won
        if not reader: print("RFID 리더기 사용 불가. RFID 스레드를 시작하지 않습니다."); return
        last_lap_tag_time = 0; lap_tag_cooldown = 5
        while True:
            if game_finished: print("게임 종료. RFID 스레드를 중지합니다."); break
            try:
                tag = reader.read()[0]
                if tag in inactive_lst: continue
                if tag in item_id:
                    item = get_random_item()
                    if my_items[0] == "empty" or my_items[1] == "empty":
                        if my_items[0] == "empty": my_items[0] = item
                        else: my_items[1] = item
                        sound_get(); inactive_lst.add(tag); threading.Timer(3.0, reactivate_tag, args=[tag]).start()
                        client.publish(pub_topic, f"TAG_INACTIVE:{tag}")
                        update_ui_items(); print(f"Inventory: {my_items}")
                    sleep(1); continue
                current_event_time = time()
                if current_event_time - last_lap_tag_time > lap_tag_cooldown:
                    last_lap_tag_time = current_event_time
                    if lap_current < lap_total:
                        lap_current += 1; print(f"랩 {lap_current}/{lap_total} 통과! (태그 ID: {tag})"); sound_lap(); update_ui_laps()
                        inactive_lst.add(tag); threading.Timer(lap_tag_cooldown, reactivate_tag, args=[tag]).start()
                        if lap_current == lap_total:
                            last_ai_event_time = time()
                            if main_app_instance: main_app_instance.trigger_ai_event("final_lap")
                    elif lap_current == lap_total and not game_finished:
                        game_finished = True; player_won = True
                        print(f"게임 종료! 모든 랩 완주! (태그 ID: {tag})"); motor_stop(); update_ui_laps()
                        if main_app_instance:
                            main_app_instance.trigger_ai_event("game_finished_winner")
                            client.publish(pub_topic, f"GAME_FINISHED:{pub_topic}")
                            main_app_instance.camera_thread.stop_and_show_message.emit("WIN!!")
                else: print(f"결승선/알수없는 태그 쿨다운 중... (태그 ID: {tag})")
                sleep(0.5)
            except Exception as e:
                if "read() takes 1 positional argument but 2 were given" in str(e) or "No Card Tagged" in str(e) or "list index out of range" in str(e): pass
                else: print(f"RFID 읽기 오류: {e}")
                sleep(0.2)

class CameraThread(QThread):
    updateSignal = Signal(QPixmap)
    stop_and_show_message = Signal(str)
    def __init__(self):
        super().__init__(); self.picam2 = None; self.running = True;
        self.effect_mode = None; self.effect_end_time = 0; self.game_over_message_to_show = None
        try:
            self.picam2 = Picamera2(); preview_config = self.picam2.create_preview_configuration(main={"format": 'XRGB8888', "size": (640, 480)}, buffer_count=1)
            preview_config["transform"] = Transform(hflip=1, vflip=1); self.picam2.configure(preview_config)
            self.picam2.set_controls({"FrameRate": 20, "NoiseReductionMode": 0, "AeEnable": True, "AwbEnable": True})
            self.picam2.start(); print("Camera initialized successfully (AWB Enabled)")
        except Exception as e: print(f"Camera initialization failed: {e}"); self.picam2 = None
    def run(self):
        if not self.picam2: print("Camera unavailable"); self.running = False; return
        while self.running:
            if self.game_over_message_to_show:
                if main_app_instance and main_app_instance.cam_output: label_width = main_app_instance.cam_output.width(); label_height = main_app_instance.cam_output.height()
                else: label_width = 640; label_height = 480
                black_img = QImage(label_width, label_height, QImage.Format_RGB888); black_img.fill(Qt.black); pixmap = QPixmap.fromImage(black_img)
                painter = QPainter(pixmap); font = QFont(); font.setPointSize(60); font.setBold(True); painter.setFont(font)
                text_color = Qt.yellow if "WIN" in self.game_over_message_to_show else Qt.red; painter.setPen(text_color)
                fm = QFontMetrics(font); text_width = fm.horizontalAdvance(self.game_over_message_to_show); text_ascent = fm.ascent(); text_descent = fm.descent(); text_actual_height = text_ascent + text_descent
                x = (pixmap.width() - text_width) / 2; y = (pixmap.height() - text_actual_height) / 2 + text_ascent
                painter.drawText(int(x), int(y), self.game_over_message_to_show); painter.end()
                self.updateSignal.emit(pixmap); self.running = False; continue
            try:
                frame = self.picam2.capture_array(); frame_effect_display = frame
                if self.effect_mode and time() < self.effect_end_time:
                    if self.effect_mode == "canny": gray = cv2.cvtColor(frame, cv2.COLOR_BGRA2GRAY); effect_img = cv2.Canny(gray, 50, 150); frame_effect_display = cv2.cvtColor(effect_img, cv2.COLOR_GRAY2BGRA)
                    elif self.effect_mode == "blur": frame_effect_display = cv2.GaussianBlur(frame, (35, 35), 0)
                elif self.effect_mode and time() >= self.effect_end_time: self.effect_mode = None; global under_attack; under_attack = False
                img_RGB = cv2.cvtColor(frame_effect_display, cv2.COLOR_BGRA2RGB)
                h, w, ch = img_RGB.shape; bytes_per_line = ch * w
                qt_image = QImage(img_RGB.data, w, h, bytes_per_line, QImage.Format_RGB888); pixmap = QPixmap.fromImage(qt_image)
                self.updateSignal.emit(pixmap)
            except Exception as e: print(f"Camera frame processing error: {e}")
            self.msleep(50)
        print("카메라 스레드 run 루프 종료")
    @Slot(str)
    def stop_camera_and_set_message(self, message):
        print(f"카메라 스레드: 게임 종료 메시지 수신 - {message}")
        self.game_over_message_to_show = message
    def stop(self):
        print("카메라 스레드 stop() 호출됨"); self.running = False; self.wait()
        if self.picam2:
            try:
                if self.picam2.started: self.picam2.stop()
                print("Camera hardware stopped")
            except Exception as e: print(f"Camera hardware stop error: {e}")

def motor_go(): global cur_speed; myMotor.setSpeed(cur_speed); myMotor.run(Raspi_MotorHAT.BACKWARD)
def motor_back(): global cur_speed; myMotor.setSpeed(cur_speed); myMotor.run(Raspi_MotorHAT.FORWARD)
def motor_stop(): myMotor.run(Raspi_MotorHAT.RELEASE)
def direction_change(target):
    global servo_pos; step = 16; delay = 0.03
    while servo_pos != target and not stop_servo_flag.is_set():
        if servo_pos < target: servo_pos = min(servo_pos + step, target)
        else: servo_pos = max(servo_pos - step, target)
        servo.setPWM(servo_channel, 0, servo_pos); sleep(delay)
def start_servo_move(target):
    global servo_thread, stop_servo_flag; stop_servo_flag.clear()
    if servo_thread and servo_thread.is_alive(): stop_servo_flag.set(); servo_thread.join(); stop_servo_flag.clear()
    servo_thread = threading.Thread(target=direction_change, args=(target,)); servo_thread.start()

def get_corrected_speed():
    global cur_speed, base_speed, stick_x, stick_y, last_ai_event_time
    speed_ratio = abs(stick_y) / 128.0; steering_ratio = abs(stick_x) / 128.0
    min_speed = 30; current_base_speed = base_speed
    motor_speed = int(min_speed + (current_base_speed - min_speed) * speed_ratio)
    correction_factor = 1.0 + (steering_ratio * 0.3)
    corrected_speed_val = int(motor_speed * correction_factor)
    cur_speed = min(corrected_speed_val, 250)
    if cur_speed >= 200 and time() - last_ai_event_time > 5:
        last_ai_event_time = time()
        if main_app_instance: main_app_instance.trigger_ai_event("high_speed")
    update_ui_speed()

def setspeed(new_speed): global base_speed; base_speed = new_speed; update_ui_speed()

try:
    devices = [evdev.InputDevice(path) for path in evdev.list_devices()]
    for device in devices:
        if "SHANWAN Android Gamepad" in device.name and "Control" not in device.name:
            gamepad = evdev.InputDevice(device.path); print(f"Gamepad connected: {device.path}"); break
    if gamepad is None: print("Gamepad not found."); gamepad = None
except Exception as e: print(f"게임패드 초기화 오류: {e}"); gamepad = None

def gamepad_control():
    global cur_speed, stick_y, stick_x, gamepad
    if gamepad is None: print("게임패드가 연결되지 않음"); return
    while True:
        if game_finished: print("게임 종료. 게임패드 입력을 중지합니다."); break
        try:
            r, w, x = select.select([gamepad], [], [], 0.01)
            if r:
                for event in gamepad.read():
                    if event.type == ecodes.EV_ABS:
                        if event.code == 0: stick_x = event.value - 128
                        elif event.code == 5: stick_y = event.value - 128
                    if event.type == ecodes.EV_KEY and event.value == 1:
                        if event.code == ecodes.BTN_TL: item_use(L1_BTN)
                        elif event.code == ecodes.BTN_TR: item_use(R1_BTN)
            if stick_y < -DEADZONE: get_corrected_speed(); motor_go()
            elif stick_y > DEADZONE: get_corrected_speed(); motor_back()
            else: motor_stop(); update_ui_speed()
            current_get_servo_func = globals().get('get_servo_position', get_servo_position)
            if abs(stick_x) > DEADZONE: target_servo = current_get_servo_func(); start_servo_move(target_servo)
            else: start_servo_move(345)
            sleep(0.01)
        except Exception as e: print(f"Gamepad control error: {e}"); break

class MainApp(QMainWindow, Ui_MainWindow):
    def __init__(self):
        super().__init__(); self.setupUi(self)
        global main_app_instance; main_app_instance = self
        self.openai_is_processing = False; self.last_event_time = time(); self.last_api_call_time = 0
        self.openai_worker = OpenAIWorker(); self.openai_worker.responseReady.connect(self.update_openai_label)
        self.ai_event_timer = QTimer(self); self.ai_event_timer.timeout.connect(self.check_ai_events); self.ai_event_timer.start(10000)
        self.ai_periodic_timer = QTimer(self); self.ai_periodic_timer.timeout.connect(self.periodic_ai_check); self.ai_periodic_timer.start(20000)
        self.camera_thread = CameraThread(); self.camera_thread.updateSignal.connect(self.update_camera)
        self.camera_thread.stop_and_show_message.connect(self.camera_thread.stop_camera_and_set_message)
        self.rfid_thread = RFIDThread()
        self.update_item_display(); self.update_speed_display(); self.update_lap_display()
        self.speed_timer = QTimer(self); self.speed_timer.timeout.connect(self.update_speed_display); self.speed_timer.start(200)
        speed_font = self.speed_output.font(); speed_font.setPointSize(22); self.speed_output.setFont(speed_font)
        self.speed_output.setStyleSheet("color: red;")
        laps_font = self.laps.font(); laps_font.setPointSize(20); laps_font.setBold(True); self.laps.setFont(laps_font)
        self.laps.setStyleSheet("color: green;")
        self.start_all_threads()

    def start_all_threads(self):
        self.camera_thread.start(); self.rfid_thread.start()
        if gamepad: threading.Thread(target=gamepad_control, daemon=True).start()
        print("All threads started")

    def update_camera(self, pixmap):
        if game_finished and self.camera_thread.game_over_message_to_show:
            scaled_pixmap = pixmap.scaled(self.cam_output.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.cam_output.setPixmap(scaled_pixmap); return
        scaled_pixmap = pixmap.scaled(self.cam_output.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.cam_output.setPixmap(scaled_pixmap)

    def update_speed_display(self): global cur_speed; self.speed_output.setText(f"{cur_speed} km/h")
    def update_lap_display(self):
        global lap_current, lap_total, game_finished
        if game_finished and lap_current >= lap_total: self.laps.setText("")
        else: self.laps.setText(f"{lap_current}/{lap_total} 바퀴째")

    def update_item_display(self):
        global my_items; script_dir = os.path.dirname(os.path.abspath(__file__))
        item1_name = my_items[0]; image_path1 = image_mapping.get(item1_name, "images/empty_slot.png"); full_path1 = os.path.join(script_dir, image_path1)
        try:
            pixmap1 = QPixmap(full_path1)
            if not pixmap1.isNull(): self.item_1.setPixmap(pixmap1.scaled(self.item_1.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else: self.item_1.setText(item1_name if item1_name != "empty" else "비었음")
        except Exception as e: print(f"아이템1 이미지 로드 오류: {e}"); self.item_1.setText(item1_name if item1_name != "empty" else "비었음")
        item2_name = my_items[1]; image_path2 = image_mapping.get(item2_name, "images/empty_slot.png"); full_path2 = os.path.join(script_dir, image_path2)
        try:
            pixmap2 = QPixmap(full_path2)
            if not pixmap2.isNull(): self.item_2.setPixmap(pixmap2.scaled(self.item_2.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else: self.item_2.setText(item2_name if item2_name != "empty" else "비었음")
        except Exception as e: print(f"아이템2 이미지 로드 오류: {e}"); self.item_2.setText(item2_name if item2_name != "empty" else "비었음")

    def create_racing_data(self, event_type):
        global cur_speed, base_speed, boost_active, under_attack, lap_current, lap_total, player_won, game_finished
        return {"current_speed": cur_speed, "base_speed": base_speed, "boost_active": boost_active,
                "under_attack": under_attack, "lap_current": lap_current, "lap_total": lap_total,
                "event_type": event_type, "game_finished": game_finished, "player_won": player_won}

    def create_prompt(self, event_type):
        racing_data = self.create_racing_data(event_type)
        game_result_message = ""
        if event_type == "game_finished_winner": game_result_message = " (메시지: WIN!!)"
        elif event_type == "game_finished_loser": game_result_message = " (메시지: GAME OVER!!)"
        elif event_type == "game_finished_for_other_player":
            game_result_message = f" (상대방이 {'승리' if not player_won else '패배'}했습니다.)"
        if event_type == "boost_used": return f"레이싱 상황: 부스트 아이템을 사용했습니다! 속도가 {racing_data['current_speed']}km/h로 올라갔어요! 데이터: {json.dumps(racing_data, ensure_ascii=False)}"
        elif event_type == "under_attack": return f"레이싱 상황: 상대방의 공격을 받았습니다! 화면이 어두워지거나 방해받고 있어요! 데이터: {json.dumps(racing_data, ensure_ascii=False)}"
        elif event_type == "final_lap": return f"레이싱 상황: 마지막 바퀴입니다! {racing_data['lap_current']}/{racing_data['lap_total']} 바퀴째, 골인이 얼마 안 남았어요! 데이터: {json.dumps(racing_data, ensure_ascii=False)}"
        elif event_type.startswith("game_finished"): return f"레이싱 상황: 게임이 종료되었습니다! {racing_data['lap_current']}/{racing_data['lap_total']} 바퀴를 완주했습니다!{game_result_message} 데이터: {json.dumps(racing_data, ensure_ascii=False)}"
        elif event_type == "high_speed": return f"레이싱 상황: 현재 {racing_data['current_speed']}km/h의 고속으로 달리고 있습니다! 정말 빠르네요! 데이터: {json.dumps(racing_data, ensure_ascii=False)}"
        else: return f"레이싱 상황: 현재 {racing_data['current_speed']}km/h로 순조롭게 달리고 있습니다. {racing_data['lap_current']}/{racing_data['lap_total']} 바퀴째입니다. 데이터: {json.dumps(racing_data, ensure_ascii=False)}"

    def trigger_ai_event(self, event_type):
        current_time = time()
        if hasattr(self, 'last_api_call_time') and (current_time - self.last_api_call_time < 15):
            print(f"AI API 호출 쿨다운 중... ({15 - (current_time - self.last_api_call_time):.1f}초 남음)"); return
        if self.openai_is_processing: print("이전 AI API 호출 처리 중... 스킵"); return
        prompt = self.create_prompt(event_type)
        self.openai_is_processing = True; global last_ai_event_time; last_ai_event_time = current_time
        self.openAI_text.setText("AI 코멘터 응답 대기 중..."); print(f"AI 이벤트 트리거: {event_type}")
        self.last_api_call_time = current_time
        thread = threading.Thread(target=self.openai_worker.process_request, args=(prompt,)); thread.daemon = True; thread.start()

    def check_ai_events(self):
        global boost_active, under_attack, lap_current, lap_total, last_ai_event_time, game_finished
        if game_finished: return
        if boost_active and time() - last_ai_event_time > 5: boost_active = False; print("부스트 효과 해제")
        if under_attack and time() - last_ai_event_time > 3: under_attack = False; print("공격 효과 해제")

    def periodic_ai_check(self):
        global last_ai_event_time, game_finished
        if game_finished: return
        if time() - last_ai_event_time > 25 and time() - getattr(self, 'last_api_call_time', 0) > 18 :
            if not self.openai_is_processing: self.trigger_ai_event("general_status")

    def update_openai_label(self, response):
        print(f"AI 코멘터 응답: {response}"); self.openAI_text.setText(response); self.openai_is_processing = False

    def closeEvent(self, event):
        print("Closing application...")
        if hasattr(self, 'speed_timer') and self.speed_timer.isActive(): self.speed_timer.stop()
        if hasattr(self, 'ai_event_timer') and self.ai_event_timer.isActive(): self.ai_event_timer.stop()
        if hasattr(self, 'ai_periodic_timer') and self.ai_periodic_timer.isActive(): self.ai_periodic_timer.stop()
        if hasattr(self, 'camera_thread'): self.camera_thread.stop()
        if hasattr(self, 'rfid_thread'):
             if hasattr(self.rfid_thread, 'running'): self.rfid_thread.running = False
             if self.rfid_thread.is_alive(): self.rfid_thread.join(timeout=1)
        motor_stop()
        if servo_thread and servo_thread.is_alive(): stop_servo_flag.set(); servo_thread.join(timeout=1)
        if b:
            try: b.off()
            except: pass
        client.loop_stop(); client.disconnect()
        print("Application closed"); event.accept()

if __name__ == '__main__':
    # PySide2/PySide6 설치 확인 및 환경 변수 설정 (필요한 경우)
    try:
        from PySide2.QtWidgets import QApplication
    except ImportError:
        try:
            from PySide6.QtWidgets import QApplication
            print("PySide6를 사용합니다.")
            # PySide6를 사용한다면, 코드 상단의 모든 PySide2를 PySide6로 변경해야 합니다.
            # 이 코드에서는 PySide2를 기준으로 작성되었으므로, PySide6 사용 시 수동 변경이 필요합니다.
        except ImportError:
            print("오류: PySide2 또는 PySide6가 설치되어 있지 않습니다.")
            print("터미널에서 'pip install PySide2' 또는 'pip install PySide6'를 실행하세요.")
            sys.exit(1)
            
    app = QApplication(sys.argv)
    window = MainApp()
    window.show()
    sys.exit(app.exec_())

