"""모터/서보/부저 등 하드웨어 제어를 담당합니다."""

from __future__ import annotations

import threading
from time import sleep
from typing import Optional

import config
import app_state

try:
    from Raspi_MotorHAT import Raspi_MotorHAT
    from Raspi_PWM_Servo_Driver import PWM
    from gpiozero import TonalBuzzer
except Exception as exc:  # 하드웨어 미존재 시 개발환경에서도 임포트가 깨지지 않도록 함
    Raspi_MotorHAT = None  # type: ignore
    PWM = None  # type: ignore
    TonalBuzzer = None  # type: ignore
    print(f"[hardware] 하드웨어 라이브러리 임포트 실패: {exc}")


class HardwareController:
    def __init__(self, state: app_state.AppState):
        self.state = state
        self.motor_hat = self._init_motor_hat()
        self.motor = self.motor_hat.getMotor(2) if self.motor_hat else None
        self.servo = self._init_servo()
        self.servo_channel = 0
        self.buzzer = self._init_buzzer()
        if self.servo:
            try:
                self.servo.setPWM(self.servo_channel, 0, self.state.servo_pos)
            except Exception as exc:
                print(f"[hardware] 서보 초기 위치 설정 실패: {exc}")

    def _init_motor_hat(self):
        if not Raspi_MotorHAT:
            return None
        try:
            return Raspi_MotorHAT(addr=config.MOTOR_ADDR)
        except Exception as exc:
            print(f"[hardware] MotorHAT 초기화 실패: {exc}")
            return None

    def _init_servo(self):
        if not PWM:
            return None
        try:
            servo = PWM(config.SERVO_ADDR)
            servo.setPWMFreq(60)
            return servo
        except Exception as exc:
            print(f"[hardware] 서보 초기화 실패: {exc}")
            return None

    def _init_buzzer(self):
        if not TonalBuzzer:
            return None
        try:
            return TonalBuzzer(17)
        except Exception as exc:
            print(f"[hardware] 버저 초기화 실패: {exc}")
            return None

    # --- 사운드 ---
    def sound_get(self) -> None:
        if not self.buzzer:
            return
        self.buzzer.play(523)
        sleep(0.07)
        self.buzzer.play(659)
        sleep(0.07)
        self.buzzer.stop()

    def sound_use(self) -> None:
        if not self.buzzer:
            return
        self.buzzer.play(392)
        sleep(0.05)
        self.buzzer.play(523)
        sleep(0.05)
        self.buzzer.stop()

    def sound_lap(self) -> None:
        if not self.buzzer:
            return
        self.buzzer.play(659)
        sleep(0.1)
        self.buzzer.play(783)
        sleep(0.1)
        self.buzzer.play(659)
        sleep(0.1)
        self.buzzer.stop()

    # --- 모터/서보 ---
    def motor_go(self) -> None:
        if self.motor:
            self.motor.setSpeed(self.state.cur_speed)
            self.motor.run(Raspi_MotorHAT.BACKWARD)

    def motor_back(self) -> None:
        if self.motor:
            self.motor.setSpeed(self.state.cur_speed)
            self.motor.run(Raspi_MotorHAT.FORWARD)

    def motor_stop(self) -> None:
        if self.motor:
            self.motor.run(Raspi_MotorHAT.RELEASE)

    def _direction_change(self, target: int) -> None:
        if not self.servo:
            return
        step = 16
        delay = 0.03
        while self.state.servo_pos != target and not self.state.stop_servo_flag.is_set():
            if self.state.servo_pos < target:
                self.state.servo_pos = min(self.state.servo_pos + step, target)
            else:
                self.state.servo_pos = max(self.state.servo_pos - step, target)
            try:
                self.servo.setPWM(self.servo_channel, 0, self.state.servo_pos)
            except Exception as exc:
                print(f"[hardware] 서보 이동 실패: {exc}")
                break
            sleep(delay)

    def start_servo_move(self, target: int) -> None:
        self.state.stop_servo_flag.clear()
        if self.state.servo_thread and self.state.servo_thread.is_alive():
            self.state.stop_servo_flag.set()
            self.state.servo_thread.join()
            self.state.stop_servo_flag.clear()
        thread = threading.Thread(target=self._direction_change, args=(target,))
        thread.start()
        self.state.servo_thread = thread

    def shutdown(self) -> None:
        """앱 종료 시 호출."""
        self.motor_stop()
        if self.state.servo_thread and self.state.servo_thread.is_alive():
            self.state.stop_servo_flag.set()
            self.state.servo_thread.join(timeout=1)
        if self.buzzer:
            try:
                self.buzzer.off()
            except Exception:
                pass

