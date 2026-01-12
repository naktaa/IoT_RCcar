"""카메라 캡처/이펙트를 처리하는 QThread."""

from __future__ import annotations

from time import time

from PySide2.QtCore import QThread, Signal, Slot, Qt
from PySide2.QtGui import QImage, QPainter, QPixmap, QFont, QFontMetrics

import cv2
import app_state

try:
    from picamera2 import Picamera2
    from libcamera import Transform
except Exception as exc:
    Picamera2 = None  # type: ignore
    Transform = None  # type: ignore
    print(f"[camera] Picamera 임포트 실패: {exc}")


class CameraThread(QThread):
    updateSignal = Signal(QPixmap)
    stop_and_show_message = Signal(str)

    def __init__(self, app_ref=None):
        super().__init__()
        self.app_ref = app_ref
        self.picam2 = None
        self.running = True
        self.effect_mode = None
        self.effect_end_time = 0
        self.game_over_message_to_show = None
        self._init_camera()

    def _init_camera(self) -> None:
        if not Picamera2 or not Transform:
            print("Camera unavailable (library missing)")
            return
        try:
            self.picam2 = Picamera2()
            preview_config = self.picam2.create_preview_configuration(
                main={"format": "XRGB8888", "size": (640, 480)}, buffer_count=1
            )
            preview_config["transform"] = Transform(hflip=1, vflip=1)
            self.picam2.configure(preview_config)
            self.picam2.set_controls({"FrameRate": 20, "NoiseReductionMode": 0, "AeEnable": True, "AwbEnable": True})
            self.picam2.start()
            print("Camera initialized successfully (AWB Enabled)")
        except Exception as exc:
            print(f"Camera initialization failed: {exc}")
            self.picam2 = None

    def run(self) -> None:
        if not self.picam2:
            print("Camera unavailable")
            self.running = False
            return
        while self.running:
            if self.game_over_message_to_show:
                self._show_message_frame(self.game_over_message_to_show)
                self.running = False
                continue
            try:
                frame = self.picam2.capture_array()
                frame_effect_display = frame
                if self.effect_mode and time() < self.effect_end_time:
                    if self.effect_mode == "canny":
                        gray = cv2.cvtColor(frame, cv2.COLOR_BGRA2GRAY)
                        effect_img = cv2.Canny(gray, 50, 150)
                        frame_effect_display = cv2.cvtColor(effect_img, cv2.COLOR_GRAY2BGRA)
                    elif self.effect_mode == "blur":
                        frame_effect_display = cv2.GaussianBlur(frame, (35, 35), 0)
                elif self.effect_mode and time() >= self.effect_end_time:
                    self.effect_mode = None
                    app_state.state.under_attack = False
                img_RGB = cv2.cvtColor(frame_effect_display, cv2.COLOR_BGRA2RGB)
                h, w, ch = img_RGB.shape
                bytes_per_line = ch * w
                qt_image = QImage(img_RGB.data, w, h, bytes_per_line, QImage.Format_RGB888)
                pixmap = QPixmap.fromImage(qt_image)
                self.updateSignal.emit(pixmap)
            except Exception as exc:
                print(f"Camera frame processing error: {exc}")
            self.msleep(50)
        print("CameraThread run 루프 종료")

    def _show_message_frame(self, message: str) -> None:
        if self.app_ref and hasattr(self.app_ref, "cam_output"):
            label_width = self.app_ref.cam_output.width()
            label_height = self.app_ref.cam_output.height()
        else:
            label_width = 640
            label_height = 480
        black_img = QImage(label_width, label_height, QImage.Format_RGB888)
        black_img.fill(Qt.black)
        pixmap = QPixmap.fromImage(black_img)
        painter = QPainter(pixmap)
        font = QFont()
        font.setPointSize(60)
        font.setBold(True)
        painter.setFont(font)
        text_color = Qt.yellow if "WIN" in message else Qt.red
        painter.setPen(text_color)
        fm = QFontMetrics(font)
        text_width = fm.horizontalAdvance(message)
        text_ascent = fm.ascent()
        text_descent = fm.descent()
        text_actual_height = text_ascent + text_descent
        x = (pixmap.width() - text_width) / 2
        y = (pixmap.height() - text_actual_height) / 2 + text_ascent
        painter.drawText(int(x), int(y), message)
        painter.end()
        self.updateSignal.emit(pixmap)

    @Slot(str)
    def stop_camera_and_set_message(self, message: str) -> None:
        print(f"카메라 스레드 종료 메시지 설정: {message}")
        self.game_over_message_to_show = message

    def stop(self) -> None:
        print("카메라 스레드 종료 요청")
        self.running = False
        self.wait()
        if self.picam2:
            try:
                if self.picam2.started:
                    self.picam2.stop()
                print("Camera hardware stopped")
            except Exception as exc:
                print(f"Camera hardware stop error: {exc}")

