"""속도/조향 계산 로직을 모아둔 모듈."""

from __future__ import annotations

from time import time

import app_state
import config


def get_servo_position() -> int:
    """조이스틱 값에 따른 서보 목표 각을 계산."""
    x = app_state.state.stick_x
    if abs(x) < config.DEADZONE:
        return config.SERVO_CENTER
    if x < 0:
        ratio = abs(x) / 128
        return int(config.SERVO_CENTER - (145 * ratio))
    ratio = x / 128
    return int(config.SERVO_CENTER + (105 * ratio))


def get_servo_position_reversed() -> int:
    """Reverse 아이템 효과 시 좌우 입력을 반대로 적용."""
    x = app_state.state.stick_x
    if abs(x) < config.DEADZONE:
        return config.SERVO_CENTER
    if x > 0:
        ratio = abs(x) / 128
        return int(config.SERVO_CENTER - (145 * ratio))
    ratio = abs(x) / 128
    return int(config.SERVO_CENTER + (105 * ratio))


def get_corrected_speed(trigger_ai: bool = True) -> int:
    """스티어링 각에 따른 보정 속도를 계산 후 전역 상태에 반영."""
    speed_ratio = abs(app_state.state.stick_y) / 128.0
    steering_ratio = abs(app_state.state.stick_x) / 128.0
    motor_speed = int(config.MIN_SPEED + (app_state.state.base_speed - config.MIN_SPEED) * speed_ratio)
    correction_factor = 1.0 + (steering_ratio * 0.3)
    corrected_speed_val = int(motor_speed * correction_factor)
    app_state.state.cur_speed = min(corrected_speed_val, config.MAX_SPEED)
    if (
        trigger_ai
        and app_state.main_app_instance
        and app_state.state.cur_speed >= 200
        and time() - app_state.state.last_ai_event_time > 5
    ):
        app_state.touch_ai_event()
        app_state.main_app_instance.trigger_ai_event("high_speed")
    app_state.update_ui_speed()
    return app_state.state.cur_speed


def set_base_speed(new_speed: int) -> None:
    app_state.state.base_speed = new_speed
    app_state.update_ui_speed()

