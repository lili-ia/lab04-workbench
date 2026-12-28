"""Команда проєктування контракту події (ЛР 3) з вузлом контексту з бази знань (ЛР 2)."""

import os
import re
from collections.abc import Callable

from google.adk import Context, Workflow
from google.adk.models import Gemini
from google.adk.models.base_llm import BaseLlm
from google.adk.workflow import JoinNode
from google.genai import types

from .agents import build_agents
from .nodes import contract_check, gate, intake, publish, reject

KbSearch = Callable[[str], str]

# Опис події сам не знаходить правил контракту, тому їх шукаємо сталими запитами.
TEAM_RULES = (
    "Які поля обов'язкові в контракті події?",
    "Який тип черги RabbitMQ обрати для події: stream чи quorum queue?",
)
FRAGMENT = re.compile(r'<fragment source="(.+?)".*?</fragment>', re.DOTALL)


def build_model() -> Gemini:
    return Gemini(
        model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        # Без тайм-ауту перевантажений API тримає запит хвилинами, а граф стоїть.
        client_kwargs={"http_options": types.HttpOptions(timeout=60_000)},
        retry_options=types.HttpRetryOptions(attempts=5, initial_delay=5),
    )


def collect_context(request: str, search: KbSearch) -> str:
    """Фрагменти за правилами команди й описом події, кожне джерело один раз."""
    found = {}
    for query in (*TEAM_RULES, f"Контракт події. {request}"):
        for fragment in FRAGMENT.finditer(search(query)):
            found.setdefault(fragment.group(1), fragment.group(0))
    return "\n".join(found.values()) or "NOT_FOUND"


def build_workflow(model: BaseLlm | str, kb_search: KbSearch) -> Workflow:
    a = build_agents(model)
    designer = a["designer"]
    reviews = JoinNode(name="reviews")  # чекає на обидві паралельні гілки

    def retrieve_context(ctx: Context, node_input):
        """Пошук без LLM: запити відомі наперед, формулювати їх моделлю не треба."""
        ctx.state["kb_context"] = collect_context(ctx.state["request"], kb_search)
        return node_input

    return Workflow(
        name="contract_team",
        max_concurrency=2,  # не більше двох агентів одночасно: ліміти API
        edges=[
            ("START", intake),
            (intake, {"ok": retrieve_context, "reject": reject}),
            (retrieve_context, designer),
            (designer, contract_check),
            (
                contract_check,
                {"ok": (a["consumer"], a["reliability"]), "fix": designer},
            ),
            (a["consumer"], reviews),
            (a["reliability"], reviews),
            (reviews, a["architect"], gate),
            (gate, {"revise": designer, "publish": publish}),
        ],
    )
