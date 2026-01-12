"""아이템 보관/사용 및 효과 적용 로직."""

from __future__ import annotations

import threading
from time import time
from typing import Callable, Optional
import random

import app_state
import config
import controls
from hardware import HardwareController


MAX_ITEM = 2


class ItemManager:
    def __init__(self, hw: HardwareController):
        self.hw = hw

    # --- 인벤토리 관리 ---
    def _first_empty_slot(self) -> Optional[int]:
        for idx, val in enumerate(app_state.state.my_items):
            if val == "empty":
                return idx
        return None

    def add_item(self, item_name: str) -> bool:
        slot = self._first_empty_slot()
        if slot is None:
            return False
        app_state.state.my_items[slot] = item_name
        app_state.update_ui_items()
        self.hw.sound_get()
        return True

    def random_item(self) -> str:
        now = int(time())
        return config.ITEM_NAMES[now % len(config.ITEM_NAMES)]

    def use_item(self, slot_index: int, publish_attack: Optional[Callable[[str], None]]) -> None:
        if slot_index not in (0, 1):
            return
        if app_state.state.my_items[slot_index] == "empty":
            return
        used_item = app_state.state.my_items[slot_index]
        app_state.state.my_items[slot_index] = "empty"
        self.hw.sound_use()
        if used_item == "Boost!":
            self.boost()
        else:
            if publish_attack:
                publish_attack(f"ITEM_ATTACK:{used_item}")
        app_state.update_ui_items()

    # --- 아이템 효과 ---
    def boost(self) -> None:
        original_speed = app_state.state.base_speed
        app_state.state.base_speed = min(original_speed + 80, config.MAX_SPEED)
        app_state.state.boost_active = True
        app_state.touch_ai_event()

        def restore():
            app_state.state.base_speed = original_speed
            app_state.state.boost_active = False
            print("Boost ended")
            app_state.update_ui_speed()

        threading.Timer(3.0, restore).start()
        if app_state.main_app_instance:
            app_state.main_app_instance.trigger_ai_event("boost_used")
        app_state.update_ui_speed()

    def banana(self) -> None:
        original_speed = app_state.state.base_speed
        app_state.state.base_speed = max(original_speed - 30, config.MIN_SPEED)
        app_state.state.under_attack = True
        app_state.touch_ai_event()

        def restore():
            app_state.state.base_speed = original_speed
            app_state.state.under_attack = False
            print("Banana ended")
            app_state.update_ui_speed()

        threading.Timer(3.0, restore).start()
        if app_state.main_app_instance:
            app_state.main_app_instance.trigger_ai_event("under_attack")
        app_state.update_ui_speed()

    def freeze(self) -> None:
        original_y = app_state.state.stick_y
        app_state.state.stick_y = 0
        app_state.state.under_attack = True
        app_state.touch_ai_event()

        def restore():
            app_state.state.stick_y = original_y
            app_state.state.under_attack = False
            print("Freeze ended")

        threading.Timer(1.5, restore).start()
        if app_state.main_app_instance:
            app_state.main_app_instance.trigger_ai_event("under_attack")

    def reverse(self) -> None:
        app_state.state.under_attack = True
        app_state.touch_ai_event()
        if not app_state.state.original_get_servo_position:
            app_state.state.original_get_servo_position = controls.get_servo_position

        def restore():
            if app_state.state.original_get_servo_position:
                controls.get_servo_position = app_state.state.original_get_servo_position  # type: ignore
            app_state.state.under_attack = False
            app_state.state.original_get_servo_position = None
            print("Reverse ended")

        controls.get_servo_position = controls.get_servo_position_reversed  # type: ignore
        threading.Timer(3.0, restore).start()
        if app_state.main_app_instance:
            app_state.main_app_instance.trigger_ai_event("under_attack")

    def screen_attack(self) -> None:
        app_state.state.under_attack = True
        app_state.touch_ai_event()
        if app_state.main_app_instance and hasattr(app_state.main_app_instance, "camera_thread"):
            effect = random.choice(["canny", "blur"])
            app_state.main_app_instance.camera_thread.effect_mode = effect
            app_state.main_app_instance.camera_thread.effect_end_time = time() + 1.5
            print(f"Screen attack effect: {effect}")
        if app_state.main_app_instance:
            app_state.main_app_instance.trigger_ai_event("under_attack")

    def apply_effect(self, item_name: str) -> None:
        mapping = {
            "Boost!": self.boost,
            "Banana": self.banana,
            "FREEZE!": self.freeze,
            "Reverse!": self.reverse,
            "Screen Attack!": self.screen_attack,
        }
        if item_name in mapping:
            mapping[item_name]()

    # --- 기타 ---
    @property
    def inventory(self) -> list[str]:
        return list(app_state.state.my_items)
