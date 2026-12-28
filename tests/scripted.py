"""Підмінні моделі для тестів і демонстрації: без мережі і ключа."""

import json
import re
from collections.abc import AsyncGenerator

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types


class ScriptedLlm(BaseLlm):
    """script: {фрагмент інструкції агента: [відповідь1, відповідь2, ...]}.

    Агента впізнаємо за його інструкцією, тому порядок паралельних викликів
    не впливає на результат. Остання відповідь повторюється.
    """

    script: dict[str, list] = {}
    calls: list[str] = []
    instructions: list[str] = []
    tools: dict[str, set] = {}

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        instruction = str(llm_request.config.system_instruction or "")
        for marker, replies in self.script.items():
            if marker in instruction:
                self.calls.append(marker)
                self.instructions.append(instruction)
                self.tools[marker] = set(llm_request.tools_dict)
                reply = replies.pop(0) if len(replies) > 1 else replies[0]
                if isinstance(reply, types.Part):
                    part = reply
                elif isinstance(reply, str):
                    part = types.Part(text=reply)
                else:
                    part = types.Part(text=json.dumps(reply, ensure_ascii=False))
                yield LlmResponse(content=types.Content(role="model", parts=[part]))
                return
        raise AssertionError(f"no scripted reply for instruction: {instruction[:80]}")


class SearchingLlm(BaseLlm):
    """Шукає в базі знань текст питання й відповідає першим знайденим фрагментом.

    answer замінює відповідь, наприклад щоб перевірити вигадане посилання.
    """

    answer: str = ""

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        last = llm_request.contents[-1].parts[0]
        if last.function_response:
            output = last.function_response.response["result"]
            found = re.search(
                r'source="(.+?)".*?>\n(.+?)\n</fragment>', output, re.DOTALL
            )
            text = f"{found[2]}\n\n{found[1]}" if found else "У базі немає відповіді."
            part = types.Part(text=self.answer or text)
        else:
            call = types.FunctionCall(
                name="search_knowledge", args={"query": last.text}
            )
            part = types.Part(function_call=call)
        yield LlmResponse(content=types.Content(role="model", parts=[part]))
