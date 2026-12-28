"""Сценарії використання без інтерфейсу і без звернень до API."""

import json

import pytest

from tests.fake_service import build_fake_service
from tests.fixtures import DESIGNER, REQUEST, REVISE

FIELDS_NOTE = "Контракт події#Які поля обов'язкові?"


def test_team_gets_context_from_knowledge_base(service):
    events = []
    run = service.run_team(REQUEST, on_event=events.append)
    nodes = [e["node"] for e in events]
    assert nodes.index("retrieve_context") < nodes.index("designer")
    # Проєктувальник бачить у своїй інструкції текст нотатки, а не лише назву.
    team_model = next(
        n for n in service.team_agent.graph.nodes if n.name == "designer"
    ).model
    instruction = next(i for i in team_model.instructions if DESIGNER in i)
    assert FIELDS_NOTE in instruction and "receivedAt" in instruction
    assert FIELDS_NOTE in run.report
    assert f"[{FIELDS_NOTE}](obsidian://" in run.linked_report


def test_team_run_is_logged(service):
    run = service.run_team(REQUEST)
    row = service.history.get(run.run_id)
    assert row["stop_reason"] == "approved" and row["llm_calls"] == 4
    assert json.loads(row["details"])["drafts"] == 1
    assert run.asyncapi.startswith("asyncapi: 3.0.0")


def test_answer_has_sources_from_search(service):
    answer = service.ask("Які поля обов'язкові в контракті події?")
    assert FIELDS_NOTE in [s["label"] for s in answer.sources]
    assert answer.invalid_citations == []
    assert "](obsidian://open?vault=kb-vault&file=" in answer.text
    assert service.runs()[0]["kind"] == "ask"


def test_invented_citation_is_reported(tmp_path):
    service = build_fake_service(tmp_path, answer="Так [[Вигадана#Нотатка]].")
    answer = service.ask("Які поля обов'язкові в контракті події?")
    assert answer.invalid_citations == ["Вигадана#Нотатка"]
    assert "[[Вигадана#Нотатка]]" in answer.text


def test_reviewer_is_required_to_save(service):
    run = service.run_team(REQUEST)
    with pytest.raises(ValueError):
        service.save_contract(run, reviewer="  ")
    assert not (service.vault / "Inbox").exists()
    path = service.save_contract(run, reviewer="Іваненко")
    assert path.parent.name == "Inbox"
    assert "approved_by: Іваненко" in path.read_text(encoding="utf-8")
    assert service.runs()[0]["saved_path"] == "Inbox/Контракт page.viewed.md"


def test_rejected_request_has_nothing_to_save(service):
    run = service.run_team("клік")
    assert run.contract == {} and run.asyncapi == ""
    assert "Запит відхилено" in run.report
    assert service.runs()[0]["stop_reason"] == "rejected"
    with pytest.raises(ValueError):
        service.save_contract(run, reviewer="Іваненко")


def test_unapproved_contract_keeps_stop_reason(tmp_path):
    service = build_fake_service(tmp_path, architect=[REVISE])
    service.run_team(REQUEST)
    assert service.runs()[0]["stop_reason"] == "max_drafts"
