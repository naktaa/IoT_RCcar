"""애플리케이션 전역 상태를 보관합니다."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from time import time
from typing import Optional, Callable

import config


@dataclass
class AppState:
    cur_speed: int = config.DEFAULT_BASE_SPEED
    base_speed: int = config.DEFAULT_BASE_SPEED
    servo_pos: int = config.SERVO_CENTER
    stick_x: float = 0.0
    stick_y: float = 0.0
    last_ai_event_time: float = field(default_factory=time)
    boost_active: bool = False
    under_attack: bool = False
    game_finished: bool = False
    player_won: bool = False
    lap_current: int = 2
    lap_total: int = config.LAP_TOTAL
    my_items: list[str] = field(default_factory=lambda: ["empty", "empty"])
    inactive_tags: set[int] = field(default_factory=set)
    stop_servo_flag: threading.Event = field(default_factory=threading.Event)
    servo_thread: Optional[threading.Thread] = None
    original_get_servo_position: Optional[Callable[[], int]] = None


state = AppState()
main_app_instance = None


def set_main_app(app) -> None:
    global main_app_instance
    main_app_instance = app


def touch_ai_event() -> None:
    """AI 관련 이벤트 발생 시각을 갱신."""
    state.last_ai_event_time = time()


def update_ui_items() -> None:
    if main_app_instance:
        main_app_instance.update_item_display()


def update_ui_speed() -> None:
    if main_app_instance:
        main_app_instance.update_speed_display()


def update_ui_laps() -> None:
    if main_app_instance:
        main_app_instance.update_lap_display()

