"""게임패드 입력을 처리해 RC카를 제어합니다."""

from __future__ import annotations

import select
import threading
from time import sleep

import app_state
import config
import controls

try:
    import evdev
    from evdev import InputDevice, ecodes
except Exception as exc:
    evdev = None  # type: ignore
    InputDevice = None  # type: ignore
    ecodes = None  # type: ignore
    print(f"[gamepad] evdev 임포트 실패: {exc}")

from hardware import HardwareController
from items import ItemManager


class GamepadController:
    def __init__(self, hw: HardwareController, item_manager: ItemManager, publish_attack):
        self.hw = hw
        self.item_manager = item_manager
        self.publish_attack = publish_attack
        self.gamepad = self._find_gamepad()

    def _find_gamepad(self):
        if not evdev:
            return None
        try:
            devices = [InputDevice(path) for path in evdev.list_devices()]
            for device in devices:
                if "SHANWAN Android Gamepad" in device.name and "Control" not in device.name:
                    print(f"Gamepad connected: {device.path}")
                    return evdev.InputDevice(device.path)
            print("Gamepad not found.")
        except Exception as exc:
            print(f"게임패드 초기화 오류: {exc}")
        return None

    def start(self) -> None:
        if not self.gamepad:
            return
        threading.Thread(target=self._run_loop, daemon=True).start()

    def _run_loop(self) -> None:
        if not self.gamepad:
            return
        while True:
            if app_state.state.game_finished:
                print("게임 종료. 게임패드 루프 종료")
                break
            try:
                r, w, x = select.select([self.gamepad], [], [], 0.01)
                if r:
                    for event in self.gamepad.read():
                        if event.type == ecodes.EV_ABS:
                            if event.code == 0:
                                app_state.state.stick_x = event.value - 128
                            elif event.code == 5:
                                app_state.state.stick_y = event.value - 128
                        if event.type == ecodes.EV_KEY and event.value == 1:
                            if event.code == ecodes.BTN_TL:
                                self.item_manager.use_item(0, self.publish_attack)
                            elif event.code == ecodes.BTN_TR:
                                self.item_manager.use_item(1, self.publish_attack)
                if app_state.state.stick_y < -config.DEADZONE:
                    controls.get_corrected_speed()
                    self.hw.motor_go()
                elif app_state.state.stick_y > config.DEADZONE:
                    controls.get_corrected_speed()
                    self.hw.motor_back()
                else:
                    self.hw.motor_stop()
                    app_state.update_ui_speed()
                current_get_servo_func = getattr(controls, "get_servo_position", controls.get_servo_position)
                if abs(app_state.state.stick_x) > config.DEADZONE:
                    target_servo = current_get_servo_func()
                    self.hw.start_servo_move(target_servo)
                else:
                    self.hw.start_servo_move(config.SERVO_CENTER)
                sleep(0.01)
            except Exception as exc:
                print(f"Gamepad control error: {exc}")
                break

