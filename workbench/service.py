"""Сервісний шар: сценарії робочого місця без залежності від інтерфейсу."""

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from .exporters import file_stem, save_to_inbox, to_asyncapi, to_vault_note
from .runner import OnEvent, RunResult, run_agent
from .storage import HistoryStore

SOURCE = re.compile(r'source="\[\[(.+?)\]\]" path="([^"]+)"')
CITATION = re.compile(r"\[\[(.+?)\]\]")


@dataclass
class Answer:
    run_id: str
    text: str  # посилання [[Нотатка#Розділ]] уже замінено на obsidian://
    sources: list[dict]  # [{"label": "Нотатка#Розділ", "url": "obsidian://..."}]
    invalid_citations: list[str]


@dataclass
class TeamRun:
    run_id: str
    contract: dict  # порожній, якщо запит відхилено
    report: str
    linked_report: str  # той самий звіт, але посилання відкривають нотатки
    asyncapi: str
    result: RunResult

    @property
    def file_stem(self) -> str:
        return file_stem(self.contract["event_name"])


class WorkbenchService:
    def __init__(
        self, team_agent, kb_agent, history: HistoryStore, vault: Path, vault_name: str
    ):
        self.team_agent, self.kb_agent = team_agent, kb_agent
        self.history, self.vault, self.vault_name = history, vault, vault_name

    def obsidian_url(self, path: str) -> str:
        vault, file = quote(self.vault_name, safe=""), quote(path, safe="")
        return f"obsidian://open?vault={vault}&file={file}"

    def _link(self, text: str, found: dict[str, str]) -> tuple[str, list[str]]:
        """Замінює [[Нотатка#Розділ]] на посилання obsidian://.

        Джерела беремо з результатів пошуку: модель може процитувати неіснуюче.
        Такі посилання лишаються без змін і повертаються окремим списком.
        """
        notes = {label.split("#")[0]: path for label, path in found.items()}
        invalid = set()

        def link(match: re.Match) -> str:
            label = match.group(1)
            path = found.get(label) or notes.get(label.split("#")[0])
            if path:
                return f"[{label}]({self.obsidian_url(path)})"
            invalid.add(label)
            return match.group(0)

        return CITATION.sub(link, text), sorted(invalid)

    def ask(self, question: str, on_event: OnEvent | None = None) -> Answer:
        result = run_agent(self.kb_agent, question, on_event)
        found = dict(SOURCE.findall("\n".join(result.tool_outputs)))
        text, invalid = self._link(result.final_text, found)
        run_id = self.history.add(
            "ask",
            question,
            result.final_text,
            sum(result.llm_calls.values()),
            result.tokens,
            result.seconds,
            details={"sources": list(found), "invalid": invalid},
        )
        sources = [
            {"label": label, "url": self.obsidian_url(path)}
            for label, path in found.items()
        ]
        return Answer(run_id, text, sources, invalid)

    def run_team(self, request: str, on_event: OnEvent | None = None) -> TeamRun:
        result = run_agent(self.team_agent, request, on_event)
        state = result.state
        contract = state.get("contract") or {}
        report = state.get("report") or result.final_text
        found = dict(SOURCE.findall(state.get("kb_context", "")))
        linked, invalid = self._link(report, found)
        run_id = self.history.add(
            "team",
            request,
            report,
            sum(result.llm_calls.values()),
            result.tokens,
            result.seconds,
            state.get("stop_reason", "rejected"),
            details={
                "drafts": state.get("drafts"),
                "llm_calls": result.llm_calls,
                "sources": list(found),
                "invalid": invalid,
            },
        )
        asyncapi = to_asyncapi(contract) if contract else ""
        return TeamRun(run_id, contract, report, linked, asyncapi, result)

    def save_contract(self, run: TeamRun, reviewer: str) -> Path:
        """Людина погодила контракт: він стає нотаткою в Inbox сховища."""
        reviewer = reviewer.strip()
        if not reviewer:
            raise ValueError("Вкажіть ім'я рецензента")
        if not run.contract:
            raise ValueError("Немає контракту для збереження")
        name = run.contract["event_name"]
        note = to_vault_note(name, run.report, run.run_id, reviewer)
        path = save_to_inbox(self.vault, note, f"Контракт {run.file_stem}")
        self.history.mark_saved(run.run_id, path.relative_to(self.vault).as_posix())
        return path

    def rate(self, run_id: str, positive: bool) -> None:
        self.history.rate(run_id, int(positive))

    def runs(self) -> list[dict]:
        return self.history.list()

    def summary(self, kind: str) -> dict:
        return self.history.summary(kind)


def build_service() -> WorkbenchService:
    """Робоча конфігурація з .env: Gemini, Chroma, сховище Obsidian, SQLite."""
    from app.agent import build_model, build_workflow
    from app.kb_assistant import build_kb_assistant
    from kb.tools import build_tools  # читає .env

    if not os.getenv("GEMINI_API_KEY"):
        raise RuntimeError("Задайте GEMINI_API_KEY у файлі .env")
    tools = build_tools()
    if not tools.store.count():
        raise RuntimeError("Індекс бази знань порожній")
    return WorkbenchService(
        build_workflow(build_model(), tools.search_knowledge),
        build_kb_assistant(build_model(), tools),
        HistoryStore(os.getenv("WORKBENCH_DB", "workbench.db")),
        tools.vault,
        os.getenv("OBSIDIAN_VAULT_NAME", tools.vault.name),
    )
