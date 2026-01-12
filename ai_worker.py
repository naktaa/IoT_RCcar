"\"\"AI 호출을 별도 스레드에서 처리하는 모듈.\"\""

from __future__ import annotations

import os
from PySide2.QtCore import QObject, Signal
from openai import OpenAI


def get_response(message: str) -> str:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return "OPENAI_API_KEY 환경변수가 설정되지 않았습니다."
    system_prompt = (
        "당신은 RC카 게임의 해설자입니다. 상황을 짧고 경쾌하게 1~2문장으로 요약해 주세요. "
        "주요 이벤트(부스트, 공격, 결승, 고속주행 등)에 맞춰 짤막한 코멘트를 한국어로 작성하세요."
    )
    client_ai = OpenAI(api_key=api_key)
    response = client_ai.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": message},
        ],
        max_tokens=256,
        temperature=1.0,
    )
    return response.choices[0].message.content


class OpenAIWorker(QObject):
    responseReady = Signal(str)

    def __init__(self):
        super().__init__()

    def process_request(self, message: str) -> None:
        try:
            response = get_response(message)
            self.responseReady.emit(response)
        except Exception as exc:
            self.responseReady.emit(f"API 호출 오류: {exc}")

