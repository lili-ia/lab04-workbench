"""Запуск ADK-агента або графа з передачею подій в інтерфейс."""

import asyncio
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

from google.adk import Workflow
from google.adk.agents.run_config import RunConfig
from google.adk.runners import InMemoryRunner
from google.genai import types

APP_NAME = "workbench"
USER_ID = "developer"
MAX_LLM_CALLS = 30  # граф робить до 12; межа потрібна асистентові

OnEvent = Callable[[dict], None]


@dataclass
class RunResult:
    state: dict
    trace: list[dict]
    final_text: str
    tool_outputs: list[str] = field(default_factory=list)
    llm_calls: dict[str, int] = field(default_factory=dict)
    tokens: int = 0
    seconds: float = 0.0


async def run_agent_async(
    agent, text: str, on_event: OnEvent | None = None
) -> RunResult:
    runner = InMemoryRunner(agent=agent, app_name=APP_NAME)
    session = await runner.session_service.create_session(
        app_name=APP_NAME, user_id=USER_ID
    )
    trace, tool_outputs, calls, tokens = [], [], defaultdict(int), 0
    final_text = ""
    started = time.perf_counter()
    async for event in runner.run_async(
        user_id=USER_ID,
        session_id=session.id,
        new_message=types.Content(role="user", parts=[types.Part(text=text)]),
        run_config=RunConfig(max_llm_calls=MAX_LLM_CALLS),
    ):
        parts = (event.content.parts if event.content else None) or []
        event_text = "".join(p.text or "" for p in parts)
        tool_outputs += [
            str((p.function_response.response or {}).get("result", ""))
            for p in parts
            if p.function_response
        ]
        tool_calls = [p.function_call.name for p in parts if p.function_call]
        # Події вузлів-функцій мають автором сам граф, це не виклики LLM.
        from_model = (event_text or tool_calls) and not (
            isinstance(agent, Workflow) and event.author == agent.name
        )
        if event.usage_metadata or from_model:
            calls[event.author] += 1
        if event.usage_metadata:
            tokens += event.usage_metadata.total_token_count or 0
        final_text = event_text or final_text
        path = (event.node_info.path or "") if event.node_info else ""
        record = {
            "t": round(time.perf_counter() - started, 2),
            "author": event.author,
            "node": path.split("/")[-1].split("@")[0],
            "route": event.actions.route if event.actions else None,
            "tool_calls": tool_calls,
        }
        trace.append(record)
        if on_event:
            on_event(record)
    session = await runner.session_service.get_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=session.id
    )
    return RunResult(
        state=dict(session.state),
        trace=trace,
        final_text=final_text,
        tool_outputs=tool_outputs,
        llm_calls=dict(calls),
        tokens=tokens,
        seconds=round(time.perf_counter() - started, 2),
    )


def run_agent(agent, text: str, on_event: OnEvent | None = None) -> RunResult:
    """Синхронна обгортка: скрипт Streamlit виконується без циклу подій asyncio."""
    return asyncio.run(run_agent_async(agent, text, on_event))
